"""Qualification boundaries for collaborative local debugging."""
from copy import deepcopy
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

from aura import repair_team as rt


class RepairTeam(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.public = self.root / 'public'
        self.private = self.root / 'private'
        self.edits = self.root / 'changes'
        for d in (self.public, self.private, self.edits):
            d.mkdir()
        self.before = {'core.py': 'def mag(n):\n    return n\n',
                       'pipeline.py': 'from core import mag\ndef solve(n):\n    return mag(n)\n',
                       'README.md': 'Return twice the magnitude of an integer.',
                       'cli.py': 'from pipeline import solve\nprint(solve(int(input())))\n'}
        self.after = {'core.py': self.before['core.py'].replace('return n', 'return abs(n)'),
                      'pipeline.py': self.before['pipeline.py'].replace('return mag', 'return 2 * mag')}
        for name, data in self.before.items():
            (self.public / name).write_text(data)
        for name, data in self.after.items():
            (self.edits / name).write_text(data)
        suite = ('import unittest, pipeline\nclass Values(unittest.TestCase):\n'
                 '    def test_ok(self): self.assertEqual(pipeline.solve(0), 0)\n'
                 '    def test_bad(self): self.assertEqual(pipeline.solve(-3), 6)\n')
        (self.public / 'test_public.py').write_text(suite)
        (self.private / 'test_hidden.py').write_text(suite.replace('-3), 6', '-4), 8'))
        (self.private / 'commands.json').write_text(json.dumps([
            dict(input=-8, expected=16), dict(input=5, expected=10)]))
        self.why = dict(causes={'core.py':dict(line=2,reason='Sign retained.'),
                                'pipeline.py':dict(line=3,reason='Missing factor of two.')},
                        principle='Apply magnitude before scaling.')
        self.obs = rt.inspect(self.root, trusted=True)
        self.assign = dict(analyst='A', engineer='B', reviewer='C', topic='scale',
                           expected=self.obs['inspection_id'])
        self.packet = rt.handoff(self.obs, self.why, **self.assign)

    def verify(self, **more):
        args = dict(expected=self.packet['handoff_id'], trusted=True)
        return rt.verify(self.root, self.packet, self.edits, **{**args, **more})

    def test_ranking_and_ambiguous_controls(self):
        files = {'core.py':'a\nb\nc\n'}
        rows = {'x':dict(passed=False, lines={'core.py':[1,2,3]}),
                'y':dict(passed=True, lines={'core.py':[1]})}
        self.assertEqual([r['line'] for r in rt._rank(rows, files)], [2,3,1])
        for row in rows.values():
            with self.assertRaises(ValueError):
                rt._rank({'only': row}, files)

    def test_no_implicit_execution(self):
        for missing in (False, 1, 'yes', None):
            with self.assertRaises(ValueError):
                rt.inspect(self.root, trusted=missing)
            with self.assertRaises(ValueError):
                self.verify(trusted=missing)

    def test_stale_inputs_held(self):
        with self.assertRaises(ValueError):
            self.verify(expected='stale')
        (self.public / 'README.md').write_text('changed')
        with self.assertRaises(ValueError):
            self.verify()

    def test_diagnosis_must_explain_reached_lines(self):
        for line in (True, 1, 999, '2'):
            why = deepcopy(self.why)
            why['causes']['core.py']['line'] = line
            with self.assertRaises(ValueError):
                rt.handoff(self.obs, why, **self.assign)
        del self.why['causes']['core.py']
        self.packet = rt.handoff(self.obs, self.why, **self.assign)
        with self.assertRaisesRegex(ValueError, 'recorded cause'):
            self.verify()

    def test_role_aliases(self):
        for who in ('a', 'B', 'Ｂ'):
            with self.assertRaises(ValueError):
                rt.handoff(self.obs, self.why, **dict(self.assign, reviewer=who))

    def test_proposal_inventory(self):
        extra = self.edits / 'cli.py'
        extra.write_text('replacement')
        with self.assertRaises(ValueError):
            self.verify()
        extra.unlink()
        path = self.edits / 'core.py'
        path.unlink()
        path.symlink_to(self.public / path.name)
        with self.assertRaises(ValueError):
            self.verify()

    def test_partial_repair_holds(self):
        (self.edits / 'pipeline.py').write_text(self.before['pipeline.py'])
        out = self.verify()
        self.assertEqual(out['reason'], 'INCOMPLETE_REPAIR')
        self.assertEqual(out['suites']['hidden']['remaining'], 1)
        self.assertNotIn('archive_sha256', out)

    def test_noncontributing_edit_holds(self):
        (self.edits / 'core.py').write_text('def mag(n): return 2 * abs(n)\n')
        (self.edits / 'pipeline.py').write_text(self.before['pipeline.py']+'# formatting\n')
        out = self.verify()
        self.assertEqual(out['reason'], 'UNSUPPORTED_EDIT')
        self.assertEqual(out['suites']['hidden']['reverted']['pipeline.py'], 0)

    def test_command_inputs_and_wrong_output(self):
        archive = rt._archive(dict(self.before, **{'test_public.py':'unused'}))
        case = dict(input=-1, expected=2)
        for seq in ([case], [case,case], [case,dict(input=3,expected=6)]):
            with self.assertRaises(ValueError):
                rt._recipient(archive, seq)

    def test_archive_is_reproducible_and_public(self):
        data = dict(self.before, **self.after, **{'test_public.py': 'public'})
        archive = rt._archive(data)
        self.assertEqual(archive, rt._archive(dict(reversed(list(data.items())))))
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            self.assertEqual(z.namelist(), sorted(data))
            self.assertEqual(z.read('core.py'), self.after['core.py'].encode())

    def test_review_and_transfer(self):
        result = self.verify()
        self.assertEqual(result['status'], 'READY_FOR_REVIEW')
        self.assertFalse(result['approved'])
        self.assertEqual(result['suites']['hidden']['reverted'], {'core.py':1, 'pipeline.py':1})
        args = dict(expected=result['result_id'], reviewer='C', decision='ACCEPT',
                    note='Checked scaling and sign.', trusted=True)
        def review(**kwargs):
            return rt.review(self.root, self.packet, self.edits, **{**args, **kwargs})
        with self.assertRaises(ValueError):
            review(reviewer='B')
        with patch.object(rt, '_evaluate', return_value=(result,b'local')):
            with self.assertRaises(ValueError):
                review(expected='old')
            record, data = review(decision='REJECT')
            self.assertIsNone(data)
            self.assertIsNone(record['lesson'])
            accepted, _ = review()
        lesson = accepted['lesson']
        self.assertEqual(lesson['principle'], self.why['principle'])
        self.assertEqual(lesson['review_id'], accepted['review']['review_id'])
        opts = dict(self.assign, lesson=lesson, lesson_pin=lesson['lesson_id'])
        with self.assertRaises(ValueError):
            rt.handoff(self.obs, self.why, **opts)
        (self.public / 'core.py').write_text('def mag(n):\n    return -abs(n)\n')
        other = rt.inspect(self.root, trusted=True)
        opts['expected'] = other['inspection_id']
        hand = rt.handoff(other, self.why, **opts)
        self.assertEqual(hand['advice'], lesson['principle'])
        for bad in (dict(lesson_pin='old'), dict(lesson=None), dict(topic='other'),
                    dict(lesson=dict(lesson, principle='changed'))):
            with self.assertRaises(ValueError):
                rt.handoff(other, self.why, **{**opts, **bad})

    def test_hidden_regression_blocks_public_success(self):
        (self.private / 'test_hidden.py').write_text(
            'import unittest, pipeline\nclass More(unittest.TestCase):\n'
            '    def test_private_value(self): self.assertEqual(pipeline.solve(3), 3)\n')
        out = self.verify()
        self.assertEqual(out['status'], 'HOLD')
        self.assertEqual(out['suites']['public']['remaining'], 0)
        self.assertEqual(out['suites']['hidden']['regressed'], 1)
        self.assertNotIn('test_private_value', json.dumps(out))

    def test_mutated_diagnosis_fails_before_replay(self):
        original = self.packet['handoff_id']
        self.packet['diagnosis']['principle'] = 'New claim.'
        with patch.object(rt.fault_trace, 'trace') as trace:
            with self.assertRaises(ValueError):
                self.verify(expected=original)
            trace.assert_not_called()

    def test_joint_interface_change_reports_no_invented_failures(self):
        for name, body in self.after.items():
            (self.edits / name).write_text(body.replace('mag', 'magnitude'))
        result = self.verify()
        self.assertEqual(result['incompatible_on_revert'], list(rt.MODULES))
        self.assertEqual(result['status'], 'READY_FOR_REVIEW')
        for row in result['suites'].values():
            self.assertEqual(row['reverted'], {'core.py':None, 'pipeline.py':None})
            self.assertEqual(row['remaining'], 0)

    def test_import_probe_fails_closed(self):
        with patch.object(rt.trial_sandbox, 'run') as sandbox:
            for failure in [(125, '', ''), (0, 'unexpected', ''), (0, 'OK\n', 'error')]:
                sandbox.return_value = failure
                with self.assertRaises(ValueError):
                    rt._missing_import(self.before)
            sandbox.side_effect = [(0,'OK\n',''), (0,'MISSING_IMPORT\n','')]
            with self.assertRaises(ValueError):
                rt._missing_import(self.before)
