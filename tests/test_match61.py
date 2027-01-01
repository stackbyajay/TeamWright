"""Offline regression tests for the portable TeamWright 0.6.1 collector."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools import match61 as match


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Clock:
    ns = 0

    def monotonic_ns(self):
        self.ns += 10_000
        return self.ns

    def sleep(self, seconds):
        self.ns += round(seconds * 1e9)


class MatchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.pack = self.base / 'public.json'
        self.answers = {}
        tasks = {}
        for n, name in enumerate(('fifo', 'relay', 'meter')):
            cert = dict(line=2, tick=0, expected=n, observed=n + 1, cause='A')
            self.answers[name] = encode(cert).decode()
            tasks[name] = dict(
                spec='Return the input unchanged for ' + name,
                source='def f(x):\n    return [v+1 for v in x]',
                probe=[[n]], causes=dict(A='offset', B='sign', C='size', D='order'),
                accepted=[sha(encode(cert))])
        packet = dict(job="tw-test-limits", version='0.6.1', limits=match.LIMITS,
                      collector=sha(Path(match.__file__).read_bytes()),
                      order=list(tasks), tasks=tasks)
        self.pack.write_bytes(encode(packet))
        self.prompts = []
        self.cut = set()
        self.start_patch(patch.dict(os.environ, {}, clear=True))
        self.start_patch(patch.object(match, 'time', Clock()))
        self.local = self.start_patch(patch.object(match, 'check_local'))
        self.request = self.start_patch(patch.object(match, 'request', side_effect=self.respond))

    def start_patch(self, control):
        value = control.start()
        self.addCleanup(control.stop)
        return value

    def respond(self, mode, body, seconds):
        if mode == 'gemini':
            prompt = body['contents'][0]['parts'][0]['text']
            limit = body['generationConfig']['maxOutputTokens']
        else:
            prompt = body['messages'][0]['content']
            limit = body['options']['num_predict']
        name, = [k for k in self.answers if 'unchanged for ' + k in prompt]
        self.prompts.append((prompt, limit, seconds))
        if limit == 256:
            self.assertEqual(seconds, 300)
            answer = self.answers[name]
        else:
            self.assertEqual((limit, seconds), (512, 600))
            self.assertIn(self.answers[name], prompt)
            answer = json.dumps({'source': 'def f(x):\n    return x'})
        if mode == 'gemini':
            return dict(
                modelVersion=match.MODELS[mode],
                candidates=[dict(finishReason='MAX_TOKENS' if name in self.cut else 'STOP',
                                 content=dict(role='model', parts=[dict(text=answer)]))],
                usageMetadata=dict(promptTokenCount=77, cachedContentTokenCount=9,
                                   candidatesTokenCount=40, thoughtsTokenCount=1,
                                   totalTokenCount=118))
        return dict(model=match.MODELS[mode], done=True,
                    done_reason='length' if name in self.cut else 'stop',
                    message=dict(role='assistant', content=answer),
                    prompt_eval_count=77, prompt_eval_cached_count=9, eval_count=41)

    def collect(self, mode):
        args = self.pack, mode, self.base / mode
        permit = match.permit(*args)
        if mode == 'gemini' and os.environ.get('TEAMWRIGHT_061') == match.ACK:
            os.environ['TEAMWRIGHT_LIMIT_RELEASE'] = permit
        return match.collect(*args, permit)

    def confirm_mock(self):
        os.environ.update(TEAMWRIGHT_061=match.ACK, GEMINI_API_KEY='offline-placeholder')

    def test_parse_and_approval_use_same_bytes(self):
        root = self.base / '3b'
        token = match.permit(self.pack, '3b', root)
        approved = self.pack.read_bytes()
        self.pack.write_bytes(approved.replace(b'unchanged', b'reversed'))
        decode = match.decode

        def restore_during_parse(data):
            self.pack.write_bytes(approved)
            return decode(data)

        with patch.object(match, 'decode', side_effect=restore_during_parse):
            with self.assertRaisesRegex(ValueError, 'wrong approval'):
                match.collect(self.pack, '3b', root, token)
        self.request.assert_not_called()
        self.assertFalse(root.exists())

    def test_only_exact_complete_diagnosis_opens_repair(self):
        self.answers['relay'] = self.answers['relay'].replace('"tick":0', '"tick":false')
        self.cut.add('meter')
        receipt = self.collect('3b')
        _, rows = match.verify(self.pack, '3b', self.base / '3b', receipt['closure'])
        self.assertEqual(self.request.call_count, 4)
        self.assertIn('repair', rows['fifo'])
        self.assertTrue(rows['meter']['diagnosis_meter']['truncated'])
        for key in ('relay', 'meter'):
            self.assertFalse(rows[key]['passed'])
            self.assertNotIn('repair', rows[key])
            self.assertFalse((self.base / '3b' / (key + '.repair.start')).exists())

    def test_same_prompts_and_limits_and_offline_replay(self):
        baseline = None
        for mode in ('3b', '7b', 'gemini'):
            with self.subTest(mode=mode):
                self.prompts.clear()
                self.request.reset_mock()
                self.local.reset_mock()
                paid = mode == 'gemini'
                if paid:
                    self.confirm_mock()
                receipt = self.collect(mode)
                os.environ.clear()
                replay, _ = match.verify(self.pack, mode, self.base / mode, receipt['closure'])
                self.assertEqual(receipt, replay)
                self.assertEqual(self.request.call_count, 6)
                self.assertEqual(self.local.call_count, 0 if paid else 6)
                self.assertEqual(receipt['totals'], dict(
                    calls=6, unmetered=0, input=6*77, output=6*41, thoughts=6 if paid else 0,
                    nusd=6*(77*300 + 41*2500) if paid else 0))
                if baseline is None:
                    baseline = self.prompts.copy()
                self.assertEqual(self.prompts, baseline)

    def test_muse_confirmation_before_collection(self):
        with self.assertRaisesRegex(ValueError, 'Muse'):
            self.collect('gemini')
        self.assertFalse((self.base / 'gemini').exists())
        self.request.assert_not_called()

    def test_reserve_full_repair_before_request(self):
        self.confirm_mock()
        cost = 77*300 + 41*2500
        repair = 3072*300 + 512*2500
        with patch.object(match, 'USD_NANO_LIMIT', cost + repair - 1):
            receipt = self.collect('gemini')
            with self.assertRaises(FileExistsError):
                self.collect('gemini')
            root = self.base / 'gemini'
            replay, _ = match.verify(self.pack, 'gemini', root, receipt['closure'])
            self.assertEqual(receipt, replay)
        # The three smaller, independent diagnoses all fit, but no repair does.
        self.assertEqual(self.request.call_count, 3)
        self.assertEqual(receipt['totals']['nusd'], 3 * cost)
        self.assertEqual([r['action'] for r in receipt['events']], ['SKIP_STAGE'] * 3)
        self.assertEqual(receipt['events'][0]['reasons'][0]['excess'], 1)
        self.assertFalse(list(root.glob('*.repair.start')))
        self.assertFalse((root / 'STOP.json').exists())
        self.assertTrue((root / 'closed.json').exists())

    def test_replay_recomputes_gate_even_with_updated_inventory(self):
        self.collect('7b')
        root = self.base / '7b'
        gate = root / 'fifo.gate'
        record = json.loads(gate.read_bytes())
        record['passed'] = False
        gate.write_bytes(encode(record))
        closed = root / 'closed.json'
        summary = json.loads(closed.read_bytes())
        summary['entries'][gate.name] = sha(gate.read_bytes())
        closed.write_bytes(encode(summary))
        with self.assertRaisesRegex(ValueError, 'mismatched record fifo.gate'):
            match.verify(self.pack, '7b', root, sha(closed.read_bytes()))
        self.assertEqual(self.request.call_count, 6)
