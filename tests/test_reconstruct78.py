"""Contract isolation, measured progress, reuse admission and bounded queue behavior."""
import copy
import itertools
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aura import reconstruct78 as h, catalog78 as bank, tools70
from aura.engineering import digest
from aura.queue import Queue
from tools import trial78 as trial, trial75 as protocol, outcomes78 as report, lookup78
from tools.trace66 import write

D='turn'
OLD=h.SEEDS[D]
NEW='start > end + guard'
COMPARE=dict(action='COMPARE')


def measure(x):
    end,guard,start=x
    return x+[start>end+guard+1,start>=end+guard+1]


ROWS=list(map(measure,h.INPUTS[D]))
PROBE=measure(h.PROBES[D])
PANEL=h.panel(D,ROWS)


def packet(arm='blind'):
    return h.packet(D,PANEL,arm,OLD,COMPARE)


def assess(old,new):
    points=[list(p) for p in itertools.product(range(21),range(7),range(21))]
    expected=[measure(p)[-1] for p in points]
    args=[p+[None,None] for p in points]
    a=h.outputs(D,old,args)
    b=h.outputs(D,new,args)
    def block(excluded):
        g=dict(total=0,passed=0,retained=0,lost=0,gained=0,still_failed=0,errors=0)
        for p,x,y,k in zip(points,a,b,expected,strict=True):
            if p in excluded:continue
            g['total']+=1
            g['passed']+=int(y is k)
            g['errors']+=int(y is None)
            g[('still_failed','gained','lost','retained')[int(x is k)*2+int(y is k)]]+=1
        return g
    g=block([])
    return dict(g,heldout=block(h.INPUTS[D]+[h.PROBES[D]]),old_sha256=tools70.fingerprint(old),
                source_sha256=tools70.fingerprint(new),status='PASS' if g['passed']==g['total'] else 'FAIL')


class PublicContract(unittest.TestCase):
    def test_balanced_order(self):
        for group in [h.FRESH,h.HISTORY]:
            self.assertEqual([h.ORDER[d][0] for d in group],h.ARMS*3)
            for d in group:self.assertEqual(set(h.ORDER[d]),set(h.ARMS))
    def test_different_code_only(self):
        def payload(a):return json.loads(h.prompt(packet(a)))
        v,b=map(payload,h.ARMS)
        line='Faulty expression: '+OLD+'\n'
        text=v['messages'][1]['content']
        self.assertEqual(text.count(line),1)
        v['messages'][1]['content']=text.replace(line,'')
        self.assertEqual(v,b)
        self.assertEqual([m['role'] for m in b['messages']],['system','user'])
        self.assertEqual(b['options']['num_predict'],512)
        self.assertEqual(b['model'],'qwen2.5-coder:7b')
    def test_no_blind_source_or_answer(self):
        for data in (packet(),h.manifest(D,packet(),PROBE),json.loads(h.prompt(packet()))):
            for src in (OLD,NEW):
                self.assertNotIn(src,json.dumps(data))
    def test_no_private_probe_in_either_request(self):
        for arm in h.ARMS:
            self.assertNotIn(json.dumps(PROBE,separators=(',',':')),h.prompt(packet(arm)).decode())
    def test_first_failure_is_numbered_from_one(self):
        self.assertEqual(packet()['failed'],[2,4])
        self.assertIn(b'First failed row (1-based): 2',h.prompt(packet()))
    def test_field_injection(self):
        for key in ['answer','probe','history','grade','notes','tool']:
            with self.subTest(key=key),self.assertRaises(ValueError):h.prompt(dict(packet(),**{key:NEW}))
    def test_changed_contract(self):
        with self.assertRaises(ValueError):h.prompt(dict(packet(),contract='other'))
    def test_reordered_inputs(self):
        with self.assertRaises(ValueError):h.panel(D,ROWS[::-1])
    def test_non_integer(self):
        rows=copy.deepcopy(ROWS)
        rows[2][0]=False
        with self.assertRaises(ValueError):h.panel(D,rows)
    def test_non_bool(self):
        rows=copy.deepcopy(ROWS)
        rows[2][-1]=0
        with self.assertRaises(ValueError):h.panel(D,rows)
    def test_unmeasured_source(self):
        with self.assertRaises(ValueError):h.packet(D,PANEL,'blind',NEW,COMPARE)
    def test_altered_witness(self):
        with self.assertRaises(ValueError):h.prompt(dict(packet(),failed=[1,4]))
    def test_no_failure(self):
        with self.assertRaises(ValueError):h.panel(D,[x[:-1]+[x[-2]] for x in ROWS])
    def test_no_reuse_override(self):
        with self.assertRaises(ValueError):h.packet(D,PANEL,'visible',OLD,dict(action='REUSE'))
    def test_duplicate_inputs(self):
        with self.assertRaises(ValueError):h.panel(D,ROWS[:-1]+[ROWS[0]])


