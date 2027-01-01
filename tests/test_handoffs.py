"""Exercise the on-disk reviewer protocol against a persistent mission."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from shutil import copytree
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import TestCase
from unittest.mock import patch

from aura import dialogue, handoffs
from aura.engineering import ROOT
from aura.queue import Queue


class Handoffs(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.project = copytree(ROOT/'examples/pcm_progress', root/'project')
        self.run_dir = root/'run'
        self.queue = Queue(self.run_dir/'run.db')

    def start(self):
        dialogue.begin(self.run_dir, self.project)
        dialogue.respond(self.run_dir, 'yes', fixture=True, attempt_limit=2)

    def submit(self, name='position'):
        state = self.queue.snapshot()
        task = state['tasks'][name]
        worker = 'developer-' + name
        self.queue.pickup(name, task['builder'], task['ticket'], worker)
        module, = state['plan']['jobs'][name]['files']
        proposal = dict(ticket=task['ticket'], files={module: (self.project/'candidate'/module).read_text()})
        return self.queue.submit(name, proposal, worker=worker)

    def advance(self):
        result = handoffs.advance(self.run_dir)
        self.assertEqual(result['issues'], [])
        return result

    def reply(self, row, **changes):
        data = {key: row[key] for key in ('request_id', 'task', 'reviewer', 'handle')}
        data.update(decision='APPROVE', note='Independent opinion on the wrap counter.')
        data.update(changes)
        path = self.run_dir/row['reply']
        path.write_text(json.dumps(data))
        return path

    def votes(self):
        return [e for e in self.queue.snapshot()['events'] if e['action'] == 'PEER_REVIEW']

    def test_unconfirmed_and_advisory_runs_cannot_dispatch_reviews(self):
        path = self.project/'scope.json'
        scope = dialogue.read(path)
        del scope['review']['required']
        path.write_text(json.dumps(scope))
        dialogue.begin(self.run_dir, self.project)
        with self.assertRaises(ValueError):
            handoffs.advance(self.run_dir)
        self.assertFalse(self.queue.path.exists())
        dialogue.respond(self.run_dir, 'yes', fixture=True)
        self.submit()
        with self.assertRaises(ValueError):
            handoffs.advance(self.run_dir)
        self.assertFalse(self.votes())

    def test_public_packets_are_independent_and_recoverable(self):
        self.start()
        key = self.submit()
        a, b = self.advance()['reviews']
        self.assertEqual({a['reviewer'], b['reviewer']}, {'audio-review', 'test-review'})
        self.assertNotEqual(a['request_id'], b['request_id'])
        path = self.run_dir/b['request']
        before = path.read_bytes()
        self.reply(a)
        path.unlink()
        status = self.advance()
        self.assertEqual(status['reviews'], [b])
        self.assertFalse(status['verification'])
        self.assertEqual(path.read_bytes(), before)
        packet = dialogue.read(path)
        self.assertEqual(packet['handle'], key)
        self.assertEqual(packet['files'], {'dma_position.py': (self.project/'candidate/dma_position.py').read_text()})
        self.assertEqual(packet['original'], {'dma_position.py': (self.project/'base/dma_position.py').read_text()})
        self.assertTrue(packet['public_tests'] and packet['briefs'])
        for private in (b'test_offsets_and_rollovers', b'test_sparse_trace',
                        b'Independent opinion', b'pcm_periods.py', b'"ticket"'):
            self.assertNotIn(private, before)

    def test_altered_request_cannot_authorize_an_approval(self):
        self.start()
        self.submit()
        row = self.advance()['reviews'][0]
        path = self.run_dir/row['request']
        altered = dict(dialogue.read(path), files={})
        path.write_text(json.dumps(altered))
        self.reply(row)
        try:
            report = handoffs.advance(self.run_dir)
        except ValueError:
            pass
        else:
            self.assertTrue(report['issues'])
        self.assertFalse(self.votes())

    def test_malformed_and_misaddressed_replies_do_not_vote(self):
        self.start()
        self.submit()
        a, b = self.advance()['reviews']
        for delta in (dict(reviewer=b['reviewer']), dict(task='@integration'), dict(handle='old'),
                      dict(request_id=b['request_id']), dict(decision='YES'), dict(note=' '),
                      dict(unexpected=True), dict(note='x'*2049)):
            with self.subTest(delta=list(delta)):
                self.reply(a, **delta)
                self.assertTrue(handoffs.advance(self.run_dir)['issues'])
                self.assertFalse(self.votes())
        path = self.reply(a)
        path.write_text('{"decision":"REQUEST_CHANGES",' + path.read_text()[1:])
        self.assertTrue(handoffs.advance(self.run_dir)['issues'])
        self.assertFalse(self.votes())

    def test_parallel_consumers_and_process_restart_preserve_one_vote(self):
        self.start()
        self.submit()
        a, b = self.advance()['reviews']
        self.reply(a)
        barrier = Barrier(3)

        def compete(_):
            barrier.wait(timeout=10)
            return self.advance()

        with ThreadPoolExecutor(3) as workers:
            list(workers.map(compete, range(3)))
        result = subprocess.check_output([sys.executable, '-B', '-m', 'aura', 'handoffs', self.run_dir],
                                         cwd=ROOT, timeout=30)
        self.assertEqual(json.loads(result)['reviews'], [b])
        self.assertEqual(len(self.votes()), 1)
        self.assertEqual(self.queue.snapshot()['tasks']['position']['attempt'], 1)

    def test_veto_dispatches_once_and_late_approval_cannot_cross_attempts(self):
        self.start()
        original = self.submit()
        a, b = self.advance()['reviews']
        self.reply(a, decision='REQUEST_CHANGES', note='Explain the duplicate observation.')
        self.advance()
        self.advance()
        task = self.queue.snapshot()['tasks']['position']
        self.assertEqual((task['attempt'], task['state']), (2, 'BUILDING'))
        self.assertEqual(task['history'][0]['execution'], 'NOT_TESTED')
        self.assertIn('Explain the duplicate observation.', dialogue.read(self.run_dir/'outbox/position-2.json')['brief'])
        new = self.submit()
        self.assertNotEqual(new, original)
        self.assertEqual([row['handle'] for row in self.advance()['reviews']], [new, new])
        self.reply(b)
        result = handoffs.advance(self.run_dir)
        self.assertEqual(result['superseded'], [b['request_id']])
        self.assertEqual(result['issues'], [])
        self.assertFalse(result['verification'])
        self.assertEqual([e['decision'] for e in self.votes()], ['REQUEST_CHANGES'])

    def test_component_and_integration_approvals_stop_at_trusted_execution(self):
        self.start()
        keys = {task: self.submit(task) for task in ('position', 'periods')}
        with patch('aura.providers.propose') as model, patch('aura.queue.verify') as verify:
            rows = self.advance()['reviews']
            self.assertEqual(len(rows), 4)
            for row in rows:
                self.reply(row)
            report = self.advance()
            self.assertFalse(report['reviews'])
            self.assertTrue(report['verification'])
            verify.assert_not_called()
            model.assert_not_called()
        for _ in keys:
            check = self.advance()['verification'][0]
            self.assertEqual((check['handle'], check['reviewer']), (keys[check['task']], 'quality'))
            self.assertEqual(self.queue.check(check['task'], 'quality', check['handle'])['status'], 'PASS')
        with patch('aura.queue.integrate') as integrate:
            a, b = self.advance()['reviews']
            self.assertEqual((a['task'], b['task']), ('@integration', '@integration'))
            self.assertEqual(set(dialogue.read(self.run_dir/a['request'])['files']), {'dma_position.py', 'pcm_periods.py'})
            self.reply(a)
            self.assertFalse(self.advance()['verification'])
            self.reply(b)
            check, = self.advance()['verification']
            self.assertEqual((check['task'], check['handle'], check['reviewer']), ('@integration', b['handle'], 'quality'))
            self.assertEqual(len(self.votes()), 6)
            integrate.assert_not_called()
        self.assertEqual(self.queue.join('quality')['status'], 'PASS')
        final = self.advance()
        self.assertEqual(final['state'], 'READY_FOR_REVIEW')
        self.assertFalse(final['reviews'] or final['developers'] or final['verification'])

    def test_unattended_dispatch_holds_expired_or_failed_work(self):
        self.start()
        state = self.queue.snapshot()
        first = state['tasks']['position']
        self.queue.fail_build('position', first['builder'], first['ticket'], 'TIMEOUT')
        # Advance the queue's own clock to expire the other outstanding lease.
        Queue(self.queue.path, clock=lambda: state['tasks']['periods']['until'] + 1).snapshot()
        for _ in range(2):
            report = handoffs.advance(self.run_dir)
            self.assertEqual({i['task'] for i in report['issues']}, {'periods', 'position'})
            self.assertFalse(report['developers'])
        self.assertEqual([t['attempt'] for t in self.queue.snapshot()['tasks'].values()], [1, 1])
        self.assertFalse(list((self.run_dir/'outbox').glob('*-2.json')))

    def test_conflicting_replay_cannot_replace_the_first_decision(self):
        self.start()
        self.submit()
        row = self.advance()['reviews'][0]
        self.reply(row)
        self.advance()
        original = self.votes()
        self.reply(row, decision='REQUEST_CHANGES')
        self.assertTrue(handoffs.advance(self.run_dir)['issues'])
        self.assertEqual(self.votes(), original)
        self.assertEqual(self.queue.snapshot()['tasks']['position']['state'], 'SUBMITTED')

    def test_concurrent_veto_and_approval_never_stall_the_next_round(self):
        self.start()
        self.submit()
        early, late = sorted(self.advance()['reviews'], key=lambda row: row['request_id'])
        self.reply(early, decision='REQUEST_CHANGES')
        self.reply(late)
        with patch('aura.handoffs.sleep') as pause:
            reports = list(handoffs.watch(self.run_dir, rounds=2))
            pause.assert_called_once()
        self.assertEqual(len(reports), 1)
        self.assertEqual(reports[0]['issues'], [])
        self.assertEqual(reports[0]['superseded'], [late['request_id']])
        self.assertEqual([e['decision'] for e in self.votes()], ['REQUEST_CHANGES'])
        self.assertEqual(self.queue.snapshot()['tasks']['position']['attempt'], 2)

    def test_process_death_after_committed_veto_resumes_without_duplicate_work(self):
        self.start()
        self.submit()
        self.reply(self.advance()['reviews'][0], decision='REQUEST_CHANGES')
        script = """
