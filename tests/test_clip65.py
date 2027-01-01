"""Offline regression checks for the clipped period assignment."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import clip_usage65, diagnosis65, mission57, providers
from aura.engineering import digest
from tools import clip65 as clip


class Assignment(unittest.TestCase):
    def setUp(self):
        self.final = {'test_integrated.py':clip.suite('clip_positions','integrated')}
        self.files = {k+'.py':v for k,v in clip.REFERENCE.items()}
        self.files['diagnosis.py'] = diagnosis65.PREFIX+json.dumps(clip.GOLD)

    def test_starting_failure(self):
        original = dict(clip.REFERENCE,clip_positions=clip.BROKEN)
        result = clip.evaluation57.grade(clip.CASE,original)
        self.assertEqual((result['passed'],result['total']),(13,15))
        self.assertEqual(result['parts']['clip_positions']['passed'],3)
        self.assertEqual(clip_usage65.check(original)['status'],'FAIL')

    def test_saved_join_requires_both_helper_checks(self):
        result = mission57.evaluate(self.final,{'all':self.files})
        self.assertEqual(result['passed'],15)
        join = dict(evaluation57=result)
        mission57.check_saved(join,self.final,self.files)
        del result['period_usage']
        with self.assertRaises(ValueError):
            mission57.check_saved(join,self.final,self.files)

    def test_correct_answers_with_discarded_helpers_are_blocked(self):
        self.files['clip_positions.py'] = clip.REFERENCE['clip_positions'].replace(
            'local = first_clip(block, limit)',
            'local = first_clip(block, limit)\n'
            '        if i > 0: local = next((k for k, v in enumerate(block) if abs(v)>=limit), -1)')
        verdict = mission57.evaluate(self.final,{'all':self.files})
        self.assertEqual(verdict['passed'],15)
        self.assertEqual(verdict['status'],'BLOCKED')
        self.assertEqual(verdict['period_usage']['reason'],'CLIP_NOT_USED')

    def test_helper_omits_tail(self):
        periods = clip.REFERENCE['periods'].replace('len(samples)', 'len(samples) - width + 1')
        self.assertEqual(clip_usage65.check(dict(clip.REFERENCE,periods=periods))['status'],'FAIL')

    def test_wrong_probe_fails_before_evaluation(self):
        self.files['diagnosis.py'] = diagnosis65.PREFIX+json.dumps(dict(clip.GOLD,probe=5))
        with self.assertRaises(ValueError):
            mission57.evaluate(self.final,{'all':self.files})

    def test_offline_end_to_end(self):
        with TemporaryDirectory() as tmp, patch.object(providers,'_request') as transport:
            home = Path(tmp)/'pilot'
            verdict = clip.rehearse(home)
            self.assertEqual(verdict['methods'],25)
            self.assertTrue(verdict['integrated'])
            self.assertEqual(verdict['requests'],0)
            self.assertEqual(verdict['mode'],'OFFLINE')
            with self.assertRaises(FileExistsError):
                clip.begin(home)
            transport.assert_not_called()


class Budget(unittest.TestCase):
    def setUp(self):
        base = TemporaryDirectory()
        self.addCleanup(base.cleanup)
        self.home = Path(base.name)
        (self.home/'calls').mkdir()
        clip.local._save(self.home/'lock.json',dict(live=True,permit=clip.permit(self.home),
                                                    profile=digest(clip.CONFIG)))

    def test_explicit_scope(self):
        target = self.home/'fresh'
        with patch.object(providers,'_request') as network:
            for value in (None, True, 'yes',clip.permit(self.home)):
                with self.assertRaises(ValueError):
                    clip.begin(target,live=True,approval=value)
            self.assertFalse(target.exists())
            network.assert_not_called()

    def test_changed_limits(self):
        with patch.dict(clip.CONFIG,timeout=301), self.assertRaises(ValueError):
            clip._route(self.home)

    def simulate(self,**changes):
        p = clip.CONFIG
        args = (providers._settings(p),p,None,providers._chat_payload(p,'spec','task','json'))
        reply = dict(model=p['model'],done=True,done_reason='stop',eval_count=512,prompt_eval_count=300)
        reply.update(changes)
        with patch.object(providers,'_request',return_value=json.dumps(reply).encode()) as fake:
            with clip._capture(self.home,'a'):
                providers._request(*args)
                with self.assertRaises(FileExistsError):
                    providers._request(*args)
            fake.assert_called_once()

    def meter(self):
        return json.loads((self.home/'calls/a.meter').read_bytes())

    def test_exact_ceiling_logged_no_second_request(self):
        self.simulate()
        self.assertTrue(self.meter()['at_token_ceiling'])
        self.assertEqual(self.meter()['status'],'OK')

    def test_overshoot_preserves_accounting(self):
        with self.assertRaises(ValueError):
            self.simulate(eval_count=514)
        self.assertEqual(self.meter()['output_tokens'],514)
        self.assertEqual(self.meter()['status'],'OVER_LIMIT')

    def test_truncated_response_spends_slot(self):
        with self.assertRaises(ValueError):
            self.simulate(done_reason='length')
        self.assertEqual(self.meter()['status'],'LIMIT_REACHED')
        with self.assertRaises(FileExistsError):
            self.simulate(eval_count=100)

    def test_unmetered_response(self):
        with self.assertRaises(ValueError):
            self.simulate(eval_count=True)
        self.assertEqual(self.meter()['status'],'UNMETERED')
