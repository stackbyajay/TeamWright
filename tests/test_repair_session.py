"""Exercise real source staging, evidence checks and process loss on one host."""
from contextlib import closing
from dataclasses import replace
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from aura import repair_session as repair
from aura.engineering import run_suite
from .repair_fixture import practice


def _kill_coordinator(home, phase):
    job, components, proposals = practice()
    session = repair.RepairSession(home, job, components=components, limit=5)
    original = repair._write

    def commit(db, plan, rows):
        pending = rows[-1]['outcome'] == 'PENDING'
        if phase == 'before_result' and not pending:
            os.kill(os.getpid(), signal.SIGKILL)
        original(db, plan, rows)
        if phase == ('after_reserve' if pending else 'after_result'):
            os.kill(os.getpid(), signal.SIGKILL)

    def staged(*args, **kwargs):
        source = Path(kwargs['cwd']) / 'src'
        if {p.name: p.read_text() for p in source.glob('*.py')} != proposals['fixed']:
            raise AssertionError('candidate was not staged on disk')
        os.kill(os.getpid(), signal.SIGKILL)

    if phase == 'staged':
        tempfile.tempdir = home
        subprocess.Popen = staged  # Only inside this disposable coordinator process.
    with patch.object(repair, '_write', commit):
        session.attempt('worker', session.current()['revision'], proposals['fixed'])


class RepairTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / 'practice'
        self.job, self.components, self.code = practice()
        self.initial = self.open().start()

    def open(self, job=None, limit=5):
        return repair.RepairSession(self.home, job or self.job, components=self.components, limit=limit)

    def submit(self, name, files=None):
        session = self.open()
        return session.attempt(name, session.current()['revision'],
                               files if files is not None else self.code[name])

    def test_better_total_can_destroy_a_verified_case(self):
        self.assertEqual(len(self.initial['failed']), 7)
        first = self.submit('partial')
        self.assertEqual(first['protected'], ['packing.py'])
        self.assertEqual(len(first['failed']), 4)
        state = self.submit('regression')
        last = state['history'][-1]
        self.assertEqual(last['outcome'], 'REGRESSION')
        self.assertEqual(last['fixed'], first['failed'])
        self.assertEqual(last['regressed'], ['test_label.Helpers.test_threshold_boundary'])
        self.assertEqual(last['public']['failures'], 1)
        self.assertEqual(state['files'], self.code['partial'])
        self.assertEqual(state['failed'], first['failed'])
        self.assertEqual(self.open().current(), state)
        self.assertEqual(state['next_action'], 'RESTORE_PASSING_CASES')
        self.assertEqual(last['public']['observations'][0]['test'], last['regressed'][0])
        self.assertNotIn('log', last['public'])
        self.assertEqual(self.job.files, self.initial['files'])

    def test_nonadjacent_replays_cost_no_attempt_or_execution(self):
        self.submit('partial')
        self.submit('regression')
        state = self.submit('stalled')
        self.assertEqual(state['history'][-1]['outcome'], 'NO_PROGRESS')
        with patch.object(repair.eng, 'run_suite') as runner:
            for name, reason in [('regression', 'IDENTICAL'), ('reformatted', 'COSMETIC'),
                                 ('partial', 'IDENTICAL')]:
                with self.assertRaisesRegex(ValueError, reason):
                    self.submit('again', self.code[name])
            with self.assertRaisesRegex(ValueError, 'spent ticket'):
                self.submit('regression', self.code['fixed'])
            self.assertEqual(self.open().current(), state)
            runner.assert_not_called()
        end = self.submit('fixed')
        self.assertEqual(end['files'], self.code['fixed'])
        self.assertEqual(end['failed'], [])
        self.assertEqual(end['next_action'], 'INDEPENDENT_REVIEW')
        with self.assertRaisesRegex(ValueError, 'closed'):
            self.submit('further', self.code['stalled'])

    def test_same_failure_twice_across_distinct_edits_escalates(self):
        self.submit('partial')
        self.submit('stalled')
        self.submit('regression')
        again = dict(self.code['stalled'])
        again['label.py'] = again['label.py'].replace('bits', 'flattened')
        end = self.submit('different', again)
        self.assertEqual(end['remaining'], 1)
        self.assertEqual(end['history'][-1]['repeats_failure_of'], 'stalled')
        self.assertEqual(end['next_action'], 'ESCALATE')
        self.assertEqual(end['files'], self.code['partial'])
        with self.assertRaisesRegex(ValueError, 'closed'):
            self.submit('fixed')

    def test_invalid_scope_stale_base_and_locked_file_rejected_before_spend(self):
        good = self.submit('partial')
        proposal = self.code['fixed']
        with patch.object(repair.eng, 'run_suite') as runner:
            for text in ['# unrelated edit\n' + proposal['packing.py'], self.job.files['packing.py']]:
                with self.assertRaisesRegex(ValueError, 'protected'):
                    self.submit('lost', {**proposal, 'packing.py': text})
            for files in [{'label.py': 'pass'}, {**proposal, 'label.py': 'return 2'}]:
                with self.assertRaisesRegex(ValueError, 'scope'):
                    self.submit('bad', files)
            with self.assertRaisesRegex(ValueError, 'stale'):
                self.open().attempt('old', self.initial['revision'], proposal)
            self.assertEqual(self.open().current(), good)
            runner.assert_not_called()

    def test_context_changes_and_reinitialization(self):
        state = self.submit('partial')
        with patch.object(repair.eng, 'run_suite') as runner:
            with self.assertRaises(FileExistsError):
                self.open().start()
            for edits in (dict(timeout=1), dict(requirement='new scope'), dict(verifier='new'),
                          dict(files=self.code['fixed']), dict(tests={'test_label.py': 'pass'}),
                          dict(inventory=self.job.inventory[:-1])):
                with self.assertRaisesRegex(ValueError, 'changed plan'):
                    self.open(replace(self.job, **edits)).current()
            with self.assertRaisesRegex(ValueError, 'changed plan'):
                self.open(limit=6).current()
            with self.assertRaisesRegex(ValueError, 'independent'):
                self.open(replace(self.job, verifier=self.job.builder))
            self.assertEqual(self.open().current(), state)
            runner.assert_not_called()

    def test_older_checkpoint_can_be_recovered_without_rewinding(self):
        self.submit('partial')
        self.submit('regression')
        end = self.submit('fixed')
        session = self.open()
        self.assertEqual(session.checkpoint('baseline'), self.job.files)
        saved = session.checkpoint('partial')
        self.assertEqual(saved, self.code['partial'])
        saved.clear()
        self.assertEqual(session.checkpoint('partial'), self.code['partial'])
        with self.assertRaisesRegex(ValueError, 'no accepted'):
            session.checkpoint('regression')
        self.assertEqual(session.current(), end)

    def test_damaged_snapshot_blocks_use(self):
        self.submit('partial')
        with closing(sqlite3.connect(self.home / 'repair.sqlite3')) as db, db:
            db.execute("UPDATE attempts SET body='{}' WHERE slot=1")
        with self.assertRaisesRegex(ValueError, 'damaged'):
            self.open().current()

    def test_lost_tail_cannot_refund_an_attempt(self):
        self.submit('partial')
        self.submit('regression')
        with closing(sqlite3.connect(self.home / 'repair.sqlite3')) as db, db:
            db.execute('DELETE FROM attempts WHERE slot=3')
        with self.assertRaisesRegex(ValueError, 'damaged'):
            self.open().current()

    def test_competing_coordinator_cannot_reclaim_active_reservation(self):
        def compete(*args, **kwargs):
            with self.assertRaisesRegex(ValueError, 'in progress'):
                self.open().current()
            return run_suite(*args, **kwargs)

        with patch.object(repair.eng, 'run_suite', side_effect=compete) as runner:
            self.assertEqual(self.submit('partial')['files'], self.code['partial'])
            self.assertEqual(runner.call_count, 2)

    def test_default_budget_never_implicitly_renews(self):
        session = repair.RepairSession(self.home / 'once', self.job, components=self.components)
        first = session.start()
        end = session.attempt('one', first['revision'], self.code['partial'])
        self.assertEqual((end['remaining'], end['next_action']), (0, 'ESCALATE'))
        with self.assertRaisesRegex(ValueError, 'closed'):
            session.attempt('two', end['revision'], self.code['fixed'])

    def test_execution_error_is_not_a_regression_score(self):
        bad = {**self.code['fixed'], 'label.py': 'def encode(rows): return 1 // 0'}
        state = self.submit('broken', bad)
        self.assertEqual(state['history'][-1]['reason'], 'TEST_ERROR')
        self.assertEqual(state['files'], self.job.files)
        self.assertEqual(state['next_action'], 'ESCALATE')

    def test_invalid_measurements_cannot_replace_verified_work(self):
        state = self.submit('partial')
        good = run_suite(self.code['regression'], self.job.tests, public_details=True)
        changed = dict(good, observations=[dict(good['observations'][0], detail='different')])
        for i, (outputs, reason) in enumerate([
            ([{'status': 'TIMEOUT'}], 'TIMEOUT'),
            ([dict(good, ids=good['ids'][1:])], 'INVALID_EVIDENCE'),
            ([dict(good, observations=[])], 'INVALID_EVIDENCE'),
            ([dict(good, skipped=1)], 'INVALID_EVIDENCE'),
            ([dict(good, source=state['revision'])], 'INVALID_EVIDENCE'),
            ([good, changed], 'REPLAY_MISMATCH'),
        ]):
            session = repair.RepairSession(self.home / str(i), self.job,
                                           components=self.components, limit=3)
            start = session.start()
            before = session.attempt('one', start['revision'], self.code['partial'])
            with patch.object(repair.eng, 'run_suite', side_effect=outputs):
                end = session.attempt('two', before['revision'], self.code['regression'])
            self.assertEqual(end['files'], self.code['partial'])
            self.assertEqual(end['history'][-1]['reason'], reason)
            self.assertEqual(end['next_action'], 'ESCALATE')

    def crash(self, phase):
        self.submit('partial')
        cmd = ('import sys\nfrom tests.test_repair_session import _kill_coordinator\n'
               '_kill_coordinator(*sys.argv[1:])')
        result = subprocess.run([sys.executable, '-B', '-c', cmd, str(self.home), phase],
                                cwd=Path(__file__).resolve().parents[1], timeout=30)
        self.assertEqual(result.returncode, -signal.SIGKILL)
        with patch.object(repair.eng, 'run_suite') as runner:
            saved = self.open().current()
            self.assertEqual(saved, self.open().current())
            self.assertEqual(saved['remaining'], 3)
            with self.assertRaisesRegex(ValueError, 'spent ticket'):
                self.submit('worker', self.code['regression'])
            if phase != 'after_result':
                self.assertEqual(saved['files'], self.code['partial'])
                self.assertEqual(saved['history'][-1]['outcome'], 'INTERRUPTED')
                with self.assertRaisesRegex(ValueError, 'IDENTICAL'):
                    self.submit('fixed')
            else:
                self.assertEqual(saved['files'], self.code['fixed'])
                self.assertEqual(saved['next_action'], 'INDEPENDENT_REVIEW')
            runner.assert_not_called()

    def test_kill_after_recording_intent(self):
        self.crash('after_reserve')

    def test_kill_after_patch_staged_on_disk(self):
        self.crash('staged')

    def test_kill_after_checks_before_commit(self):
        self.crash('before_result')

    def test_kill_after_commit(self):
        self.crash('after_result')
