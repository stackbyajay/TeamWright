"""Exercise the public offline planner, re-planning and the ordinary approval boundary."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aura import dialogue
from aura.__main__ import main
from aura.design import preview
from aura.engineering import digest, ROOT
from aura.requirements_plan import plan


CAPTURE = (ROOT / 'examples/requirements/capture.txt').read_text(encoding='utf-8')
FLOOR = {'rounding': 'floor'}
FORK = """Goal: Validate a run.
Outcome: Return a verdict.
Constraint: Use exact integers.
Inputs: text, target
Deliver: report
Produce counts from text | Count passing checks.
Produce minimum from target | Reject negative targets.
Produce report from counts, minimum | Require an inclusive threshold. | elevated
"""


class Planning(unittest.TestCase):
    def setUp(self):
        for name in ('lead', 'propose', '_request'):
            mock = self.enterContext(patch('aura.providers.' + name))
            self.addCleanup(mock.assert_not_called)

    def test_requires_clarification_and_no_guess(self):
        result = plan(CAPTURE)
        self.assertEqual(result['status'], 'NEEDS_INPUT')
        self.assertEqual(result['questions']['rounding']['choices'], ['floor', 'ceiling'])
        for key in ('design', 'search', 'mission'):
            self.assertNotIn(key, result)
        self.assertFalse(result['dispatched'])

    def test_non_answers_cannot_hide_in_a_sentence(self):
        for choice in ('unsure', 'maybe', '___', 'undecided'):
            result = plan(CAPTURE.replace('floor', choice), {'rounding': choice})
            self.assertEqual(result['status'], 'NEEDS_REVISION')
            self.assertNotIn('design', result)

    def test_reordering_an_input_list_does_not_change_requirements(self):
        revised = plan(FORK.replace('text, target', 'target, text'), previous=plan(FORK))
        self.assertEqual(revised['revision']['affected'], [])

    def test_structural_issue_takes_precedence(self):
        bad = CAPTURE.replace('from records', 'from packets')
        result = plan(bad)
        self.assertEqual(result['status'], 'NEEDS_REVISION')
        self.assertIn('rounding', result['questions'])
        self.assertIn('packets', result['issues'][0]['message'])
        self.assertEqual(result['issues'][0]['line'], 7)

    def test_refuse_unsupported_or_lost_work(self):
        for bad, reason in (
            (FORK.replace('from text', 'from text, report'), 'Cyclic'),
            (FORK.replace('from text', 'from counts, text'), 'Cyclic'),
            (FORK.replace('Deliver: report', 'Deliver: score'), 'Missing deliverable'),
            (FORK.replace('from counts, minimum', 'from counts'), 'does not contribute'),
            (FORK.replace('Inputs: text', 'Inputs: counts, text'), 'cannot also'),
            (FORK.replace('Inputs: text', 'Inputs: spare, text'), 'Unused external'),
            (FORK + ''.join(f'Produce spare{i} from none | Return zero.\n' for i in range(5)), 'seven')
        ):
            with self.subTest(reason=reason):
                result = plan(bad)
                self.assertEqual(result['status'], 'NEEDS_REVISION')
                self.assertIn(reason, str(result['issues']))
                self.assertNotIn('design', result)

    def test_parallel_workers_and_review(self):
        result = plan(FORK)
        self.assertEqual(result['search']['selected']['cap'], 2)
        self.assertEqual(result['search']['evaluated'], 1)
        self.assertEqual(result['mission']['tasks'][-1]['needs'], ['a', 'b'])
        self.assertEqual(result['trace']['report']['sources'], {'minimum': 'b', 'counts': 'a'})
        self.assertEqual(result['trace']['counts']['sources'], {'text': 'external'})
        self.assertIn('elevated_contract', result['review_plan']['signals'])
        self.assertEqual(preview(result['design'])['mission'], result['mission'])

    def test_alternatives_reduce_handoffs_and_keep_coverage(self):
        result = plan(CAPTURE, FLOOR)
        search = result['search']
        self.assertEqual(search['evaluated'], 7)
        self.assertEqual(search['selected']['handoffs'], 2)
        self.assertEqual(search['separate']['handoffs'], 5)
        self.assertLess(search['selected']['high'], search['separate']['high'])
        self.assertTrue(all(r['targets'] == ['report'] for r in result['trace'].values()))
        self.assertIn('floor', result['trace']['delay']['check'])
        self.assertFalse(result['dispatched'])

    def test_exclude_mutual_module_dependencies(self):
        # The direct counts->report edge permits a connected pair, but the
        # indirect counts->minimum->report path would make the owners cyclic.
        source = FORK.replace('from target', 'from target, counts').replace(' | elevated', '')
        result = plan(source)
        self.assertEqual(result['search']['cyclic'], 1)
        self.assertEqual(result['search']['evaluated'], 4)
        self.assertEqual(len(result['mission']['tasks']), 1)

    def test_deadline_and_explicit_cap_survive_export(self):
        self.assertEqual(plan(FORK, budget=51)['status'], 'NEEDS_REVISION')
        draft = plan(FORK, budget=52, cap=2)
        self.assertEqual(draft['status'], 'DRAFT')
        self.assertEqual(draft['design']['deadline_minutes'], 52)
        self.assertEqual(draft['design']['limits']['workers'], 2)
        held = plan(FORK, budget=52, cap=1)
        self.assertEqual(held['search']['feasible'], 0)
        self.assertNotIn('design', held)
        self.assertFalse(held['delegation']['first_after_confirmation'])

    def test_maximum_length_names_do_not_collide(self):
        a, b = 's' * 63 + 'a', 's' * 63 + 'b'
        result = plan(FORK.replace('counts', a).replace('minimum', b))
        names = [t['module'] for t in result['mission']['tasks']]
        self.assertEqual(len(set(names)), 3)
        self.assertLessEqual(max(map(len, names)), 64)

    def test_reject_expansion_across_fields(self):
        source = FORK + 'Ask option: Which? | one | ' + 'x'*4000 + '\n'
        source += ''.join(f'Constraint: Line {i} {{option}}\n' for i in range(18))
        result = plan(source, {'option': 'x'*4000})
        self.assertEqual(result['status'], 'NEEDS_REVISION')
        self.assertIn('expanded brief', str(result['issues']))

    def test_revision_cannot_assert_an_approval(self):
        original = plan(FORK)
        revised = plan(FORK, cap=1, previous=original)
        revised['revision']['approval_carried'] = True
        del revised['plan_id']
        revised['plan_id'] = digest(revised)
        with self.assertRaisesRegex(ValueError, 'invalid previous revision'):
            plan(FORK, previous=revised)

    def test_bad_limits_are_never_defaulted(self):
        for options in (dict(cap=False), dict(cap=0), dict(cap=5), dict(budget=True), dict(budget=0)):
            with self.assertRaises(ValueError):
                plan(FORK, **options)

    def test_revision_scoped_to_dependent_outputs(self):
        old = plan(CAPTURE, FLOOR)
        revised = plan(CAPTURE, {'rounding': 'ceiling'}, previous=old)
        self.assertEqual(revised['revision']['changed'], ['delay'])
        self.assertEqual(revised['revision']['affected'], ['delay', 'report'])
        self.assertFalse(revised['revision']['approval_carried'])
        self.assertNotEqual(revised['plan_id'], old['plan_id'])
        held = plan(CAPTURE, previous=revised)
        self.assertEqual(held['status'], 'NEEDS_INPUT')
        self.assertEqual(held['revision']['comparison'], 'pending')

    def test_removed_dependency_and_changed_owners(self):
        old = plan(CAPTURE, FLOOR)
        changed = CAPTURE.replace('gaps, delay', 'timestamps, delay')
        changed = '\n'.join(s for s in changed.splitlines() if not s.startswith('Produce gaps'))
        revision = plan(changed, FLOOR, previous=old)['revision']
        self.assertEqual(revision['affected'], ['gaps', 'report'])
        self.assertIn('timestamps', revision['reassigned'])

    def test_global_scope_and_budget_are_distinct(self):
        old = plan(FORK)
        scope = plan(FORK.replace('exact', 'unsigned'), previous=old)['revision']
        self.assertEqual(scope['scope'], ['constraints'])
        self.assertEqual(scope['affected'], ['counts', 'minimum', 'report'])
        budget = plan(FORK, budget=55, previous=old)['revision']
        self.assertEqual(budget['affected'], [])
        self.assertTrue(budget['limits_changed'])

    def test_line_order_does_not_select_different_owners(self):
        old = plan(FORK)
        new = plan('\n'.join(reversed(FORK.splitlines())), previous=old)
        self.assertEqual(old['design'], new['design'])
        self.assertEqual(old['search'], new['search'])
        self.assertEqual(new['revision']['changed'], [])
        self.assertNotEqual(old['plan_id'], new['plan_id'])

    def test_edited_draft_rejected_even_with_recomputed_digest(self):
        forged = deepcopy(plan(FORK))
        forged['design']['goal'] = 'Another goal'
        with self.assertRaisesRegex(ValueError, 'digest'):
            plan(FORK, previous=forged)
        del forged['plan_id']
        forged['plan_id'] = digest(forged)
        with self.assertRaisesRegex(ValueError, 'replay'):
            plan(FORK, previous=forged)
        with self.assertRaises(ValueError):
            plan(FORK, previous=plan(CAPTURE))


class RequirementsCLI(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.brief = self.root / 'brief.txt'
        self.brief.write_text(CAPTURE)
        self.dest = self.root / 'design.json'

    def cli(self, *args, op='design'):
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main([op, '--requirements', str(self.brief), *map(str, args)]), 0)
        return json.loads(output.getvalue())

    def test_write_only_one_ready_draft(self):
        self.cli('--write', self.dest)
        self.cli('--write', self.dest, '--answer', 'rounding=floor', '--budget', '1')
        self.assertFalse(self.dest.exists())
        result = self.cli('--write', self.dest, '--answer', 'rounding=floor', op='plan')
        self.assertEqual(dialogue.read(self.dest), result['design'])
        with self.assertRaises(FileExistsError):
            self.cli('--write', self.dest, '--answer', 'rounding=ceiling')
        self.assertEqual(dialogue.read(self.dest), result['design'])

    def test_restart_and_compare(self):
        old = self.cli('--answer', 'rounding=floor')
        saved = self.root / 'previous.json'
        saved.write_text(json.dumps(old))
        self.assertEqual(self.cli('--previous', saved)['status'], 'NEEDS_INPUT')
        fresh = self.cli('--previous', saved, '--answer', 'rounding=ceiling')
        self.assertEqual(fresh['revision']['previous'], old['plan_id'])
        self.assertEqual(fresh['revision']['changed'], ['delay'])
        self.assertEqual(dialogue.read(saved), old)

    def test_no_mixed_sources_or_implicit_provider(self):
        with patch('aura.providers.lead') as provider:
            for args in (('--profile', 'local'), ('--model', 'test'), ('--config', 'x'),
                         ('--session', 'x'), ('--goal', 'a'), ('extra',), ('--answer', 'rounding= floor'),
                         ('--answer', 'rounding=floor', '--answer', 'rounding=floor')):
                with self.assertRaises(ValueError):
                    self.cli(*args)
            with self.assertRaises(ValueError):
                main(['design', '--goal', 'a', '--answer', 'a=b'])
            provider.assert_not_called()

    def test_malformed_previous_does_not_write(self):
        for text in ('null', '{}', '{"x":0,"x":0}', '[]', 'not JSON'):
            saved = self.root / 'previous.json'
            saved.write_text(text)
            with self.assertRaises(ValueError):
                self.cli('--answer', 'rounding=floor', '--previous', saved, '--write', self.dest)
            self.assertFalse(self.dest.exists())

    def test_exported_scope_change_invalidates_agreement(self):
        self.brief.write_text(FORK)
        result = self.cli('--write', self.dest)
        for folder in ('base', 'public', 'private'):
            (self.root / folder).mkdir()
        for task in result['mission']['tasks']:
            name = task['module']
            (self.root / f'brief_{name}.md').write_text('Implement the recorded check.')
            (self.root / 'base' / f'{name}.py').write_text('value = 0')
            for side in ('public', 'private'):
                (self.root / side / f'test_{name}.py').write_text('assert True')
        (self.root / 'private/test_integrated.py').write_text('assert True')
        run = self.root / 'run'
        original = dialogue.begin(run, self.root)
        self.assertEqual(original['status'], 'AWAITING_CONFIRMATION')
        self.brief.write_text(FORK.replace('inclusive', 'strict'))
        self.dest.rename(self.root / 'first.json')
        self.cli('--write', self.dest)
        new = dialogue.respond(run, 'yes', fixture=True)
        self.assertNotEqual(original['scope_id'], new['scope_id'])
        self.assertIn('notice', new)
        self.assertFalse((run / 'run.db').exists())
