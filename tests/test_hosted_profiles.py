"""The optional profiles are validated completely offline, using artificial data."""
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from aura import profiles, providers


CONFIG = Path(__file__).resolve().parents[1]/'docs/hosted-profiles.toml'
PROFILES = {
    'openai': ('api.openai.com', 'OPENAI_API_KEY', 'max_completion_tokens'),
    'gemini': ('generativelanguage.googleapis.com', 'GEMINI_API_KEY', 'max_tokens'),
    'glm': ('api.z.ai', 'ZAI_API_KEY', 'max_tokens'),
}
PACKET = dict(ticket='ticket', brief='return one', instructions='act as engineer',
              files={'solve.py': 'return_value = 0'}, public_tests={'check.py': 'public test'},
              private_tests={'private.py': 'hidden assessment'})


class OfflineHostedProfiles(unittest.TestCase):
    def test_no_fallback_and_no_implicit_model_or_connection(self):
        with patch.dict(os.environ,{},clear=True), patch.object(providers,'_request') as network:
            with self.assertRaises(ValueError):
                profiles.selected(CONFIG)
            for name in PROFILES:
                with self.assertRaises(ValueError):
                    profiles.selected(CONFIG,name)
                result=profiles.doctor(CONFIG,name,'chosen')
                self.assertFalse(result['key_configured'])
                self.assertEqual(result['model_execution'],'NOT_TESTED')
                self.assertEqual(result['provider_connection'],'NOT_TESTED')
                with self.assertRaises(ValueError):
                    providers.propose(PACKET,profiles.selected(CONFIG,name,'chosen')[1])
            network.assert_not_called()

    def test_explicit_mock_payloads_preserve_output_limit_and_omit_private_data(self):
        for name,(host,variable,field) in PROFILES.items():
            with self.subTest(name=name), patch.dict(os.environ,{variable:'mock-private'},clear=True):
                _, profile=profiles.selected(CONFIG,name,'chosen')
                payload=json.dumps(dict(model='chosen',choices=[dict(finish_reason='stop',
                    message=dict(role='assistant',content=json.dumps({'solve.py':'return_value = 1'})))]))
                with patch.object(providers,'_request',return_value=payload.encode()) as transport:
                    receipt={}
                    providers.propose(PACKET,profile,receipt=receipt)
                    transport.assert_called_once()
                    url, _, key, raw = transport.call_args.args
                    self.assertEqual((url.scheme,url.hostname,key),('https',host,'mock-private'))
                    self.assertTrue(url.path.endswith('/chat/completions'))
                    request=json.loads(raw)
                    self.assertEqual(request[field],1024)
                    self.assertEqual(set(request) & {'max_tokens','max_completion_tokens'},{field})
                    self.assertNotIn(b'hidden assessment',raw)
                    self.assertNotIn(b'mock-private',raw)
                    self.assertNotIn('mock-private',json.dumps(receipt))
                    self.assertIn(b'public test',raw)

    def test_unknown_option_cannot_replace_payload_fields(self):
        _,ok=profiles.selected(CONFIG,'glm','chosen')
        for bad in (dict(ok,token_field='model'),dict(ok,kind='ollama'),dict(ok,token_field=None),
                    {k:v for k,v in ok.items() if k!='max_tokens'}):
            with self.assertRaises(ValueError):
                providers.validate(bad)
