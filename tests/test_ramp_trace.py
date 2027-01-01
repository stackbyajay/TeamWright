"""Offline controls for the public trace and the independent grading key."""
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import ramp_trace as rt


class GainTrace(unittest.TestCase):
    def test_public_measurement_matches_starter(self):
        previous = sys.gettrace()
        task = rt.public_task()
        self.assertIs(previous, sys.gettrace())
        self.assertEqual(task, json.loads(json.dumps(task)))
        case = task['public']
        self.assertEqual(case['actual'], [0, 1, 2, 2])
        self.assertEqual(case['expected'], [0, 1, 1, 2])
        self.assertEqual(case['actual'], rt.starter()(**case['input']))
        self.assertEqual([r['credit'] for r in case['trace']], [2, 1, 0, 2])
        self.assertEqual([r['level'] for r in case['trace']], case['actual'])
        self.assertEqual([r['tick'] for r in case['trace']], [1, 2, 3, 4])
        self.assertEqual([r['target'] for r in case['trace']], case['input']['targets'])

    def test_public_packet_has_no_probe_answers_or_annotations(self):
        with patch.object(rt, 'private_key', side_effect=AssertionError('private path')):
            task = rt.public_task()
        self.assertEqual(set(task), {'contract', 'starter', 'numbered', 'public', 'probes'})
        self.assertEqual(set(task['public']), {'input', 'trace', 'actual', 'expected'})
        self.assertEqual(set(task['probes']), {'A', 'B'})
        for inputs in task['probes'].values():
            self.assertEqual(set(inputs), {'start', 'targets', 'num', 'den'})
            self.assertEqual(len(inputs['targets']), 5)
        self.assertEqual(task['numbered'].splitlines(),
                         [f'{i} {s}' for i, s in enumerate(task['starter'].splitlines(), 1)])

    def test_independent_key_and_line(self):
        key = rt.private_key()
        self.assertEqual(key, dict(line=6, first_wrong_tick=3,
                                   actual={'A': [0, 1, 0, 0, -1], 'B': [0, 2, 4, 4, 3]},
                                   expected={'A': [0, 1, 0, 0, -1], 'B': [0, 1, 3, 4, 3]}))
        source = rt.public_task()['starter']
        self.assertEqual(source.splitlines()[key['line'] - 1].strip(), 'if level == target:')

    def test_packet_is_fresh_each_time(self):
        rt.public_task()['probes']['B']['targets'].clear()
        self.assertEqual(len(rt.public_task()['probes']['B']['targets']), 5)

    def test_refuse_drift_before_compilation(self):
        with TemporaryDirectory() as d, patch.object(rt, '_FIXTURES', Path(d)):
            (Path(d) / 'starter.py').write_text('this is deliberately not code')
            with self.assertRaisesRegex(ValueError, 'fixture changed'):
                rt.public_task()

    def test_restore_trace_when_starter_raises(self):
        previous = sys.gettrace()
        with self.assertRaises(ZeroDivisionError):
            rt._trace(rt.starter(), dict(start=0, targets=[2], num=2, den=0))
        self.assertIs(previous, sys.gettrace())
