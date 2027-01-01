"""Release-independent checks. No model, release archive or remote service required."""
import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aura import independent76 as h, catalog76
from aura.engineering import digest
from tools import trial76 as t, trial75 as paired
from tools.trace66 import write,sha


def measure(x):
    w,k,s = x
    return x+[s==w-k, s==len(range(0,w-k,2))]


D = 'crop'
PUBLIC = list(map(measure,h.INPUTS[D][:6]))
PROBE = measure(h.INPUTS[D][6])
TRUTH = h.CORRECT[D]
SOURCE = h.ALTERNATIVES[D][TRUTH]
PANELS = {p:h.investigate(D,p,PUBLIC,measure) for p in h.ORDER[D]}
ACTIVE = PANELS['active']
WITNESS = next(k for k,v in ACTIVE['steps'][0]['predictions'].items()
               if v is not ACTIVE['steps'][0]['row'][-1] and
               ACTIVE['steps'][1]['predictions'][k] is ACTIVE['steps'][1]['row'][-1])
EXPOSED = h.INPUTS[D]+[s['input'] for p in PANELS.values() for s in p['steps']]


def revision(first=TRUTH,choice=TRUTH,witness=0,panel=ACTIVE):
    return h.adjudicate(D,first,dict(choice=choice,witness=witness),panel)


def user(stage,**kwargs):
    obj=h.providers._decode(h.request(D,stage,PUBLIC,**kwargs))
    return obj['messages'][-1]['content']


def grade(loss=0):
    def part(n,m):
        return dict(total=n,passed=n-loss,gained=m,retained=n-m-loss,lost=loss,still_failed=0,errors=0)
    return dict(**part(h.TOTALS[D],500),heldout=part(h.TOTALS[D]-len(EXPOSED),495),
                status='FAIL' if loss else 'PASS',old_sha256=h.tools70.fingerprint(h.SEEDS[D]),
                source_sha256=h.tools70.fingerprint(SOURCE))


class Assignments(unittest.TestCase):
    def test_count(self):
        self.assertEqual(sum(h.TOTALS.values()),62372)

    def test_menus(self):
        for d in h.NAMES:
            rows=[x+[None,h.predictions(d,x)[h.CORRECT[d]]] for x in h.INPUTS[d][:6]]
            self.assertTrue(t.challenge(d,rows))
            self.assertEqual(set(h.scores(d,rows).values()),{6})

    def test_opaque_ids(self):
        for d in h.NAMES:
            self.assertEqual(set(h.MENUS[d]),{'RK','RP','RU','RY'})
            self.assertFalse(set(h.MENUS[d])&set(h.ALTERNATIVES[d]))

    def test_no_positional_shortcut(self):
        for d in h.NAMES:
            for a,b in zip(h.ALTERNATIVES[d].values(),h.MENUS[d].values()):
                self.assertNotEqual(a,b)

    def test_omissions(self):
        self.assertEqual(set(h.OMIT),{'lanes','planar'})

    def test_same_layout_after_reload(self):
        for d in h.NAMES:
            self.assertEqual(list(h.layout(d)[3].items()), list(h.MENUS[d].items()))

    def test_old_measurement_rejected(self):
        with self.assertRaises(ValueError):
            h.investigate(D,'active',PUBLIC,lambda x:PUBLIC[0])

    def test_observation_limit(self):
        for p in PANELS.values():
            self.assertEqual(len(p['steps']),2)

    def test_active_splits(self):
        self.assertTrue(all(s['novel'] for s in ACTIVE['steps']))

    def test_no_probe(self):
        self.assertEqual(len(set(map(tuple,EXPOSED))),11)

    def test_invalid_policy(self):
        with self.assertRaises(ValueError):
            h.investigate(D,'other',PUBLIC,measure)

    def test_blind_first(self):
        self.assertNotIn('New observations',user('initial'))
        self.assertNotIn(SOURCE,user('initial'))

    def test_writer_blind(self):
        text=user('ai',panel=ACTIVE,decision=revision())
        for k,raw in h.MENUS[D].items():
            self.assertNotIn(raw,text)
            self.assertNotIn(k+' ',text)
        self.assertIn('ABSTAIN',text)

    def test_repair_menu_only(self):
        text=user('hybrid',panel=ACTIVE,decision=revision())
        self.assertIn('ABSTAIN',text)
        for k,raw in h.MENUS[D].items():
            self.assertIn(k+' '+raw,text)
        self.assertNotIn('previous choice',text)
        self.assertNotIn('witness',text)

    def test_foreign_observation(self):
        with self.assertRaises(ValueError):
            h.request(D,'diagnosis',PUBLIC[::-1],panel=ACTIVE,prior=TRUTH)


