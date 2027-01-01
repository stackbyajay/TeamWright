"""Review allocations are planning records, separate from verification receipts."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import design, dialogue, intake
from aura.__main__ import main
from aura.hierarchy import hierarchy
from aura.organisation import authorize
from aura.queue import Queue
from aura.review_plan import allocate


ROOT = Path(__file__).resolve().parents[1]


class ReviewPlan(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.run = self.home/'run'
        self.project = copytree(ROOT/'examples/pcm', self.home/'project')
        self.path = self.project/'scope.json'
        self.spec = dialogue.read(ROOT/'tests/fixtures/summary/design.json')
        self.spec['contracts'] = [dict(self.spec['contracts'][-1], risk='standard')]

    def test_default_mission_does_not_add_execution_authority_or_calls(self):
        with patch('aura.providers.propose', side_effect=AssertionError('inference')):
            proposed = design.preview(self.spec)
        panel = proposed['review_plan']
        self.assertEqual(panel['status'], 'PLANNED')
        self.assertEqual(panel['verifier'], 'quality')
        self.assertEqual(panel['reviewers'][0]['owner'], 'review-code')
        self.assertFalse(panel['named_owners'])
        self.assertEqual(proposed['forecast']['staffing']['reviewers'], 1)
        self.assertEqual(proposed['hierarchy']['staffing']['verifiers'], 1)
        self.assertEqual(proposed['recommendation']['compute']['calls'], 1)
        self.assertFalse(proposed['dispatched'])

    def test_declared_reasons_raise_depth_without_extra_model_calls(self):
        for risk in ('complex_subsystem', 'organisational_memory', 'model_migration',
                     'scoring', 'conflicting_evidence'):
            with self.subTest(risk=risk):
                spec = dict(self.spec, review=dict(risks=[risk], owners=['first','second']))
                plan = design.preview(spec)
                self.assertEqual(plan['review_plan']['declared'], [risk])
                self.assertTrue(plan['review_plan']['named_owners'])
                self.assertEqual(plan['hierarchy']['staffing']['reviewers'], 2)
                self.assertEqual(plan['recommendation']['compute']['calls'], 1)

    def test_complexity_and_replacement_follow_structural_inputs(self):
        spec = dialogue.read(ROOT/'tests/fixtures/summary/design.json')
        panel = design.preview(spec)['review_plan']
        self.assertEqual(panel['signals'], ['elevated_contract','multiple_predecessors'])
        self.assertEqual(panel['coverage'], ['a','b','c'])
        self.assertEqual(len(panel['reviewers']), 2)
        jobs = {k:dict(needs=[]) for k in 'abcd'}
        self.assertEqual(allocate(jobs, {})['signals'], ['multiple_subteams'])
        team = dict(workforce=dict(employees={'ada':dict(epoch=2)}))
        route = dict(assignments={'a':dict(profile='ada', trial_skills=['write'])})
        panel = allocate({'a':jobs['a']}, {}, dict(management=team, routing=route))
        self.assertEqual(panel['signals'], ['replacement_on_trial'])

    def test_role_conflicts_and_incomplete_owner_lists_fail(self):
        self.spec['contracts'][0]['risk'] = 'elevated'
        for owners in (['first'], ['first','FIRST'], ['chief','b'], ['coordinator','b'],
                       ['quality','b'], ['a','engineer-a'], ['a','b','c'], ['a',True]):
            with self.subTest(owners=owners), self.assertRaises(ValueError):
                design.preview(dict(self.spec, review=dict(owners=owners)))
        with self.assertRaises(ValueError):
            allocate({'Upper':dict(needs=[])}, {'owners':['engineer-upper']})
        route = dict(assignments={'a':dict(profile='builder',trial_skills=[])})
        with self.assertRaises(ValueError):
            allocate({'a':dict(needs=[])}, {'owners':['Builder']}, dict(routing=route))

    def test_malformed_policy_cannot_lower_depth_or_claim_completion(self):
        for request in (False, 'high', dict(signed=True), dict(risks=['low']),
                        dict(risks='scoring'), dict(risks=[None]), dict(risks=['scoring']*2)):
            with self.subTest(request=request), self.assertRaises(ValueError):
                design.preview(dict(self.spec,review=request))
        report = design.preview(dict(self.spec,review=dict(risks=['scoring'])))['forecast']
        for field, value in [('reviewers',[]), ('status','SIGNED'), ('verifier','engineer-a'),
                             ('coverage', []), ('declared',[])]:
            changed = deepcopy(report)
            changed['review_plan'][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                hierarchy(changed)
        report['staffing']['verifiers'] = True
        with self.assertRaises(ValueError):
            hierarchy(report)

    def test_scope_new_and_locked_record_agree_and_replay(self):
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(['scope',str(self.project)]), 0)
        preview = json.loads(out.getvalue())
        offer = dialogue.begin(self.run, self.project)
        self.assertEqual(preview['scope_id'], offer['scope_id'])
        self.assertEqual(preview['review_plan'], offer['review_plan'])
        self.assertEqual(offer['staffing']['reviewers'], 1)
        settings = dialogue.read(self.path)
        settings['review'] = dict(risks=['conflicting_evidence'],owners=['ada','lin'])
        self.path.write_text(json.dumps(settings))
        refresh = dialogue.respond(self.run,'yes', fixture=True)
        self.assertIn('notice', refresh)
        self.assertEqual(refresh['staffing']['reviewers'], 2)
        self.assertNotEqual(refresh['scope_id'], offer['scope_id'])
        self.assertFalse((self.run/'run.db').exists())
        dialogue.respond(self.run,'yes', fixture=True)
        state = Queue(self.run/'run.db').snapshot()
        self.assertEqual(intake.rebuild(self.project,state), state['plan'])
        self.assertEqual(state['plan']['scope']['review_plan'], refresh['review_plan'])
        for actor in ('ada','lin'):
            with self.assertRaises(ValueError):
                authorize(state,'size','reviewer',actor)
        authorize(state,'size','reviewer','quality')
        state['plan']['scope']['review_plan']['status'] = 'SIGNED'
        self.assertNotEqual(intake.rebuild(self.project,state), state['plan'])

    def test_designed_scope_replays_sorted_storage_and_reserved_owners(self):
        project = ROOT/'tests/fixtures/summary'
        offer = dialogue.begin(self.run,project)
        self.assertEqual(offer['staffing']['reviewers'], 2)
        dialogue.respond(self.run,'yes',fixture=True)
        state = Queue(self.run/'run.db').snapshot()
        restored = json.loads(json.dumps(state,sort_keys=True))
        self.assertEqual(intake.rebuild(project,restored), state['plan'])
        self.assertEqual(hierarchy(restored['plan']['scope'])['staffing']['reviewers'],2)

    def test_legacy_consents_replay_without_adding_reviewers_retroactively(self):
        for project in (self.project, ROOT/'tests/fixtures/summary'):
            plan, report = intake.prepare(project)
            shown = dialogue.presentation(report,None)
            agreement = dict(reply='yes',turn=1,presentation_id=dialogue.digest(shown),
                turns=[dict(action='present',presentation=shown,turn=1)],attempt_limit=1)
            locked = dialogue.lock_plan(plan,report,agreement)
            saved = dict(plan=locked,cap=report['staffing']['cap'])
            self.assertNotIn('review_plan',report)
            self.assertEqual(intake.rebuild(project,saved), locked)
            self.assertIn('review_plan',intake.prepare(project,review=True)[1])
