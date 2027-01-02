"""Replay a synthetic delivery with its own instructions and report checks."""
import json
from unittest import TestCase, mock

from aura import delivery_review


README = 'Café ☕\r\npython3 cli.py tea report.json\r\npython3 -m unittest\r\n'
CORE = 'def build(text): return {"count": len(text)}\n'
CLI = """import json
from pathlib import Path
import core

def main(argv):
    text, output = argv
    Path(output).write_text(json.dumps(core.build(text)))
    return 0
"""
TESTS = """import json, unittest
from pathlib import Path
import core, cli

class Count(unittest.TestCase):
    def test_build(self):
        self.assertEqual(core.build(''), {'count': 0})

    def test_command(self):
        output = Path('report.json')
        output.write_bytes(b'{"count": 7}')
        self.assertEqual(cli.main(['tea', str(output)]), 0)
        self.assertEqual(json.loads(output.read_bytes()), {'count': 3})

    def test_instructions(self):
        self.assertEqual(Path(__file__).with_name('README.md').read_bytes(), %r)
""" % README.encode('utf-8')
FILES = dict(core=CORE, cli=CLI, tests=TESTS, readme=README)
IDS = ['test_delivery.Count.test_' + name for name in ('build', 'command', 'instructions')]


class ReviewFiles(TestCase):
    def test_exact_readme_on_each_run(self):
        self.assertEqual(delivery_review._suite(FILES), (IDS, IDS))
        for changed in (README.replace('\r\n', '\n'), README.replace('é', 'e'), README.rstrip()):
            with self.subTest(readme=changed):
                self.assertEqual(delivery_review._suite(dict(FILES, readme=changed)), (IDS, IDS[:2]))

    def test_instructions_available_before_first_call(self):
        tests = TESTS + """
    def setUp(self):
        self.assertTrue(Path('README.md').read_bytes())
"""
        self.assertEqual(delivery_review._suite(dict(FILES, tests=tests)), (IDS, IDS))

    def test_missing_or_empty_readme_holds_before_execution(self):
        draft = dict(core=CORE, cli=CLI)
        for final in (draft, dict(draft, readme=''), dict(draft, readme=None)):
            prior = dict(draft=draft, test=dict(tests=TESTS), final=final)
            with self.subTest(final=final), mock.patch.object(
                    delivery_review.trial_sandbox, 'run') as run:
                report, proposal = delivery_review.review(
                    'Count characters.', 'solo', prior, CORE,
                    [{'input': 'tea', 'output': {'count': 3}}], trusted=True)
                run.assert_not_called()
                self.assertEqual((report['status'], report['reason']), ('HOLD', 'INVALID_SUBMISSION'))
                self.assertIsNone(proposal)

    def test_stale_report_malformed_json_and_command_error_remain_visible(self):
        for body in ('return 0', "Path(argv[1]).write_bytes(b'{')\n    return 0",
                     "raise PermissionError('cannot write report')"):
            with self.subTest(body=body):
                files = dict(FILES, cli='from pathlib import Path\ndef main(argv):\n    ' + body + '\n')
                self.assertEqual(delivery_review._suite(files), (IDS, [IDS[0], IDS[2]]))

    def test_missing_command_call_is_still_incomplete(self):
        tests = TESTS.replace("cli.main(['tea', str(output)])", '0')
        with self.assertRaisesRegex(ValueError, 'incomplete submitted suite'):
            delivery_review._suite(dict(FILES, tests=tests))

    def test_disabled_or_skipped_method_cannot_complete_suite(self):
        for prefix in ('def disabled', '@unittest.skip("pending")\n    def test',
                       '@unittest.expectedFailure\n    def test'):
            with self.subTest(prefix=prefix), self.assertRaises(ValueError):
                tests = TESTS.replace('def test_instructions', prefix + '_instructions')
                delivery_review._suite(dict(FILES, tests=tests))

    def test_inconsistent_pass_evidence_is_rejected(self):
        for passed, success in ((IDS[:2], True), (IDS, False), (['test_delivery.Old.test_docs'], False)):
            output = json.dumps([IDS, passed, success])
            with self.subTest(output=output), mock.patch.object(
                    delivery_review.trial_sandbox, 'run', return_value=(0, output, '')):
                with self.assertRaisesRegex(ValueError, 'invalid test evidence'):
                    delivery_review._suite(FILES)
