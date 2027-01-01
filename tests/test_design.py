import io
import json
import random
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from shutil import copytree
from unittest.mock import patch

from aura import dialogue
from aura.__main__ import main
from aura.design import design, preview
from aura.engineering import ROOT
from aura.intake import rebuild
from aura.queue import Queue

PROJECT = ROOT/'examples/fieldlog'
QA = ROOT/'evidence/staffing-study/qa'


class Design(unittest.TestCase):
    def setUp(self):
        self.spec = dialogue.read(PROJECT/'design.json')

    def test_independent_contract_and_minutes_match(self):
        plan = design(self.spec)
        self.assertEqual(plan['mission'],dialogue.read(QA/'mission.json'))
        frozen = dialogue.read(QA/'scope.json')
        for key in ['cap','work_minutes','review_minutes','integration_minutes']:
            self.assertEqual(plan['scope'][key],frozen[key])
        result = preview(self.spec)
        self.assertFalse(result['dispatched'])
        self.assertEqual(result['delegation']['first_after_confirmation'],['a','b'])
        self.assertEqual(result['delegation']['waiting_for_dependencies'],['c'])
        self.assertEqual([(o['low'],o['high']) for o in result['recommendation']['options']],
                         [(36,72),(28,56),(28,56)])
        self.assertEqual(result['recommendation']['compute']['output_ceiling'],3072)

    def test_unordered_contracts_and_grouped_ownership(self):
        original = design(self.spec)['mission']
        random.Random(440).shuffle(self.spec['contracts'])
        self.assertEqual(design(self.spec)['mission'],original)
        self.spec['contracts'].append(dict(module='field_samples',produces='count',reads=['samples'],
                                           check='Count received values',risk='standard'))
        grouped = design(self.spec)
        self.assertEqual(grouped['mission'],original)
        self.assertEqual(grouped['recommendation']['basis']['a']['internal_contracts'],2)
        self.assertEqual(grouped['scope']['work_minutes']['a'],[10,20])

    def test_deadline_and_worker_limits(self):
        self.assertEqual(design(self.spec,budget=72)['scope']['cap'],1)
        self.assertEqual(design(self.spec,budget=71)['scope']['cap'],2)
        self.assertEqual(design(self.spec,cap=1)['scope']['cap'],1)
        self.spec['deadline_minutes']=55
        failed = preview(self.spec,budget=600)
        self.assertEqual(failed['status'],'NEEDS_REVISION')
        self.assertEqual(failed['delegation']['first_after_confirmation'],[])
        self.assertEqual(failed['forecast']['approval_reasons'],failed['recommendation']['blockers'])

    def test_missing_inputs_and_circular_handoff(self):
        self.spec['inputs']=[]
        with self.assertRaisesRegex(ValueError,'external inputs'):
            design(self.spec)
        self.spec['inputs']=['text','intervals']
        self.spec['contracts'][1]['reads']=['report']
        with self.assertRaisesRegex(ValueError,'cyclic'):
            design(self.spec)
        self.spec['contracts'][1]['reads']=['intervals']
        self.spec['contracts'].append(dict(module='field_windows',produces='extra',reads=['report'],
                                           check='Publish a record',risk='standard'))
        with self.assertRaisesRegex(ValueError,'circular module'):
            design(self.spec)

    def test_ambiguous_or_oversized_work(self):
        for attr, value in [('produces','windows'),('produces','text'),('reads',['samples','samples']),
                            ('module','integrated'), ('module','json'), ('risk','low'), ('check','todo')]:
            spec=dialogue.read(PROJECT/'design.json')
            spec['contracts'][0][attr]=value
            with self.subTest(attr=attr,value=value),self.assertRaises(ValueError):
                design(spec)
        for i in range(12):
            self.spec['contracts'].append(dict(self.spec['contracts'][1],produces=f'entry_{i}'))
        with self.assertRaisesRegex(ValueError,'overloaded'):
            design(self.spec)

    def test_incomplete_answers_and_invalid_caps(self):
        self.spec['questions']={'boundary':dict(ask='Which endpoint is excluded?')}
        result=preview(self.spec)
        self.assertEqual(result['status'],'NEEDS_INPUT')
        self.assertFalse(result['dispatched'])
        self.assertFalse(result['delegation']['first_after_confirmation'])
        for k in self.spec['limits']:
            with self.subTest(field=k),self.assertRaises(ValueError):
                design(dict(self.spec,limits=dict(self.spec['limits'],**{k:True})))

    def test_offline_cli_without_project(self):
        with tempfile.TemporaryDirectory() as folder, patch('aura.providers.lead') as lead:
            src=Path(folder)/'input.json'
            src.write_text(json.dumps(self.spec))
            out=io.StringIO()
            with redirect_stdout(out):
                main(['design',str(src),'--cap','4'])
            lead.assert_not_called()
            self.assertEqual(json.loads(out.getvalue())['status'],'DRAFT')
            self.assertEqual(list(Path(folder).iterdir()),[src])


