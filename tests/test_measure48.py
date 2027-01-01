"""Synthetic instrument traces only. These tests never read the private trial."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aura.engineering import digest
from tools import measure_capacity48 as parser


class Measurement(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        index = self.root/'index.json'
        self.enterContext(patch.object(parser, 'INDEX', index))
        self.config = dict(kind='ollama', model='test:1', timeout=12, max_tokens=44)
        self.route = dict(profile='local', fingerprint=digest(self.config), kind='ollama', model='test:1')
        self.sample = (
            'llama-server started in 1.0011 seconds\n'
            'new prompt, n_ctx_slot = 4096, task.n_tokens = 30\n'
            'prompt processing, progress = 0.5, t = 3.0 s / 5.0019 tokens per second\n'
            'n_gen = 10, tg = 2.0091 t/s, tg_3s = 0.01 t/s\n'
            'n_gen = 11, tg = 2.0099 t/s, tg_3s = 5.22 t/s\n')
        self.row = dict(service='Ollama', loopback=True, requests=1, recorded_seconds=12.01,
                        status='TIMEOUT', runner_start_seconds=1.0011, prompt_tokens=30,
                        progress_last_tokens=11, progress_last_tps=2.0099, progress_observations=2,
                        reported_output_tokens=None, observed_output_lower_bound=11)
        self.receipt = dict(status='TIMEOUT', elapsed_seconds=12.01, task='a', ticket='t',
                            worker='provider-a', provider='ollama', requested_model='test:1',
                            packet=digest({'ticket':'t'}), route=self.route, timeout_seconds=12, max_output=44)
        self.event = dict(action='PICKUP', worker='provider-a', task='a', ticket='t', route_id=digest(self.route))
        self.save()

    def save(self):
        # Recompute surrounding hashes to exercise relational checks independently.
        local = '[profiles.local]\n'+''.join(f'{k}={json.dumps(v)}\n' for k,v in self.config.items())
        model = dict(model='test:1', name='test:1', digest='0'*64)
        scope = dict(scope_id='scope', agreement=dict(source='operator', reply='yes'),
                     recommendation=dict(routing=dict(assignments={'a':self.route})))
        self.row['excerpt_sha256'] = hashlib.sha256(self.sample.encode()).hexdigest()
        telemetry = {'a':self.row}
        index = dict(mission='study', model='test:1', model_sha256=model['digest'], scope_id='scope',
                     seconds_per_call=12, max_output_per_call=44, attempts={'a':1,'b':0}, telemetry=telemetry)
        plan = dict(scope=scope)
        state = dict(id='study', plan=plan, plan_id=digest(plan), events=[self.event],
                     tasks={'a':dict(receipt_id=digest(self.receipt))})
        files = {'live47/local.toml':local, 'live47/model.json':model, 'live/requirements.json':scope,
                 'live47/telemetry.json':telemetry, 'live47/service-a.txt':self.sample,
                 'live47/final-state.json':state, 'live/receipts/a-1.json':self.receipt,
                 'live/outbox/a-1.json':{'ticket':'t'}, 'index.json':index}
        for name, data in files.items():
            path = self.root/name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text(data if isinstance(data,str) else json.dumps(data))
        (self.root/'live47/frozen.sha256').write_text(''.join(
            hashlib.sha256((self.root/name).read_bytes()).hexdigest()+'  '+name+'\n'
            for name in ('live47/local.toml','live47/model.json','live/requirements.json')))

    def test_conservative_rounding_without_treating_progress_as_a_meter(self):
        result = parser.measure(self.root, 'local')
        self.assertEqual(result, parser.measure(self.root, 'local'))
        self.assertRegex(result['evidence'], '^[0-9a-f]{64}$')
        self.assertEqual(result.pop('observation_id'), digest(result))
        self.assertEqual({k:v for k,v in result.items() if k!='evidence'}, dict(
            fingerprint=digest(self.config), source='observed', startup_ms=1002, prompt_milli_tps=5001,
            output_milli_tps=2009, timeout_seconds=12, max_output_tokens=44))

    def test_final_rates_and_counts(self):
        self.sample += ('| prompt eval time = 5000 ms / 30 tokens (166 ms per token, 6.00 tokens per second)\n'
                        '| eval time = 6500 ms / 12 tokens (541 ms per token, 1.84 tokens per second)\n')
        self.receipt.update(input_tokens=30, output_tokens=12, reported_model='test:1',
                            status='AWAITING_INSPECTION', elapsed_seconds=11.9)
        self.row.update(reported_output_tokens=12, observed_output_lower_bound=12,
                        status='AWAITING_INSPECTION', recorded_seconds=11.9)
        self.save()
        self.assertEqual(parser.measure(self.root,'local')['output_milli_tps'],1840)
        self.receipt['output_tokens'] = 13
        self.save()
        self.assertRaises(ValueError, parser.measure, self.root, 'local')

    def test_reject_changed_or_missing_files(self):
        for f in self.root.rglob('*'):
            if f.is_file():
                with self.subTest(name=f.name):
                    data=f.read_bytes()
                    f.unlink()
                    self.assertRaises(ValueError, parser.measure, self.root, 'local')
                    f.write_bytes(data)
        for name in ['live47/model.json','live47/local.toml','live/requirements.json','live47/service-a.txt']:
            with self.subTest(name=name):
                f=self.root/name
                f.write_text(f.read_text()+' ')
                self.assertRaises(ValueError, parser.measure, self.root, 'local')
                self.save()

    def test_cross_checks_survive_rebuilt_manifests(self):
        for obj, key, val in [(self.event, 'ticket','changed'), (self.event, 'action','CHECK'),
                               (self.config,'model','example'), (self.receipt,'provider','custom'),
                               (self.row,'loopback',False), (self.row,'progress_last_tokens',12),
                               (self.row,'recorded_seconds',9), (self.row,'reported_output_tokens',11),
                               (self.receipt,'max_output',21), (self.receipt,'packet','changed')]:
            with self.subTest(key=key):
                with patch.dict(obj,{key:val}):
                    self.save()
                    self.assertRaises(ValueError, parser.measure, self.root,'local')

    def test_timeout_cannot_be_given_exact_output(self):
        self.receipt['output_tokens']=11
        self.save()
        self.assertRaises(ValueError, parser.measure, self.root,'local')

    def test_zero_or_unmeasurable_rate(self):
        self.sample=self.sample.replace('2.0091','0.0009')
        self.save()
        self.assertRaises(ValueError, parser.measure, self.root,'local')

    def test_explicit_profile_required(self):
        for name in ('other',None,''):
            self.assertRaises(ValueError, parser.measure, self.root,name)