import os, sys
from aura.handoffs import advance
from aura.queue import Queue
original = Queue.peer_review
def interrupt(queue, *args):
    original(queue, *args)
    os._exit(73)
Queue.peer_review = interrupt
advance(sys.argv[1])
"""
        proc = subprocess.run([sys.executable, '-B', '-c', script, self.run_dir], cwd=ROOT, timeout=15)
        self.assertEqual(proc.returncode, 73)
        self.assertEqual(self.queue.snapshot()['tasks']['position']['state'], 'QUEUED')
        self.assertEqual(self.advance(), self.advance())
        events = self.queue.snapshot()['events']
        self.assertEqual(len(self.votes()), 1)
        self.assertEqual([e['attempt'] for e in events if e['action'] == 'CLAIM'
                          and e['task'] == 'position'], [1, 2])

    def test_watch_surfaces_existing_provider_inspection_without_submitting(self):
        from aura import worker
        project = copytree(ROOT/'tests/fixtures/summary', self.project.parent/'design')
        design = dialogue.read(project/'design.json')
        design['review'] = dict(required=True)
        (project/'design.json').write_text(json.dumps(design))
        dialogue.begin(self.run_dir, project)
        dialogue.respond(self.run_dir, 'yes')
        state = self.queue.snapshot()
        module, = state['plan']['jobs']['a']['files']
        reply = dict(model='offline', done=True, message=dict(role='assistant', content=json.dumps(
            {module: (project/'reference'/module).read_text()})))
        with patch('aura.providers._request', return_value=json.dumps(reply).encode()):
            worker.generate(self.queue, state, 'a', dict(kind='ollama', model='offline'),
                            self.run_dir/'proposals/a-1.json')
        with patch('aura.handoffs.sleep') as pause:
            report, = handoffs.watch(self.run_dir, rounds=3)
            pause.assert_not_called()
        self.assertEqual(report['inspections'], ['a'])
        self.assertEqual(report['reviews'], [])
        self.assertEqual(self.queue.snapshot()['tasks']['a']['state'], 'BUILDING')

    def test_nonregular_or_missing_request_with_reply_never_casts_a_vote(self):
        import os
        self.start()
        self.submit()
        row = self.advance()['reviews'][0]
        path = self.run_dir/row['request']
        self.reply(row)
        path.unlink()
        self.assertTrue(handoffs.advance(self.run_dir)['issues'])
        self.assertFalse(path.exists())
        os.mkfifo(path)
        result = subprocess.run([sys.executable, '-B', '-m', 'aura', 'handoffs', self.run_dir],
                                cwd=ROOT, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(json.loads(result.stdout)['issues'])
        self.assertEqual(self.votes(), [])

    def test_watch_cli_stops_at_verification_and_rejects_invalid_polling(self):
        self.start()
        self.submit()
        for row in self.advance()['reviews']:
            self.reply(row)
        cli = [sys.executable, '-B', '-m', 'aura', 'handoffs', self.run_dir]
        result = subprocess.run([*cli, '--rounds', '2', '--interval', '60'], cwd=ROOT,
                                capture_output=True, timeout=15, check=True)
        line, = result.stdout.splitlines()
        self.assertEqual(json.loads(line)['verification'][0]['task'], 'position')
        self.assertEqual(self.queue.snapshot()['tasks']['position']['state'], 'SUBMITTED')
        for rounds, interval in [(0, 2), (3601, 2), (1, 0), (1, 61)]:
            with self.assertRaises(ValueError):
                list(handoffs.watch(self.run_dir, rounds, interval))

    def test_integration_veto_cannot_be_reopened_by_late_votes(self):
        self.start()
        for name in ('position', 'periods'):
            key = self.submit(name)
            for row in self.advance()['reviews']:
                self.reply(row)
            self.advance()
            self.queue.check(name, 'quality', key)
        first, second = self.advance()['reviews']
        self.reply(first, decision='REQUEST_CHANGES')
        self.assertEqual(self.advance()['state'], 'BLOCKED')
        self.reply(second)
        last = self.advance()
        self.assertEqual(last['state'], 'BLOCKED')
        self.assertEqual(last['superseded'], [second['request_id']])
        self.assertFalse(last['verification'] or last['developers'] or last['reviews'])
        self.assertEqual(self.queue.snapshot()['joins'], 0)