class Agreement(unittest.TestCase):
    def setUp(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.project=copytree(ROOT/'tests/fixtures/summary',root/'project')
        self.file=self.project/'design.json'
        self.spec=dialogue.read(self.file)
        self.folder=root/'run'
        self.db=self.folder/'run.db'

    def test_infeasible_deadline_does_not_open_queue(self):
        shown=dialogue.begin(self.folder,self.project,budget=55)
        self.assertEqual(shown['status'],'NEEDS_REVISION')
        with self.assertRaises(ValueError):
            dialogue.respond(self.folder,'yes',fixture=True)
        self.assertFalse(self.db.exists())
        changed=dialogue.respond(self.folder,'Allow more time',revise=True,budget=72)
        self.assertEqual(changed['staffing']['cap'],1)
        self.assertFalse(self.db.exists())
        dialogue.respond(self.folder,'yes',fixture=True)
        self.assertEqual(Queue(self.db).snapshot()['cap'],1)

    def test_token_shortfall_no_override(self):
        self.spec['limits']['total_output_tokens']=3071
        self.file.write_text(json.dumps(self.spec))
        shown=dialogue.begin(self.folder,self.project)
        self.assertEqual(shown['status'],'NEEDS_REVISION')
        with self.assertRaises(ValueError):
            dialogue.respond(self.folder,'yes',fixture=True)
        self.assertFalse(self.db.exists())

    def test_invalid_correction_withdraws_previous_offer(self):
        dialogue.begin(self.folder,self.project)
        for args in (['--cap','0'],['--answer','bad'],['--answer','unknown=x']):
            with self.assertRaises(ValueError):
                main(['revise',str(self.folder),'Please change this',*args])
            self.assertEqual(dialogue.current(self.folder)['status'],'NEEDS_REVISION')
            with self.assertRaises(ValueError):
                dialogue.respond(self.folder,'yes',fixture=True)
            dialogue.respond(self.folder,'Return to the defaults',revise=True)
            self.assertFalse(self.db.exists())

    def test_changed_inputs_require_new_confirmation(self):
        initial=dialogue.begin(self.folder,self.project)
        self.spec['contracts'][1]['reads']=['text']
        self.file.write_text(json.dumps(self.spec))
        new=dialogue.respond(self.folder,'yes',fixture=True)
        self.assertIn('notice',new)
        self.assertNotEqual(initial['recommendation']['basis'],new['recommendation']['basis'])
        self.assertFalse(self.db.exists())

    def test_queue_matches_optimised_plan_and_rebuild(self):
        dialogue.begin(self.folder,self.project,cap=4)
        with self.assertRaisesRegex(ValueError,'single attempt'):
            dialogue.respond(self.folder,'yes',fixture=True,attempt_limit=2)
        dialogue.respond(self.folder,'yes',fixture=True)
        s=Queue(self.db).snapshot()
        self.assertEqual(s['plan'],rebuild(self.project,s))
        self.assertEqual(s['cap'],2)
        self.assertEqual(s['attempt_limit'],1)
        self.assertEqual(s['tasks']['c']['state'],'QUEUED')
        with self.assertRaisesRegex(ValueError,'selected staffing'):
            rebuild(self.project,dict(s,cap=4))

    def test_reject_mix_of_fixed_and_derived_jobs(self):
        for name in ('mission.json','scope.json'):
            path=self.project/name
            path.write_text('{}')
            with self.assertRaisesRegex(ValueError,'never both'):
                dialogue.begin(self.folder,self.project)
            path.unlink()
