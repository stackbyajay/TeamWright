"""Public planning does not grant authority over an engineering assignment."""
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from aura.__main__ import main

SPEC = Path(__file__).parent / 'fixtures/delegation/design.json'


class Plan(unittest.TestCase):
    def call(self, who):
        with redirect_stdout(io.StringIO()) as out:
            main(['coach-plan',str(SPEC),who,'d','--profile','offline'])
        return json.loads(out.getvalue())

    def test_only_direct_lead_may_request_the_module(self):
        with patch('aura.profiles.selected',return_value=('offline',{})), \
                patch('aura.coaching_model.advise') as model:
            for who in ('chief','quality','programme','engineering-1','engineer-d'):
                with self.assertRaises(ValueError):
                    self.call(who)
            model.assert_not_called()
            model.return_value=({'action':'ask','message':'What wrap rule applies?','steps':[]},{})
            result=self.call('engineering-2')
            self.assertFalse(result['dispatched'])
            self.assertEqual(result['mode'],'PREVIEW')
            context=model.call_args.args[0]
            self.assertEqual(context['module'],'sequence_gaps')
            self.assertEqual(context['allowed_actions'],['guide','ask'])
            self.assertNotIn('private',json.dumps(context))
            self.assertNotIn('capture_report',json.dumps(context))
