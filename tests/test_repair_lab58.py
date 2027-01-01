"""Historical exercise with offline transport controls, no provider traffic."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import comparison, diagnose58
from aura import remediation58 as fix, repair_lab58 as lab, study57, transport57 as wire
from tests.test_session57 import CASE, GOOD, OMIT, PUBLIC
from tests.test_transport57 import LOCAL

FAILURE = dict(GOOD, mix_audio=OMIT)


def reply(text):
    record = deepcopy(LOCAL)
    record['message']['content'] = text
    return wire.parse('ollama', record)


class Correction(unittest.TestCase):
    def test_checkout_keeps_previous_answer_and_prerequisites(self):
        calls = []
        def ask(msg, count):
            calls.append((msg,count))
            return json.dumps(dict(mix_audio=GOOD['mix_audio']))
        result = fix.correct(PUBLIC,FAILURE,ask)
        self.assertEqual(result['decision'],'INDEPENDENT_REVIEW')
        self.assertEqual(result['owner'],'summary')
        self.assertEqual(result['first'], FAILURE)
        self.assertEqual(result['final'], GOOD)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1],512)
        self.assertIn('MISSING_HELPER_CALL',calls[0][0])
        self.assertIn(GOOD['clip'],calls[0][0])
        self.assertNotIn(OMIT,calls[0][0])

    def test_no_paid_route_no_extra_keys_no_cosmetic_fix(self):
        for text,outcome in [(json.dumps(dict(mix_audio=OMIT+'  # same function')),'REPEATED_DRAFT'),
                             (json.dumps(GOOD),'INVALID_RESPONSE'),('bad','INVALID_RESPONSE'),
                             ('{"mix_audio": "x","mix_audio":"y"}','INVALID_RESPONSE')]:
            result = fix.correct(PUBLIC,FAILURE,lambda *_: text)
            self.assertEqual(result['decision'], outcome)
            self.assertEqual(result['final'], FAILURE)
        with self.assertRaises(ValueError):
            fix.correct(PUBLIC,FAILURE,self.fail,arm='gemini')

    def test_repeated_public_evidence_is_distinct_from_repeated_syntax(self):
        def ask(*_):
            return json.dumps(dict(mix_audio='def mix_audio(a,b,limit): return [clip(p+q,limit) for p,q in zip(a,b)]'))
        result = fix.correct(PUBLIC,FAILURE,ask)
        self.assertEqual(result['decision'],'UNRESOLVED')
        self.assertTrue(result['repeated_evidence'])
        self.assertEqual(result['final'],FAILURE)

    def test_clean_invalid_and_blocked_jobs_do_not_generate(self):
        self.assertEqual(fix.correct(PUBLIC,GOOD,self.fail)['decision'],'ALREADY_PASSES')
        empty = deepcopy(PUBLIC)
        empty['public_checks']['mix_audio'] = [[[[],[],4],[]]]
        self.assertEqual(fix.correct(empty,GOOD,self.fail)['decision'],'NEEDS_PUBLIC_REVIEW')
        with self.assertRaises(ValueError):
            fix.correct(CASE,GOOD,self.fail)
        spec = deepcopy(PUBLIC)
        spec['parts'][0]['hidden'] = 5
        with self.assertRaises(ValueError):
            fix.correct(spec,GOOD,self.fail)
        with patch.object(diagnose58,'inspect',return_value=dict(status='ERROR',reason='FAILURE')):
            with self.assertRaisesRegex(ValueError, 'unavailable'):
                fix.correct(PUBLIC,GOOD,self.fail)

    def test_single_owner_and_dependency_failure(self):
        broken = dict(FAILURE, clip='def clip(x,limit): return [x]')
        def ask(msg,_):
            self.assertNotIn(GOOD['pair_sums'],msg)
            self.assertNotIn(OMIT,msg)
            self.assertIn('WRONG_ANSWER',msg)
            return json.dumps(dict(clip=GOOD['clip']))
        row = fix.correct(PUBLIC,broken,ask)
        self.assertEqual(row['target'],'clip')
        self.assertEqual(row['decision'],'OTHER_FAILURE')
        self.assertEqual(row['final'],broken)

    def test_context_hold_no_partial_dispatch(self):
        long = deepcopy(PUBLIC)
        long['parts'][-1]['spec'] += 'x'*3600
        self.assertEqual(fix.correct(long,FAILURE,self.fail)['decision'],'BUDGET_HELD')


class Collector(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.home/'job'
        self.private = self.home/'verifier.json'
        study57._write(self.private,dict(mix=CASE['checks']))
        self.commitment = study57.checksum(self.private)
        self.enterContext(patch.object(comparison,'_identity'))
        self.enterContext(patch.object(wire,'_post',side_effect=AssertionError('offline only')))

    def prep(self, draft=FAILURE, paired=False):
        return lab.prepare(self.path,dict(mix=PUBLIC),dict(mix=draft),
                           self.commitment,paired=paired)['approval']

    def test_closed_replay_and_identical_ceilings(self):
        token = self.prep(paired=True)
        def local(mode,prompt,count,seconds):
            self.assertEqual(mode,'ollama')
            self.assertEqual(count,512)
            self.assertGreater(seconds,0)
            self.assertLessEqual(seconds,300)
            self.assertLessEqual(wire.reserve(prompt),3584)
            return reply(json.dumps(dict(mix_audio=GOOD['mix_audio'] if
                        'MISSING_HELPER_CALL' in prompt else OMIT)))
        with patch.object(wire,'request',side_effect=local) as sender:
            answer = lab.collect(self.path,token)
            self.assertEqual(sender.call_count,2)
            with self.assertRaises(ValueError):
                lab.collect(self.path,token)
        self.assertEqual(answer['calls'],2)
        results = lab.grade(self.path,answer['closure'],self.private)['results']
        self.assertEqual([g['repaired'] for g in results],[False,True])
        self.assertEqual([g['private_delta'] for g in results],[0,5])
        self.assertEqual(results[0]['status'],'REPEATED_DRAFT')
        with self.assertRaisesRegex(ValueError,'closure'):
            lab.grade(self.path,'wrong',self.home/'never-open')
        file = self.path/'collection/00.reply'
        changed = study57.read(file)
        changed['raw']['eval_count'] = 30
        file.write_text(json.dumps(changed))
        with self.assertRaisesRegex(ValueError,'receipt'):
            lab.grade(self.path,answer['closure'],self.home/'never-open')

    def test_public_only_fix_separate_from_hidden_gain(self):
        odd = dict(GOOD,clip='def clip(x,limit): return max(-min(limit,4),min(x,limit))')
        token = self.prep(odd)
        with patch.object(wire,'request',return_value=reply(json.dumps(dict(clip=GOOD['clip'])))):
            end = lab.collect(self.path,token)
        score, = lab.grade(self.path,end['closure'],self.private)['results']
        self.assertEqual(score['status'],'PUBLIC_ONLY_RECOVERY')
        self.assertEqual(score['private_delta'],0)
        self.assertFalse(score['repaired'])

    def test_private_loss_never_promoted(self):
        odd = dict(GOOD,clip='def clip(x,limit): return max(-min(limit,4),min(x,limit))')
        token = self.prep(odd)
        # Correct for both public examples but wrong for other bounds.
        bad = 'def clip(x,limit): return max(-limit,min(x,limit)) if limit in (4,5) else 0'
        with patch.object(wire,'request',return_value=reply(json.dumps(dict(clip=bad)))):
            end = lab.collect(self.path,token)
        score, = lab.grade(self.path,end['closure'],self.private)['results']
        self.assertFalse(score['repaired'])
        self.assertEqual(score['status'],'PRIVATE_REGRESSION')
        self.assertIn('clip',score['lower_pass_counts'])
        self.assertIn('clip/2',score['private_losses'])

    def test_paired_must_be_an_explicit_boolean(self):
        with self.assertRaisesRegex(ValueError, 'boolean'):
            self.prep(paired='false')

    def test_row_loss_hidden_by_an_aggregate_gain(self):
        def candidate(expr):
            return dict(GOOD,clip=('def clip(x,limit): return max(-limit,min(x,limit))+'+expr))
        first = candidate('(x in (12,-6))')
        second = candidate('(x == 2)')
        from aura.evaluation57 import grade
        before,_ = lab._credits(CASE,first,grade(CASE,first))
        after,_ = lab._credits(CASE,second,grade(CASE,second))
        self.assertEqual(after-before,{'clip/1','clip/2'})
        self.assertEqual(before-after,{'clip/4'})

    def test_terminal_interruption_and_wrong_approval(self):
        token = self.prep()
        with patch.object(wire,'request',side_effect=wire.Stop('TIMEOUT')) as request:
            with self.assertRaises(ValueError):
                lab.collect(self.path,'different')
            request.assert_not_called()
            with self.assertRaises(wire.Stop):
                lab.collect(self.path,token)
            folder = self.path/'collection'
            self.assertTrue((folder/'00.start').exists())
            self.assertFalse((folder/'closed.json').exists())
            self.assertEqual(study57.read(folder/'STOP.json')['reason'],'TIMEOUT')
            with self.assertRaises(ValueError):
                lab.collect(self.path,token)
            request.assert_called_once()

    def test_changed_inputs_rejected_before_call(self):
        token = self.prep()
        (self.path/'drafts.json').write_text(json.dumps(dict(mix=GOOD)))
        with self.assertRaisesRegex(ValueError,'changed'):
            lab.collect(self.path,token)

    def test_public_pass_does_not_overstate_private_failure(self):
        misleading = dict(GOOD,clip='def clip(x,limit): return max(-limit,min(x,limit)) if limit in (4,5) else 0')
        token = self.prep(misleading)
        with patch.object(wire,'request',side_effect=AssertionError('no public failure')):
            end = lab.collect(self.path,token)
        result, = lab.grade(self.path,end['closure'],self.private)['results']
        self.assertFalse(result['repaired'])
        self.assertEqual(result['status'],'PRIVATE_CHECKS_FAILED')

    def test_passing_task_uses_zero_requests(self):
        token = self.prep(GOOD)
        with patch.object(wire,'request',side_effect=AssertionError('already passing')), \
                patch.object(comparison,'_identity',side_effect=AssertionError('unnecessary probe')):
            end = lab.collect(self.path,token)
        self.assertEqual(end['calls'],0)
        self.assertEqual(lab.verify(self.path,end['closure'])[0],end)
