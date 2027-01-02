"""An independent test request is inert, separate and single use."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from aura import conversation, engineering_trial, local_intake, local_tester, review_store
from aura.engineering import digest
from aura.manager import dump
from tests.test_local_correction import GOAL, SPEC, IDENTITY, MODEL, CODE, receipt


class TestWriter(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        view = conversation.begin(self.root, GOAL)
        conversation.reply(self.root, 'yes', turn=view['turn'])
        brief = conversation.confirmed(self.root)
        plan = dict(plan='secret plan', verification='hidden checks')
        record = dict(
            binding=dict(identity=IDENTITY, brief=digest(brief), contract=digest(SPEC)),
            stages=dict(plan=receipt(engineering_trial.request(brief, SPEC, model=MODEL), plan),
                        implementation=receipt(engineering_trial.request(brief, SPEC, plan, model=MODEL), CODE)))
        dump(self.root/'proposal'/'record.json', record)
        self.args = (self.root, SPEC, 'Public function notify().', 'No warning at 10%.')
        self.binding, self.body = local_tester.prepare(*self.args)
        self.pin = digest(self.binding)
        self.generate = self.enterContext(patch.object(engineering_trial, '_generate'))
        self.generate.return_value = receipt(self.body, dict(source='raise RuntimeError()'))
        self.lookup = self.enterContext(patch.object(local_intake, 'discover', return_value=IDENTITY))

    def test_only_public_terms(self):
        request = json.loads(self.body)
        self.assertEqual([m['role'] for m in request['messages']], ['system','user'])
        for private in ['secret plan','hidden checks',*CODE.values()]:
            self.assertNotIn(private.encode(), self.body)
        for text in self.args[1:]:
            self.assertIn(text.encode(), self.body)
        self.generate.assert_not_called()
        self.lookup.assert_not_called()

    def test_changed_input_and_concurrent_operator(self):
        for i in range(1,4):
            args = list(self.args)
            args[i] += ' changed'
            with self.assertRaises(ValueError):
                local_tester.collect(*args, self.pin)
        with review_store.lease(self.root/'proposal','proposal') as owner:
            self.assertTrue(owner)
            with self.assertRaises(ValueError):
                local_tester.collect(*self.args, self.pin)
        self.generate.assert_not_called()

    def test_separate_inert_result_and_original_preserved(self):
        path = self.root/'proposal'/'record.json'
        old = path.read_bytes()
        result = local_tester.collect(*self.args, self.pin)
        self.assertEqual(result['response']['answer']['source'], 'raise RuntimeError()')
        self.assertEqual(path.read_bytes(), old)
        self.generate.assert_called_once_with(path.parent, 'tester', self.body, IDENTITY)
        self.assertEqual(json.loads((path.parent/'tester.json').read_bytes()), result)

    def test_changed_provider_holds_result(self):
        self.lookup.return_value = dict(IDENTITY,digest='0'*64)
        with self.assertRaises(ValueError):
            local_tester.collect(*self.args,self.pin)
        self.assertFalse((self.root/'proposal'/'tester.json').exists())