class Grading(unittest.TestCase):
    def decision(self,new,first=OLD):
        return h.classify(D,first,new,dict(seed=assess(OLD,new),draft=assess(first,new)))
    def test_pass(self):self.assertEqual(self.decision(NEW),'PASS')
    def test_explicit_no_change(self):self.assertEqual(self.decision(OLD),'NO_CHANGE')
    def test_formatting_is_not_a_fix(self):self.assertEqual(self.decision('('+OLD+')'),'NO_PROGRESS')
    def test_equivalent_program(self):self.assertEqual(self.decision('end + guard + 1 < start'),'NO_PROGRESS')
    def test_invalid_type(self):self.assertEqual(self.decision('1'),'INVALID_RESULT')
    def test_division(self):self.assertEqual(self.decision('start // guard > end'),'INVALID_RESULT')
    def test_partial_improvement(self):
        self.assertEqual(self.decision('start > end + guard + (guard % 2)'),'INCOMPLETE')
    def test_regression(self):self.assertEqual(self.decision('start >= end + guard'),'REGRESSION')
    def test_draft_only_loss(self):
        alt='start > end + guard + (guard % 2)'
        other='start > end + guard + (1 - guard % 2)'
        self.assertEqual(assess(OLD,alt)['lost'],0)
        self.assertGreater(assess(other,alt)['lost'],0)
        self.assertEqual(self.decision(alt,other),'REGRESSION')
    def test_seed_only_loss(self):
        raw='start >= end + guard'
        draft='start >= end'
        self.assertGreater(assess(OLD,raw)['lost'],0)
        self.assertEqual(assess(draft,raw)['lost'],0)
        self.assertEqual(self.decision(raw,draft),'REGRESSION')
    def test_public_success_not_sufficient(self):
        raw='start > end + guard and not (end == 1 and guard == 1)'
        self.assertEqual(h.outputs(D,raw,ROWS+[PROBE]),[r[-1] for r in ROWS+[PROBE]])
        self.assertEqual(self.decision(raw),'REGRESSION')
    def test_source_swapped(self):
        with self.assertRaises(ValueError):h.grade(D,OLD,OLD,assess(OLD,NEW))
    def test_heldout_mismatch(self):
        proof=assess(OLD,NEW)
        proof['heldout']['total']-=1
        with self.assertRaises(ValueError):h.grade(D,OLD,NEW,proof)
    def test_one_boolean_count(self):
        proof=assess(OLD,NEW)
        proof['errors']=False
        with self.assertRaises(ValueError):h.grade(D,OLD,NEW,proof)
    def test_never_execute_function_call(self):
        with self.assertRaises(ValueError):h.routine(D,'min(end,guard) == start')


