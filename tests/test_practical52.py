"""Exercise the replacement gate offline, including the historical LARK error."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import knowledge, onboarding, providers, resource, routing, workforce

RECALL = dict(question='What offsets apply, left then right?', answer='13,27')
WORKED = dict(kind='application', question='Correct the left and right values, as x,y.',
              input='left 5, right 2', answer='18,29')


class Practical(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(resource,'_directory',return_value=root))
        self.store = root/'team.sqlite'
        self.enterContext(patch.dict(os.environ,AURA_WORKFORCE=str(self.store)))
        self.lead = self.enterContext(patch.object(providers,'lead'))
        self.config = dict(kind='ollama',model='new')
        self.first = dict(self.config,model='old')
        workforce.create(self.store)
        with workforce.connection(self.store,write=True) as db:
            self.old = workforce.enrol(db,'audio','eva',routing.describe(self.first,['pcm']))
            handoff = knowledge.propose(db,'audio','calibration','handoff',
                                        'Add 13 to left, add 27 to right.',author='eva',
                                        employee_id='eva',epoch=1,source='private source')
            self.note = knowledge.review(db,handoff['id'],'verifier')['id']
        self.exam([RECALL])

    def exam(self, items):
        with workforce.connection(self.store,write=True) as db:
            return onboarding.exam(db,'audio',items,author='coach',reviewer='qa')

    def change(self, *, enrol=False):
        with workforce.connection(self.store,write=True) as db:
            if enrol:
                return workforce.enrol(db,'audio','eva',routing.describe(self.config,['pcm']),
                                       previous=self.old['id'])
            return workforce.switch(db,'audio','eva',self.config,previous=self.old['id'],
                                    handoff_id=self.note,trial_skills=['pcm'])

    def attempt(self, *answers, first=False):
        config = self.first if first else self.config
        self.lead.return_value = (dict(answers=list(answers)),config['model'])
        return onboarding.check(self.store,'audio','eva',config,approved=True)

    def status(self):
        root = ArgumentParser()
        onboarding.add_cli(root.add_subparsers())
        cli = root.parse_args(['onboard','status',str(self.store),'audio','eva'])
        return cli.handler(cli)

    def prepare(self):
        with workforce.connection(self.store) as db:
            return workforce.prepare(db,'audio',dict(routing=dict(needs={'measure':['pcm']})))

    def test_replacement_requires_both_checks_in_one_approved_request(self):
        initial = self.attempt('13,27',first=True)
        self.assertEqual(self.status()['proof'],initial['id'])
        self.change()
        self.assertEqual(self.status()['status'],'REQUIRED')
        self.assertTrue(self.status()['application_required'])
        self.assertFalse(self.status()['application_in_current_exam'])
        self.lead.reset_mock()
        with self.assertRaisesRegex(ValueError,'application'):
            self.attempt('13,27')
        self.lead.assert_not_called()
        self.assertEqual(self.prepare()['management']['roster']['eva'],'unavailable')
        self.exam([RECALL,WORKED])
        self.assertTrue(self.status()['application_in_current_exam'])
        good = self.attempt('13,27','18,29')
        self.assertEqual(self.status()['proof'],good['id'])
        self.assertNotEqual(initial['id'],good['id'])
        self.lead.assert_called_once()
        request = json.loads(self.lead.call_args.args[0])
        self.assertEqual(request['questions'],[RECALL['question'],WORKED['question']+' Input: '+WORKED['input']])
        plan = self.prepare()
        self.assertEqual(plan['management']['roster']['eva'],'core')
        self.assertEqual(plan['routing']['records'],[])
        for secret in ('private source','18,29','13,27'):
            self.assertNotIn(secret,json.dumps([request,good,self.status(),plan]))

    def test_correct_recall_cannot_cover_lark_arithmetic_failure(self):
        self.change()
        self.exam([RECALL,WORKED])
        self.assertEqual(self.attempt('13,27','18,54')['reason'],'INCORRECT_APPLICATION')
        self.assertIsNone(self.status()['proof'])
        self.assertEqual(self.prepare()['management']['roster']['eva'],'unavailable')
        self.assertEqual(self.attempt('13,26','18,29')['reason'],'INCORRECT')
        self.assertIsNone(self.status()['proof'])

    def test_recall_measurement_never_confers_dispatch_even_after_backup(self):
        self.change()
        self.lead.return_value = (dict(answers=['13,27']),'new')
        receipt = onboarding._attempt(self.store,'audio','eva',self.config,
                                      approved=True,measure_recall=True)
        self.assertEqual(receipt['status'],'PASS')
        backup = self.store.with_suffix('.copy')
        workforce.backup(self.store,backup)
        with workforce.connection(backup) as db:
            self.assertEqual(onboarding._events(db)[-1]['id'],receipt['id'])
            self.assertIsNone(onboarding.ready(db,'audio','eva'))
        self.assertIsNone(self.status()['proof'])
        self.exam([RECALL,WORKED])
        with self.assertRaises(ValueError):
            onboarding._attempt(self.store,'audio','eva',self.config,approved=True,measure_recall=True)
        self.lead.assert_called_once()

    def test_enrol_and_multiple_examples_have_no_shortcut(self):
        self.change(enrol=True)
        with self.assertRaisesRegex(ValueError,'application'):
            self.attempt('13,27')
        self.exam([WORKED,dict(RECALL,kind='recall'),dict(WORKED,input='left 0, right 1',answer='13,28')])
        self.assertEqual(self.attempt('18,29','13,27','13,28')['status'],'PASS')
        self.assertEqual(self.status()['status'],'READY')
        self.assertEqual(self.attempt('18,29','13,27','13,27')['status'],'FAIL')
        self.assertIsNone(self.status()['proof'])

    def test_stale_proof_stops_dispatch_and_cannot_be_combined_with_new_exam(self):
        self.change()
        self.exam([RECALL,WORKED])
        self.attempt('13,27','18,29')
        plan = self.prepare()['management']
        plan['assigned'] = {'example':'eva'}
        scope = dict(recommendation=dict(management=plan,routing=dict(
            assignments=dict(example=dict(evidence=[])))))
        with workforce.gate(scope,'example'):
            self.assertEqual(self.status()['status'],'READY')
        self.attempt('13,27','18,54')
        with self.assertRaisesRegex(ValueError,'workforce'):
            with workforce.gate(scope,'example'):
                self.fail('entered after a later application failure')
        self.exam([RECALL])
        self.assertFalse(self.status()['application_in_current_exam'])
        self.assertIsNone(self.status()['proof'])

    def test_malformed_or_incomplete_practical_exams_fail_before_a_call(self):
        for items in ([WORKED], [RECALL,dict(WORKED,kind='applied')], [RECALL,dict(RECALL,kind='application')],
                      [RECALL,dict(WORKED,input=' ')], [RECALL,dict(WORKED,input=True)],
                      [RECALL,dict(WORKED,input='x'*512)], [RECALL,dict(WORKED,input=WORKED['answer'])],
                      [RECALL,WORKED,WORKED], [RECALL,dict(WORKED,hint='private')]):
            with self.subTest(items=items), self.assertRaises(ValueError):
                self.exam(items)
        self.lead.assert_not_called()
