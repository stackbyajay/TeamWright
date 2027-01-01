"""Public-only repair, post-closure gates and strictly offline metering."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import cases56, evaluation57, mission57, session57 as session, study57 as study
from aura import transport57 as wire
from aura.engineering import digest
from tests.test_transport57 import LOCAL

CASE = cases56.CASES['mix']
PUBLIC = session.public_only(CASE)
GOOD = dict(clip='def clip(x,limit): return max(-limit,min(x,limit))',
            pair_sums='def pair_sums(a,b): return [x+y for x,y in zip(a,b)]',
            mix_audio='def mix_audio(a,b,limit): return [clip(s,limit) for s in pair_sums(a,b)]')
BAD = 'def clip(x,limit): return x'
OMIT = 'def mix_audio(a,b,limit): return [clip(x+y,limit) for x,y in zip(a,b)]'
PARTS = [{k:v} for k,v in GOOD.items()]


def run(arm,replies):
    attempts = []
    def ask(prompt,limit):
        attempts.append((prompt,limit))
        answer = replies.pop(0)
        return json.dumps(answer) if answer is not None else None
    return session.trial(PUBLIC,arm,ask),attempts


class PublicRepair(unittest.TestCase):
    def test_only_handoff_transmits_source(self):
        for arm in session.ARMS:
            result,asks = run(arm,[GOOD] if arm=='solo' else list(PARTS))
            self.assertEqual(result['first'],result['final'])
            self.assertEqual(sum(x[1] for x in asks),1536)
            self.assertEqual(GOOD['clip'] in asks[-1][0],arm=='handoff')
        with self.assertRaises(ValueError):
            session.trial(CASE,'solo',lambda *_:self.fail())

    def test_correction_cannot_rewrite_first_pass(self):
        row,asks = run('handoff',[dict(clip=BAD),*PARTS])
        self.assertEqual(len(asks),4)
        self.assertEqual(sum(x[1] for x in asks),2048)
        self.assertNotIn('mix_audio',row['first'])
        self.assertEqual(row['first']['clip'],BAD)
        self.assertEqual(row['final'],GOOD)
        self.assertEqual(evaluation57.grade(CASE,row['final'])['passed'],15)
        self.assertNotIn(BAD,asks[-1][0])

    def test_one_improvement_or_reject(self):
        row,asks = run('handoff',[*PARTS[:2],dict(mix_audio=OMIT),PARTS[2]])
        self.assertIn('You omitted pair_sums',asks[-1][0])
        self.assertEqual(row['first']['mix_audio'],OMIT)
        self.assertEqual(row['final'],GOOD)
        for answer in [dict(clip=BAD),None,{}]:
            row,asked = run('fixed',[dict(clip=BAD),answer,PARTS[1]])
            self.assertEqual(row['first'],row['final'])
            self.assertEqual(row['trace'][-1]['status'],'BLOCKED_PREREQUISITE')
            self.assertEqual(len(asked),3)

    def test_solo_cannot_trade_away_a_pass_or_leak_tests(self):
        row,asked = run('solo',[dict(GOOD,clip=BAD),dict(GOOD,pair_sums='def pair_sums(a,b): return []')])
        self.assertEqual(row['trace'][0]['repair'],'REJECTED')
        self.assertEqual(len(asked),2)
        self.assertFalse(any('[-20, 30]' in msg for msg,_ in asked))

    def test_recheck_error_stops_and_malformed_is_not_credited(self):
        yes = dict(status='PASS')
        with patch.object(evaluation57,'public_helper',side_effect=[yes,yes,dict(status='ERROR')]):
            with self.assertRaisesRegex(ValueError,'evaluator'):
                run('dynamic',list(PARTS))
        for text in ['{}','{"a":"ok","a":"bad"}','{"a":null}', '[]','bad']:
            self.assertEqual(session._decode(text,['a']),{'a':''})


class MissionGate(unittest.TestCase):
    def check(self,code):
        final = {'test_integrated.py':mission57.MARKER+json.dumps(CASE)+'\n'}
        changes = {n:{n+'.py':s} for n,s in code.items()}
        verdict = dict(status='PASS')
        mission57.enforce(verdict,final,changes)
        return verdict,final,changes

    def test_public_prerequisite_even_when_private_passes(self):
        r,_,_ = self.check(dict(GOOD,clip='def clip(x,limit): return max(-min(limit,4),min(x,limit))'))
        self.assertEqual(r['evaluation57']['passed'],15)
        self.assertEqual(r['status'],'BLOCKED')

    def test_no_ignored_helper_or_inconsistent_credit(self):
        bad = 'def mix_audio(a,b,limit):\n r=pair_sums(a,b)\n return [max(-limit,min(s,limit)) for s in r if clip(s,limit)==clip(s,limit)]'
        record,final,changes = self.check(dict(GOOD,mix_audio=bad))
        self.assertEqual(record['status'],'BLOCKED')
        record['status']='PASS'
        with self.assertRaises(ValueError):
            mission57.check_saved(record,final,{k:v for part in changes.values() for k,v in part.items()})

    def test_replay_exact_score_and_legacy_final(self):
        result,final,changes = self.check(GOOD)
        mission57.replay(result,final,changes)
        result['evaluation57']['passed'] -= 1
        with self.assertRaises(ValueError):
            mission57.replay(result,final,changes)
        original = dict(status='PASS')
        mission57.enforce(original,{'run.py':'pass'},changes)
        self.assertEqual(original,dict(status='PASS'))
        mission57.enforce(original,{'test_integrated.py':mission57.MARKER+'{}'},changes)
        self.assertEqual(original['status'],'BLOCKED')


class Ledger(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.post = self.enterContext(patch.object(wire,'_post',side_effect=AssertionError('offline only')))

    def test_closure_replay_checks_clock_response_and_scope(self):
        body = deepcopy(LOCAL)
        body['message']['content']=json.dumps(GOOD)
        with patch.object(wire,'request',return_value=wire.parse('ollama',body)):
            actual = study.Book(self.root,'ollama',False).trial(0,'mix',PUBLIC,'solo',None)
        def replay():
            return study.Book(self.root,'ollama',True).trial(0,'mix',PUBLIC,'solo',None)
        self.assertEqual(actual,replay())
        self.assertEqual(actual['meter']['calls'],1)
        for file,key,value in [('00-0.start','maximum',256),('00-0.reply','sent_ns',10**15),
                               ('00.trial','wall_ns',900_000_000_001)]:
            path=self.root/file
            saved=path.read_bytes()
            row=json.loads(saved)
            row[key]=value
            path.write_text(json.dumps(row))
            with self.assertRaises(ValueError):
                replay()
            path.write_bytes(saved)

    def test_pre_dispatch_bounds_and_unknown_quota(self):
        def huge(case,arm,ask):
            self.assertIsNone(ask('x'*3900,512))
            return {}
        with patch.object(session,'trial',side_effect=huge):
            result=study.Book(self.root,'ollama',False).trial(0,'mix',PUBLIC,'solo',None)
        self.assertEqual(result['meter']['calls'],0)
        self.assertEqual(study.MAX_COST,167116800)
        with self.assertRaises(ValueError):
            study._permit(dict(study='abc',mode='gemini'), 'gemini','abc')

    def test_no_resume_or_silent_paid_retry(self):
        target = self.root/'collector'
        spec = dict(order=[['mix','solo']])
        token = digest(spec)
        source = self.root/'public.json'
        study._write(source,dict(mix=PUBLIC))
        permit = dict(study=token,model=wire.GEMINI_MODEL,mode='gemini',destination=digest(str(target)),
                      owner_approved=True,operator='Muse',tier='standard',cap_nusd=study.CAP,
                      input_nusd=300,output_nusd=2500,dedicated_quota=True,
                      rpm=6,tpm=24576,requests_remaining=84)
        with patch.object(study,'preflight',return_value=spec),patch.object(study,'PUBLIC',study.checksum(source)), \
                patch.object(wire,'request',side_effect=wire.Stop('HTTP_503')) as send:
            def go(folder,approval=permit):
                study.collect(source,token,'gemini',folder,approval,wire.MUSE_ACK)
            for args in [(target,dict(permit,rpm=5)),(target,dict(permit,owner_approved=1)),
                         (self.root/'duplicate',permit)]:
                with self.assertRaises(ValueError):
                    go(*args)
            send.assert_not_called()
            with self.assertRaises(wire.Stop):
                go(target)
            self.assertTrue((target/'00-0.start').exists())
            self.assertEqual(study.read(target/'STOP.json')['reason'],'HTTP_503')
            with self.assertRaises(FileExistsError):
                go(target)
            send.assert_called_once()