class Catalog(unittest.TestCase):
    def setUp(self):
        self.item=dict(source=NEW,source_sha256=tools70.fingerprint(NEW),domain=D,
                       contract='older brief',parameters=h.NAMES[D])
        self.bank=dict(entries={'saved':self.item})
        self.check=lambda raw:assess(OLD,raw)
    def route(self):
        return bank.route(self.bank,digest(self.bank),D,h.NAMES[D],h.CONTRACTS[D],self.check)
    def test_changed_contract_rechecked(self):
        record,selected=self.route()
        self.assertEqual(selected,NEW)
        self.assertTrue(record['tried'][0]['contract_changed'])
    def test_wrong_domain(self):
        self.item['domain']='other'
        self.assertEqual(self.route()[0]['action'],'COMPARE')
    def test_wrong_arguments(self):
        self.item['parameters']=h.NAMES[D][::-1]
        self.assertEqual(self.route()[1],None)
    def test_corrupt_pin(self):
        with self.assertRaises(ValueError):bank.search(self.bank,'untrusted',D,h.NAMES[D])
    def test_different_contract(self):
        with self.assertRaises(ValueError):bank.route(self.bank,digest(self.bank),D,h.NAMES[D],'unrelated',self.check)
    def test_corrupt_source(self):
        self.item.update(source=OLD)
        with self.assertRaises(ValueError):self.route()
    def test_partial_evidence(self):
        self.check=lambda raw:dict(status='PASS',total=1,passed=1,errors=0,source_sha256=tools70.fingerprint(raw))
        with self.assertRaises(ValueError):self.route()
    def test_failed_recheck(self):
        self.item.update(source=OLD,source_sha256=tools70.fingerprint(OLD))
        self.assertEqual(self.route()[0]['action'],'COMPARE')
    def test_changed_grade(self):
        self.check=lambda raw:assess(OLD,OLD)
        with self.assertRaises(ValueError):self.route()
    def test_repeated_entries_count_once(self):
        self.bank.update(prior=dict(entries=dict(copy=self.item)))
        self.assertEqual(len(self.route()[0]['tried']),1)
    def test_reuse_bounds(self):
        for d in h.FRESH:
            for values in h.INPUTS[d]+[h.PROBES[d]]:
                self.assertTrue(lookup78.legal(d,values))
            self.assertFalse(lookup78.legal(d,[999]*len(h.NAMES[d])))
    def test_noninteger_lookup(self):
        with self.assertRaises(ValueError):lookup78.legal('turn',[False,1,2])


class ScoreAndQueue(unittest.TestCase):
    def test_coaching_threshold(self):
        def score(f,b,a,z):
            return report.coaching(dict(wins=dict(visible=f,blind=b)),dict(wins=dict(visible=a,blind=z)))['t9']
        self.assertEqual(score([],['weave'],[],['gate']),2)
        self.assertEqual(score([],['weave'],[],[]),1)
        self.assertEqual(score(['fade'],['weave'],[],['gate']),1)
        self.assertEqual(score([],[],[],['gate']),1)
        self.assertEqual(score([],['weave'],['gate'],['gate']),1)
    def test_wrong_approval(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            write(root/'plan.json',{})
            with patch.object(protocol,'ask') as send:
                with self.assertRaises(ValueError):trial.collect(root,approval='different')
                send.assert_not_called()
    def test_no_duplicate_after_lock(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            write(root/'plan.json',{})
            write(root/'lock.json',{})
            with patch.object(trial,'prepare'),patch.object(trial,'seal',return_value='pin'),patch.object(protocol,'ask') as send:
                with self.assertRaises(FileExistsError):trial.collect(root,approval=digest({}))
                send.assert_not_called()
    def test_handoff_isolation(self):
        with tempfile.TemporaryDirectory() as folder:
            q=Queue(Path(folder)/'run.db')
            role='turn_blind'
            data=packet()
            q.create(h.manifest(D,data,PROBE),cap=1,attempt_limit=1)
            with self.assertRaises(ValueError):protocol.begin(q,role,'repair')
            t=protocol.begin(q,role,'observe')
            protocol.handoff(q,role,'observe',t,data)
            self.assertEqual(h.reopen(q,data),data)
            with self.assertRaises(ValueError):h.reopen(q,packet('visible'))
            t=protocol.begin(q,role,'repair')
            files={D+'.py':h.routine(D,NEW)}
            self.assertEqual(protocol.submit(q,role,'repair',t,files)['status'],'PASS')
            q.join('integration')
            self.assertEqual(q.snapshot()['state'],'READY_FOR_REVIEW')
    def test_limit_moves_to_other_method(self):
        with tempfile.TemporaryDirectory() as folder:
            first=h.ORDER[D][0]
            def transport(role,*args):
                if role==D+'_'+first:return None,'LIMIT_REACHED'
                return {'answer':'ABSTAIN'},'OK'
            route={D:COMPARE}
            inputs={D:(PANEL,PROBE,OLD,COMPARE,None)}
            spec=dict(domains=[D],order=h.ORDER,max_calls=2)
            record=trial.execute(Path(folder),None,spec,(inputs,route),transport)
            self.assertEqual([r['reason'] for r in record['results'].values()],['LIMIT_REACHED','ABSTAINED'])
            self.assertTrue(all(r['queue']=='BLOCKED' for r in record['results'].values()))
