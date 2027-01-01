"""Recovery is a separately approved proposal. The spent ticket stays closed."""
from pathlib import Path
from unittest.mock import patch
import json
import unittest

from aura import allocate, comparison, dialogue, manager, mission57, queue_repair58 as bridge
from aura import repair_lab58 as lab, transport57, workforce
from tests import test_workforce50 as demo
from tests.test_repair_lab58 import reply
from tests.test_session57 import CASE, GOOD, OMIT


def project(root, consumer):
    for sub in ('base','reference','public','private'):
        (root/sub).mkdir(parents=True)
    spec = dialogue.read(demo.SOURCE/'design.json')
    spec.update(goal=CASE['title'],outcome='Return the saturated sums in order.',
                inputs=[],contracts=[dict(module=p['name'],produces=p['name'],reads=p['needs'],
                      risk='standard',check=p['spec']) for p in CASE['parts']])
    def checks(name, sample):
        args,val = sample
        body = 'import unittest\nimport '+name+' as unit\n'
        if name=='mix_audio':
            body+='from clip import clip\nfrom pair_sums import pair_sums\n'
            body+='unit.clip=clip\nunit.pair_sums=pair_sums\n'
        return (body+'class Check(unittest.TestCase):\n    def test_one(self):\n'
               f'        self.assertEqual(unit.{name}(*{args!r}),{val!r})\n')
    for part in CASE['parts']:
        n = part['name']
        (root/f'brief_{n}.md').write_text(part['spec'])
        (root/'base'/(n+'.py')).write_text(f'def {n}(*args): return None\n')
        (root/'reference'/(n+'.py')).write_text(consumer if n=='mix_audio' else GOOD[n])
        for branch, rows in [('public','public_checks'),('private','checks')]:
            text = checks(n,CASE[rows][n][0])
            if n=='mix_audio':
                text = text.replace('from clip import clip\nfrom pair_sums import pair_sums',
                                    GOOD['clip']+'\n'+GOOD['pair_sums'])
            (root/branch/('test_'+n+'.py')).write_text(text)
    (root/'private/test_integrated.py').write_text(mission57.MARKER+json.dumps(CASE)+
         '\n# INTERNAL_HOLDOUT\n'+checks('mix_audio',CASE['checks']['mix_audio'][3]))
    spec['routing'] = dict(needs={p['name']:['counting'] for p in CASE['parts']})
    return spec


class QueueRecovery(unittest.TestCase):
    def blocked(self,source):
        harness = demo.Workforce()
        self.addCleanup(harness.doCleanups)
        harness.setUp()
        self.home = harness.home
        src = harness.home/'generated'
        design = project(src,source)
        with workforce.connection(harness.store) as db:
            spec = allocate.prepare(db,demo.PROJECT,design)
        spec['management']['verified_source']=True
        with patch.object(demo,'SOURCE',src),patch.object(harness,'prepare',return_value=spec):
            _,q = harness.start('marked')
            for name in 'ab':
                self.assertEqual(harness.review(q,name),'PASS')
            if harness.review(q,'c')=='PASS':
                self.assertEqual(q.join('quality')['status'],'BLOCKED')
        self.assertEqual(q.snapshot()['state'],'BLOCKED')
        return q

    def test_recovered_consumer_keeps_ticket_closed_and_no_private_prompt(self):
        q = self.blocked(OMIT)
        original = q.snapshot()
        run,job = q.path.parent,self.home/'repair'
        ready = bridge.prepare(run,job)
        self.assertEqual(ready['max_calls'],1)
        def request(mode,prompt,limit,seconds):
            self.assertEqual(mode,'ollama')
            self.assertNotIn('INTERNAL_HOLDOUT',prompt)
            self.assertNotIn('[-20, 30]',prompt)
            return reply(json.dumps(dict(mix_audio=GOOD['mix_audio'])))
        with patch.object(comparison,'_identity'),patch.object(transport57,'request',side_effect=request):
            received = lab.collect(job,ready['approval'])
        result = bridge.review(run,job,received['closure'])
        self.assertFalse(result['promoted'])
        self.assertTrue(result['results'][0]['repaired'])
        self.assertEqual(result['for_inspection']['files'],{'mix_audio.py':GOOD['mix_audio']})
        self.assertEqual(q.snapshot(),original)
        with self.assertRaises(ValueError):
            manager.export(run)
        (run/'proposals'/'a-1.json').write_text('{}')
        with self.assertRaises(ValueError):
            bridge.review(run,job,received['closure'])

    def test_stopped_at_component_review_with_missing_proof(self):
        q = self.blocked('def mix_audio(a,b,limit): return []')
        run = q.path.parent
        self.assertEqual(q.snapshot()['tasks']['c']['state'],'BLOCKED')
        self.assertEqual(bridge.prepare(run,self.home/'job')['max_calls'],1)
        proof, = (run/'handoffs').glob('*.json')
        proof.unlink()
        with self.assertRaises(ValueError):
            bridge.prepare(run,self.home/'wrong')
