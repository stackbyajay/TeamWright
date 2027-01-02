"""Exercise the real threshold worker and offline command."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from aura import repair_cycle, threshold_repair as worker
from aura.engineering import digest
from tools import debug_trial


EXAMPLE = Path(__file__).resolve().parents[1] / 'examples' / 'threshold'


class ThresholdTests(TestCase):
    def setUp(self):
        self.job = json.loads((EXAMPLE / 'plan.json').read_bytes())
        self.source = (EXAMPLE / 'core.py').read_text()
        self.files = {'core.py': self.source}
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.home = Path(scratch.name) / 'trial'

    def test_cli_trial_and_separate_acceptance(self):
        args = [str(EXAMPLE), str(self.home), '--trusted-code']
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(debug_trial.main(args + ['attempt']), 0)
        report = json.loads(output.getvalue())
        self.assertEqual(report['result_digest'], digest(report['report']))
        self.assertFalse((self.home / 'review.json').exists())
        self.assertEqual(json.loads((self.home / 'candidate.json').read_bytes()),
                         {'core.py': self.source.replace(' > ', ' >= ')})
        self.assertEqual(report['report']['fixed'], ['equal', 'full', 'one'])
        self.assertEqual(report['report']['preserved'], ['high', 'low', 'near', 'over'])
        vote = ['review', '--reviewer', 'independent-checker', '--decision', 'ACCEPT',
                '--expected', report['result_digest'], '--note', 'Compare at equality.']
        with redirect_stdout(io.StringIO()):
            self.assertEqual(debug_trial.main(args + vote), 0)
        self.assertEqual(json.loads((self.home / 'review.json').read_bytes())['decision'], 'ACCEPT')
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            debug_trial.main(args + ['attempt'])
        self.assertEqual(error.exception.code, 2)

    def test_static_rule_all_four_comparisons_and_multibyte_offsets(self):
        for old, new in [('<', '<='), ('>=', '>'), ('>', '>='), ('<=', '<')]:
            with self.subTest(old=old):
                src = f'def build(x):\n    return x["量"] {old} 4  # retain {old}\n'
                _, _, _, _, predict = worker._predicate(src)
                actual, _ = predict({'量': 2})
                case = dict(source=src, public={'a': dict(input={'量': 2}, expected=actual),
                            'b': dict(input={'量': 4}, expected='=' not in old)},
                            measurements={'a': dict(actual=actual), 'b': dict(actual='=' in old)},
                            probe={'量': 4}, hint='Check equality.')
                diagnosis = worker.diagnose(case)
                self.assertIs(diagnosis['forecast'], '=' in old)
                self.assertIn('Check equality.', diagnosis['control'])
                self.assertEqual(worker.repair(dict(case, diagnosis=diagnosis)),
                                 src.replace(' ' + old + ' ', ' ' + new + ' '))

    def test_no_probe_for_unrecognized_program(self):
        for src in ('def build(x): return x["n"] + 1', 'def build(x): return 2 > 1',
                    'def build(x): return 0 < x["n"] < 5',
                    'def build(x: int): return x["n"] > 2', 'do_something()'):
            with self.subTest(src=src), mock.patch.object(worker.trial_sandbox, 'run') as run:
                with self.assertRaises(ValueError):
                    worker.observe({'core.py': src}, {'case': {'n': 3}})
                run.assert_not_called()

    def test_unrelated_fields_and_wrong_types_stop_before_probe(self):
        for patch in ({'extra': 4}, {'queued': True}, {'capacity': 2.0}):
            with self.subTest(patch=patch), mock.patch.object(worker.trial_sandbox, 'run') as run:
                with self.assertRaises(ValueError):
                    worker.observe(self.files, {'case': {'queued': 1, 'capacity': 3} | patch})
                run.assert_not_called()

    def test_unavailable_or_bad_measurement_does_not_fall_back(self):
        for response in [(125, '', 'blocked'), (0, '{}', ''), (0, '{"a":{"actual":1}}', '')]:
            with self.subTest(response=response), mock.patch.object(
                    worker.trial_sandbox, 'run', return_value=response):
                with self.assertRaises(ValueError):
                    worker.observe(self.files, {'a': {'queued': 1, 'capacity': 3}})

    def test_unequal_failure_cannot_be_explained_by_boundary(self):
        case = self.job['public']['low']
        with self.assertRaises(ValueError):
            worker.diagnose(dict(source=self.source, public={'low': dict(case, expected=True)},
                                 measurements={'low': dict(actual=False)},
                                 probe={'capacity': 2, 'queued': 2}))

    def test_contradictory_holdout_rejects_an_otherwise_correct_patch(self):
        plan = deepcopy(self.job)
        plan['private']['near']['expected'] = True
        result = repair_cycle.attempt(self.home, plan, self.files, worker.observe,
                                      worker.diagnose, worker.repair, trusted=True)
        self.assertEqual(result['status'], 'HOLD')
        self.assertEqual(result['failed'], ['near'])

    def test_refuse_writing_in_job_directory(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            debug_trial.main([str(EXAMPLE), str(EXAMPLE / 'trial'), '--trusted-code', 'attempt'])
