import io
import json
from contextlib import redirect_stdout
from pathlib import Path
from shutil import copytree
import tempfile
import unittest

from aura.__main__ import main
from aura.audit import audit
from aura.engineering import ROOT
from aura.intake import prepare, read_answers
from aura.dialogue import respond
from aura.queue import Queue


class Intake(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.run = self.root/'run'
        self.project = copytree(ROOT/'examples/capture_recovery', self.root/'project')
        self.file = self.project/'scope.json'
        self.scope = json.loads(self.file.read_text())
        self.answer = ['--answer', 'max_gap=2']

    def change(self, **fields):
        self.scope.update(fields)
        self.file.write_text(json.dumps(self.scope))

    def get(self, op, *args, code=0):
        output = io.StringIO()
        params = [] if op=='scope' else [str(self.run)]
        if op in ('new','scope'):
            params.append(str(self.project))
        with redirect_stdout(output):
            self.assertEqual(main([op,*params,*args]), code)
        return json.loads(output.getvalue())

    def test_question_stops_run(self):
        q = self.get('scope')
        self.assertEqual(list(q['questions']), ['max_gap'])
        self.assertEqual(self.get('new')['questions'],q['questions'])
        with self.assertRaisesRegex(ValueError, 'resolve'):
            respond(self.run,'yes')
        self.assertFalse((self.run/'run.db').exists())

    def test_preview_and_capacity(self):
        a = self.get('scope', *self.answer)
        self.assertEqual(a['status'],'AWAITING_CONFIRMATION')
        self.assertEqual(a['low']['elapsed_minutes'],6)
        self.assertEqual(a['high']['elapsed_minutes'],18)
        self.assertEqual(a['staffing']['managers'],3)
        self.assertEqual(a['staffing']['peak_builders'],2)
        self.assertEqual(a['staffing']['engineers'],3)
        b = self.get('scope',*self.answer,'--cap','1')
        self.assertEqual(b['high']['elapsed_minutes'],24)
        self.assertNotEqual(a['scope_id'],b['scope_id'])
        self.assertFalse((self.run/'run.db').exists())

    def test_missing_fields_ask_only_needed(self):
        del self.scope['acceptance']
        del self.scope['work_minutes']['render']
        self.change()
        q = self.get('new', *self.answer)
        self.assertEqual(q['status'],'NEEDS_INPUT')
        self.assertEqual(set(q['questions']),{'acceptance','work_minutes.render'})
        self.assertFalse((self.run/'run.db').exists())

    def test_absent_form(self):
        self.file.unlink()
        self.assertEqual(self.get('new')['status'],'NEEDS_INPUT')
        for opt in ('--cap','--budget'):
            with self.assertRaises(ValueError):
                self.get('scope',opt,'0')
        self.assertFalse((self.run/'run.db').exists())

    def test_bad_answers(self):
        for items in (['x'],['x='],['x=yes','x=no'],['x=??'],['x=TBD.'],['x=not sure']):
            with self.assertRaises(ValueError):
                read_answers(items)
        for option in ('max_gap=8','max_gap=-1','no=1'):
            with self.assertRaises(ValueError):
                self.get('new','--answer',option)
        self.assertFalse((self.run/'run.db').exists())

    def test_open_answers_reach_worker(self):
        self.change(questions={'policy':{'ask':'How should the demo handle loss?'}})
        args = ['--answer','policy=limit=2 packets']
        self.get('new',*args)
        report = respond(self.run,'yes')['scope']
        self.assertEqual(report['approval'],'explicit')
        self.get('dispatch')
        for file in (self.run/'outbox').glob('*.json'):
            packet=json.loads(file.read_text())
            self.assertIn('limit=2 packets',packet['brief'])
            self.assertIn(report['restatement'],packet['brief'])
            self.assertNotIn('private_baseline',str(packet))
        self.assertEqual(len(list((self.run/'outbox').glob('*.json'))),2)
        self.assertEqual(report,self.get('status')['scope'])

    def test_confirmation_gate_and_change(self):
        self.change(approval='confirm')
        q = self.get('new', *self.answer)
        self.assertEqual(q['status'],'AWAITING_CONFIRMATION')
        test = self.project/'private/test_integrated.py'
        test.write_text(test.read_text()+'\n')
        refreshed = respond(self.run,'yes')
        self.assertIn('notice',refreshed)
        self.assertNotEqual(refreshed['scope_id'],q['scope_id'])
        self.assertFalse((self.run/'run.db').exists())
        started = respond(self.run,'yes')
        self.assertEqual(started['scope']['approval'],'explicit')

    def test_mixed_duration_budget(self):
        self.change(work_minutes=dict(restore=[1,2],measure=[1,2],render=[2,2]),
                    review_minutes=[2,2],integration_minutes=[1,1],budget_minutes=9)
        report = self.get('scope',*self.answer,'--budget','1000')
        self.assertEqual(report['budget_minutes'],9)
        self.assertEqual(report['status'],'AWAITING_CONFIRMATION')
        self.assertGreaterEqual(report['planning_ceiling_minutes'],10)
        self.assertEqual(len(report['approval_reasons']),2)
        self.assertEqual(self.get('new',*self.answer)['status'],'AWAITING_CONFIRMATION')

    def test_long_work_dispatch(self):
        self.scope['work_minutes']['restore']=[5,55]
        self.change()
        self.get('new',*self.answer)
        respond(self.run,'yes')
        self.get('dispatch')
        s=Queue(self.run/'run.db').snapshot()
        self.assertEqual(s['tasks']['restore']['until']-s['events'][1]['at'],3600)

    def test_invalid_input(self):
        for field, bad in [('review_minutes',[True,2]),('acceptance',[]),
                           ('budget_minutes',False),('approval','yes'),('questions',{'abc':{'ask':'?'}}),
                           ('work_minutes',dict(restore=[1,56],measure=[1,2],render=[1,3]))]:
            old=self.scope.copy()
            self.change(**{field:bad})
            with self.subTest(field=field),self.assertRaises(ValueError):
                self.get('new')
            self.scope=old
        self.assertFalse((self.run/'run.db').exists())

    def test_freeze_inputs(self):
        self.get('new',*self.answer)
        respond(self.run,'yes')
        self.change(outcome='A different goal')
        self.assertNotEqual(self.get('status')['scope']['scope_id'],self.get('scope',*self.answer)['scope_id'])

    def test_saved_scope_and_replay(self):
        self.get('demo')
        fixture=copytree(ROOT/'examples/pcm',self.root/'pcm')
        self.assertEqual(audit(fixture,self.run)['scope'],'CHECKED')
        path=fixture/'scope.json'
        scope=json.loads(path.read_text())
        scope['work_minutes']['period']=[1,2]
        path.write_text(json.dumps(scope))
        with self.assertRaises(ValueError):
            audit(fixture,self.run)

    def test_changed_saved_types_block_audit(self):
        self.get('demo')
        path = self.run/'evidence.json'
        saved = json.loads(path.read_text())
        saved['plan']['scope']['staffing']['reviewers'] = True
        path.write_text(json.dumps(saved))
        with self.assertRaises(ValueError):
            audit(ROOT/'examples/pcm',self.run)

    def test_invalid_override(self):
        with self.assertRaises(ValueError):
            prepare(self.project,budget=0)
        self.change(questions={'policy':{'ask':'Which policy?', 'choices':['x','x']}})
        with self.assertRaisesRegex(ValueError,'distinct'):
            self.get('new')
