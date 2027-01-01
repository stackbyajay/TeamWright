import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from aura.__main__ import main
from aura.dialogue import read
from aura.engineering import ROOT

GOAL='Measure payload sizes and report elapsed periods.'


class DesignGoal(unittest.TestCase):
    def setUp(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path=root/'draft/design.json'
        self.provider=self.enterContext(patch('aura.providers.lead'))
        self.profile=['--profile','local','--config',str(ROOT/'aura/profiles.toml')]
        self.draft=dict(outcome='Compute size of PCM transfers and elapsed periods.',
                        constraints=['Use Python.'],questions={},inputs=['frames','period_size'],
                        contracts=[dict(module='pcm_size',reads=['frames'],produces='payload',
                                        risk='standard',check='Return expected byte count.'),
                                   dict(module='periods',reads=['frames','period_size'],produces='count',
                                        risk='standard',check='Count completed periods.')])

    def call(self,*args):
        output=io.StringIO()
        with redirect_stdout(output):
            main(['design','--goal',GOAL,*args])
        return json.loads(output.getvalue())

    def test_offline_interview_cannot_call_model(self):
        self.assertEqual(self.call()['status'],'NEEDS_INPUT')
        for args in (['--model','abc'],['--cap','0'],['--budget','0']):
            with self.assertRaises(ValueError):
                self.call(*args)
        self.provider.assert_not_called()

    def test_questions_do_not_write_contracts(self):
        self.provider.return_value=({'outcome':'Size the PCM transfer','questions':{
            'layout':{'ask':'What is the PCM packing?'}}},'model')
        plan=self.call(*self.profile,'--write',str(self.path))
        self.assertEqual(plan['status'],'NEEDS_INPUT')
        self.assertFalse(self.path.exists())
        self.assertFalse(plan['dispatched'])

    def test_profile_can_supply_interfaces_but_no_approval(self):
        self.provider.return_value=self.draft,'model'
        result=self.call(*self.profile,'--cap','1','--budget','90','--write',str(self.path))
        self.assertEqual(result['status'],'DRAFT')
        self.assertEqual(result['source']['reported_model'],'model')
        self.assertFalse(result['dispatched'])
        self.assertEqual(result['recommendation']['engineering_seats'],1)
        self.assertEqual(result['scope']['approval'],'confirm')
        self.assertEqual(read(self.path)['goal'],GOAL)
        self.assertEqual(read(self.path)['deadline_minutes'],90)
        self.assertEqual([f.name for f in self.path.parent.iterdir()],['design.json'])
        with self.assertRaises(ValueError):
            self.call(*self.profile,'--write',str(self.path))
        self.provider.assert_called_once()
        self.assertEqual(self.provider.call_args.args[0],GOAL)

    def test_model_does_not_select_approval_compute_or_deadline(self):
        for key,value in [('goal','Another goal'),('limits',{}),('approval','automatic'),('deadline_minutes',600)]:
            self.provider.return_value=dict(self.draft,**{key:value}),'model'
            with self.assertRaises(ValueError):
                self.call(*self.profile,'--write',str(self.path))
        self.assertFalse(self.path.exists())
