"""Independent offline controls. No providers and no fallback candidate execution."""
import gzip
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from aura import human_eval as he


DATA = Path(__file__).resolve().parents[1] / 'vendor' / 'human-eval' / 'HumanEval.jsonl.gz'
KEY = 'HumanEval/2'
SOLUTION = '    return number - int(number)'


class InputChecks(unittest.TestCase):
    def test_first_ten_unedited_prompts(self):
        prompts = he.tasks(DATA)
        self.assertEqual(list(prompts), [f'HumanEval/{k}' for k in range(10)])
        with gzip.open(DATA, 'rt', encoding='utf-8') as src:
            for key, prompt in prompts.items():
                row = json.loads(next(src))
                self.assertEqual((key, prompt), (row['task_id'], row['prompt']))
                self.assertNotIn(row['test'], prompt)

    @patch('aura.human_eval.subprocess.run')
    def test_damaged_or_wrong_inputs_never_start_child(self, run):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / DATA.name
            for content in (DATA.read_bytes()[:-1], DATA.read_bytes() + b'!', b'invalid'):
                path.write_bytes(content)
                with self.assertRaises(ValueError):
                    he.tasks(path)
                self.assertEqual(he.grade(path, KEY, SOLUTION)['status'], 'ERROR')
        for key in ['HumanEval/10', 'HumanEval/00', 0, None, []]:
            self.assertEqual(he.grade(DATA, key, SOLUTION)['reason'], 'UNKNOWN_TASK')
        for reply in (None, [], b'', 12, '', '\n', '\ud800', 'a' * 16385, 'é' * 8193,
                      '```python\n' + SOLUTION + '\n```', '~~~\n' + SOLUTION + '\n~~~'):
            self.assertEqual(he.grade(DATA, KEY, reply)['status'], 'FAIL')
        run.assert_not_called()

    @patch('aura.human_eval.subprocess.run')
    def test_only_explicit_success_and_clean_workdir(self, run):
        for code in (0, 1, -9, 47, 49, 255):
            run.return_value = subprocess.CompletedProcess([], code)
            self.assertEqual(he.grade(DATA, KEY, SOLUTION)['status'], 'ERROR')
        args, kwargs = run.call_args
        self.assertEqual(args[0][1:4], ['-I', '-S', '-B'])
        self.assertEqual(kwargs['input'], SOLUTION.encode())
        self.assertEqual(kwargs['env'], {})
        self.assertFalse(Path(kwargs['cwd']).exists())
        self.assertGreater(kwargs['timeout'], 0)
        for problem in (OSError(), subprocess.TimeoutExpired([], 5)):
            run.side_effect = problem
            self.assertEqual(he.grade(DATA, KEY, SOLUTION)['status'], 'ERROR')
        self.assertEqual(run.call_count, 8)


class IsolatedChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        probe = he.grade(DATA, KEY, SOLUTION)
        if probe['reason'] == 'ISOLATION_UNAVAILABLE':
            raise unittest.SkipTest('requires Linux libseccomp and resource limits')
        if probe['status'] != 'PASS':
            raise AssertionError(probe)

    def test_all_reference_solutions_and_known_wrong(self):
        prompts = he.tasks(DATA)
        with gzip.open(DATA, 'rt', encoding='utf-8') as src:
            for key in prompts:
                row = json.loads(next(src))
                with self.subTest(task=key):
                    self.assertEqual(he.grade(DATA, key, row['canonical_solution'])['status'], 'PASS')
                    self.assertEqual(he.grade(DATA, key, '    return None')['status'], 'FAIL')

    def test_verbatim_body_only(self):
        for answer in [SOLUTION, '\n' + SOLUTION + '\r\n']:
            self.assertEqual(he.grade(DATA, KEY, answer)['status'], 'PASS')
        for answer in ['return number % 1', '# incomplete', '    return (',
                       SOLUTION + '\npass', SOLUTION + '\ndef extra(): pass',
                       'def truncate_number(number):\n' + SOLUTION]:
            with self.subTest(answer=answer):
                self.assertEqual(he.grade(DATA, KEY, answer)['status'], 'FAIL')
        self.assertEqual(he.grade(DATA, KEY, '    return 0.5')['reason'], 'ASSERTION_FAILED')
        self.assertEqual(he.grade(DATA, KEY, '    return 1/0')['reason'], 'RUNTIME_EXCEPTION')

    def test_abstain_on_out_of_scope_constructs(self):
        for line in ['import math', 'return number.__class__', 'return globals()',
                     'return f(number)', 'return number.append', 'return number.unknown()',
                     'def extra():\n        import math']:
            with self.subTest(line=line):
                result = he.grade(DATA, KEY, '    ' + line + '\n' + SOLUTION)
                self.assertEqual(result, dict(status='ERROR', reason='UNSUPPORTED_SYNTAX'))
