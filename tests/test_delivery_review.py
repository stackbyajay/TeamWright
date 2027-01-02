"""Review the bundled public example, using the actual sandbox for the main path."""
import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from aura import delivery_repair as repair, delivery_review, paired_delivery


BASE = Path(__file__).resolve().parents[1] / 'examples/paired_review'


class Review(TestCase):
    def setUp(self):
        self.job = json.loads((BASE / 'submission.json').read_bytes())
        self.reference = (BASE / 'reference.py').read_text()
        self.prior = self.job['prior']
        self.final = self.prior['final']

    def run_review(self):
        original = copy.deepcopy(self.job)
        report, proposal = delivery_review.review(**self.job, reference=self.reference, trusted=True)
        self.assertEqual(self.job, original)
        self.assertEqual(report['provider_calls'], 0)
        self.assertEqual(report['status'] == 'READY_FOR_REVIEW', proposal is not None)
        return report, proposal

    def test_repairs_only_parse_assignment_and_replays_all_checks(self):
        result, proposal = self.run_review()
        self.assertIsNotNone(proposal, result)
        self.assertIn('except RecursionError:', proposal['cli'])
        self.assertIn('except (OSError, ValueError):', proposal['cli'])
        self.assertEqual(proposal['tests'], self.prior['test']['tests'])
        self.assertEqual(proposal['core'], self.final['core'])
        change = result['diagnosis']
        self.assertEqual(change['before']['deep_json'], 'UNCAUGHT_RECURSION')
        self.assertEqual(change['after'], dict(change['before'], deep_json='REJECTED', nested_json='REJECTED'))
        self.assertEqual(len(result['methods']), 4)
        self.assertEqual(result['methods'], result['baseline_passed'])
        self.assertEqual([row['status'] for row in result['handoffs']], ['READY'] * 3)

    def test_no_proposal_without_explicit_trust(self):
        for trust in (False, None, 1, 'yes'):
            with self.assertRaises(ValueError):
                delivery_review.review(**self.job, reference=self.reference, trusted=trust)

    def test_wrong_oracle_does_not_edit_tests_or_implementation(self):
        t = self.prior['test']
        t['tests'] = t['tests'].replace("'result': 9", "'result': 9000")
        result, proposal = self.run_review()
        self.assertIsNone(proposal)
        self.assertEqual(result['reason'], 'TEST_CONFLICT')
        self.assertIn('9 and 9000', result['oracle']['conflicts'][0]['detail'])
        self.assertNotIn('diagnosis', result)

    def test_unchanged_correct_command(self):
        self.job['arm'] = 'solo'
        self.final['cli'] = self.final['cli'].replace('OSError,', 'RecursionError, OSError,')
        result, proposal = self.run_review()
        self.assertIsNotNone(proposal, result)
        self.assertIsNone(result['diagnosis']['edit'])
        self.assertEqual(proposal['cli'], self.final['cli'])

    def test_corrupted_python_recovers_only_exact_draft(self):
        source = "token = r'\\n'\n" + self.final['core']
        self.prior['draft']['core'] = source
        self.final['core'] = source.replace('\n', r'\n')
        proposed, changes = repair.restore_draft(self.prior)
        self.assertEqual(proposed['core'], source)
        self.assertEqual([c['module'] for c in changes], ['core'])
        self.final['core'] += 'x'
        with self.assertRaises(ValueError):
            repair.restore_draft(self.prior)

    def test_scope_errors_in_any_python_field_block_before_assembly(self):
        for stage, fields in paired_delivery.FIELDS.items():
            for key in set(fields) - {'readme'}:
                with self.subTest(stage=stage, key=key), self.assertRaises(ValueError):
                    paired_delivery.validate(stage, {**self.prior[stage], key: 'return'})

    def test_unrelated_syntax_error_is_held(self):
        self.final['cli'] += 'if:'
        result, _ = self.run_review()
        self.assertEqual(result['reason'], 'INVALID_SUBMISSION')

    def test_oversize_brief_has_no_payload(self):
        self.job['brief'] *= 100
        result, _ = self.run_review()
        self.assertEqual(result['reason'], 'HOLD_INPUT_SIZE')
        self.assertNotIn('payload', result['handoffs'][0])

    def test_hold_on_missing_sandbox(self):
        with mock.patch.object(repair.trial_sandbox, 'run', return_value=(125, '', 'private')):
            result, _ = self.run_review()
        self.assertEqual(result['reason'], 'TEST_UNVERIFIED')
        self.assertNotIn('private', json.dumps(result))

    def test_failure_in_excluded_cli_is_not_counted_as_core_pass(self):
        t = self.prior['test']
        t['tests'] = t['tests'].replace("'result': 6", "'result': 7")
        result, proposal = self.run_review()
        self.assertIsNone(proposal)
        self.assertEqual(result['reason'], 'TEST_SUITE_INCOMPLETE')
        self.assertEqual(len(result['oracle']['excluded']), 1)
        self.assertEqual(len(result['baseline_passed']), 3)

    def test_invalid_readme_keeps_result_on_hold(self):
        self.final['readme'] = self.final['readme'].replace('\n', r'\n')
        result, _ = self.run_review()
        self.assertEqual(result['reason'], 'REVIEW_INSTRUCTIONS')

    def test_public_example_mismatch_and_invalid_contract(self):
        self.job['cases'][0]['output']['result'] = True
        result, _ = self.run_review()
        self.assertEqual(result['reason'], 'PROBES_INCOMPLETE')
        for cases in ([], None, self.job['cases'] * 5, [{'output': {}}]):
            with self.assertRaises(ValueError):
                repair.repair_json(self.final, cases)

    def test_no_repair_on_incomplete_parse_evidence(self):
        for source in ['pass', self.final['cli'].replace('json.loads', 'parse'),
                       self.final['cli'] * 2, self.final['cli'].replace('ValueError', 'Exception')]:
            with self.assertRaises(ValueError):
                repair._parse_handler(source)

    def test_supports_single_exception_and_non_ascii(self):
        source = self.final['cli'].replace('(OSError, ValueError)', 'ValueError as é')
        fixed, _ = repair._parse_handler('# €\n' + source)
        self.assertIn('except ValueError as é:', fixed)

    def test_failure_preserves_existing_report_and_no_artifacts(self):
        for body in ['open("out","wb").close()', 'open("extra","w").close()',
                     'open("in","w").close()', 'print("noise")']:
            files = dict(self.final, cli=body + '\nraise SystemExit(2)')
            with self.subTest(body=body), self.assertRaises(ValueError):
                repair._run(files, b'bad')

    def test_no_self_approval_and_no_overwriting_an_existing_destination(self):
        from tools import review_pair
        with TemporaryDirectory() as existing:
            args = ['review_pair', str(BASE/'submission.json'), str(BASE/'reference.py'),
                    existing, '--trusted-code']
            with mock.patch('sys.argv', args), self.assertRaises(FileExistsError):
                review_pair.main()
            self.assertFalse(list(Path(existing).iterdir()))

    def test_no_cover_for_recursion_after_decoding(self):
        source = self.final['cli'].replace('b.write_text(', 'raise RecursionError()\n        b.write_text(')
        fixed, _ = repair._parse_handler(source)
        with self.assertRaisesRegex(ValueError, 'unexpected command failure'):
            repair._run(dict(self.final, cli=fixed), b'{"n":0}')

    def test_only_direct_single_line_assignments(self):
        for expression in ['data = build(json.loads(a.read_text()))',
                           'data = json.loads("0"); other = build(data)',
                           'def helper(): return json.loads("0")']:
            source = self.final['cli'].replace("data = json.loads(a.read_text(encoding='utf-8'))", expression)
            with self.assertRaises(ValueError):
                repair._parse_handler(source)