class Citations(unittest.TestCase):
    def test_zero_confirmation(self):
        self.assertTrue(revision()['verified'])

    def test_cited_confirmation(self):
        self.assertTrue(revision(witness=2)['verified'])

    def test_reversal(self):
        r=revision(WITNESS,TRUTH,1)
        self.assertTrue(r['verified'])
        self.assertNotEqual(r['proof']['previous'],r['proof']['required'])
        self.assertEqual(r['proof']['replacement'],r['proof']['required'])

    def test_wrong_citation(self):
        self.assertFalse(revision(WITNESS,TRUTH,2)['verified'])

    def test_uncited_change(self):
        self.assertFalse(revision(WITNESS,TRUTH,0)['verified'])

    def test_unsupported_change_from_correct_is_held(self):
        r=revision(TRUTH,WITNESS,1)
        self.assertEqual(r['effective'],TRUTH)
        self.assertFalse(r['verified'])

    def test_inconsistent_prior(self):
        self.assertFalse(revision(WITNESS,WITNESS,0)['verified'])

    def test_ambiguous_confirmation_is_not_proof(self):
        self.assertFalse(revision(WITNESS,WITNESS,1,PANELS['fixed'])['verified'])

    def test_invalid_indices(self):
        for k in [True,False,3,-1,0.0,None,'1']:
            self.assertFalse(revision(witness=k)['verified'])

    def test_extra_fields(self):
        self.assertFalse(h.adjudicate(D,TRUTH,dict(choice=TRUTH,witness=1,ok=True),ACTIVE)['verified'])

    def test_repeated_rows(self):
        with self.assertRaises(ValueError):
            revision(panel=dict(ACTIVE,steps=ACTIVE['steps'][:1]*2))

    def test_foreign_problem(self):
        with self.assertRaises(ValueError):
            revision(panel=dict(ACTIVE,domain='lanes'))

    def test_forged_predictions(self):
        panel=copy.deepcopy(ACTIVE)
        panel['steps'][0]['predictions'][TRUTH]=False
        with self.assertRaises(ValueError):
            revision(panel=panel)

    def test_forged_measurement(self):
        panel=copy.deepcopy(ACTIVE)
        panel['steps'][0]['row'][-1]=1
        with self.assertRaises(ValueError):
            revision(panel=panel)

    def test_decision_bound_to_panel(self):
        with self.assertRaises(ValueError):
            user('ai',panel=PANELS['fixed'],decision=revision())

    def test_no_promoting_rejected_revision(self):
        with self.assertRaises(ValueError):
            user('ai',panel=ACTIVE,decision=dict(revision(WITNESS,TRUTH,2),verified=True))


class Admission(unittest.TestCase):
    def test_explicit_abstain(self):
        for a in ('ai','hybrid'):
            self.assertEqual(h.select(D,a,{'answer':'ABSTAIN'},ACTIVE),(None,'ABSTAIN'))

    def test_no_diagnosis_letter(self):
        with self.assertRaises(ValueError):
            h.select(D,'hybrid',dict(answer=TRUTH),ACTIVE)

    def test_no_writer_selection(self):
        with self.assertRaises(ValueError):
            h.select(D,'ai',dict(answer='RK'),ACTIVE)

    def test_menu_selection(self):
        for k,s in h.MENUS[D].items():
            self.assertEqual(h.select(D,'hybrid',dict(answer=k),ACTIVE),(s,k))

    def test_own_code(self):
        for a in ('ai','hybrid'):
            self.assertEqual(h.select(D,a,dict(answer=SOURCE),ACTIVE),(SOURCE,'WRITE'))

    def test_malformed(self):
        for reply in [None,{'answer':True},{'answer':'RK','comment':'yes'},{'answer':'abs(start)'}]:
            with self.assertRaises(ValueError):
                h.select(D,'hybrid',reply,ACTIVE)

    def test_limit(self):
        self.assertEqual((t.plan()['max_calls'],h.CONFIG['max_tokens'],h.CONFIG['timeout']),(28,512,300))

    def test_repeat_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            write(p/'lock.json',{})
            with patch.object(t,'prepare',return_value={}),patch.object(t,'seal',return_value='pin'),patch.object(t,'ask') as call:
                with self.assertRaises(FileExistsError):
                    t.collect(p,approval=digest(t.plan()))
                call.assert_not_called()

    def test_unapproved(self):
        with self.assertRaises(ValueError):
            t.collect(Path('unused'),approval='old')

    def test_regression(self):
        self.assertEqual(h.decision(D,SOURCE,grade(1),EXPOSED),'REGRESSION')
        with self.assertRaises(ValueError):
            catalog76.entry(D,SOURCE,grade(1),EXPOSED)

    def test_wrong_proof(self):
        with self.assertRaises(ValueError):
            h.decision(D,SOURCE+' ',grade(),EXPOSED)

    def test_bad_exposure(self):
        with self.assertRaises(ValueError):
            h.decision(D,SOURCE,grade(),EXPOSED[:-1]+[EXPOSED[0]])

    def test_catalog_reuse(self):
        entry=catalog76.entry(D,SOURCE,grade(),EXPOSED)
        index=dict(schema=catalog76.SCHEMA,prior={},entries={'crop_active_ai':entry})
        def lookup(domain,args):
            return catalog76.lookup(index,digest(index),digest({}),None,None,None,domain,args)
        self.assertTrue(lookup(D,[8,5,2])['result'])
        self.assertEqual(lookup('lanes',[2,3,2])['action'],'HOLD')
        with self.assertRaises(ValueError):
            lookup(D,[8,5,True])

    def test_review_before_use(self):
        with tempfile.TemporaryDirectory() as tmp:
            role='crop_active_ai'
            q,rec,ticket=paired.new_lane(Path(tmp),D,'active','ai',PUBLIC,PROBE,h=h)
            with self.assertRaises(ValueError):
                h.verified_record(q,'investigate')
            paired.handoff(q,role,'investigate',ticket,ACTIVE)
            self.assertEqual(h.verified_record(q,'investigate'),ACTIVE)
            with self.assertRaises(ValueError):
                paired.begin(q,role,'repair')
