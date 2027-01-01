"""Regression coverage for the measured handoff, typed builder and winner gate."""
from copy import deepcopy
import itertools
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from aura import evidence79 as h, tools70
from aura.engineering import digest
from tools import trial79 as trial, outcomes79 as report, lookup79, catalog79

D='tiles'
OLD=h.SEEDS[D]
GOOD='(length - 1) % chunk + 1'
NEW=h.build(D,GOOD)


def measure(x):
    n,b,t=x
    return x+[t==n%b,t==(n-1)%b+1]


FIRST=list(map(measure,h.INPUTS[D]))
ROWS=FIRST+list(map(measure,h.neighbors(D,FIRST)))
MEASURED=h.measurements(D,ROWS,OLD)


def grade(raw):
    points=[list(x) for x in itertools.product(range(1,32),range(1,10),range(1,10))]
    rows=list(map(measure,points))
    excluded=[x[:-2] for x in ROWS]+[h.PROBES[D]]
    outputs=h.outputs(D,raw,rows)
    def counts(hide):
        b=dict(total=0,passed=0,retained=0,gained=0,lost=0,still_failed=0,errors=0)
        for r,y in zip(rows,outputs,strict=True):
            if hide and r[:-2] in excluded:continue
            b['total']+=1
            a,c=r[-1]==r[-2],r[-1] is y
            b['passed']+=c
            b['errors']+=y is None
            b[['still_failed','gained','lost','retained'][2*a+c]]+=1
        return b
    g=counts(False)
    g.update(old_sha256=tools70.fingerprint(OLD),source_sha256=tools70.fingerprint(raw),
             heldout=counts(True),status='PASS' if g['total']==g['passed'] else 'FAIL')
    return dict(seed=g,draft=deepcopy(g))


class Investigator(unittest.TestCase):
    def test_first_failure_preserved(self):
        for m in h.ARMS:
            self.assertEqual(h.packet(D,m,MEASURED,OLD)['rows'][:2],FIRST[:2])
    def test_first_eight_precommitted(self):
        self.assertEqual(h.packet(D,'fixed',MEASURED,OLD)['rows'],FIRST)
    def test_change_in_initial_failure_changes_experiments(self):
        x=deepcopy(FIRST)
        x[2][-1]=not x[2][-1]
        self.assertNotEqual(h.neighbors(D,x),h.neighbors(D,FIRST))
    def test_pairs_are_adjacent(self):
        rows=h.packet(D,'dynamic',MEASURED,OLD)['rows']
        for a,b in zip(rows[2::2],rows[3::2],strict=True):
            self.assertEqual(sum(abs(x-y) for x,y in zip(a[:-2],b[:-2])),1)
    def test_fixed_does_not_select_from_measured_answers(self):
        a=deepcopy(ROWS)
        a[-1][-1]=not a[-1][-1]
        self.assertEqual(h.select(D,a)['fixed'],list(range(1,9)))
    def test_changed_labels_can_change_dynamic_selection(self):
        outcomes=set()
        for j in range(8,32):
            r=deepcopy(ROWS)
            r[j][-1]=not r[j][-1]
            outcomes.add(tuple(h.select(D,r)['dynamic']))
        self.assertGreater(len(outcomes),1)
    def test_prompt_only_measurements_differ(self):
        prompts=[]
        for a in h.ARMS:
            q=json.loads(h.prompt(h.packet(D,a,MEASURED,OLD)))
            user=q['messages'][-1]['content'].splitlines()
            self.assertNotIn(OLD,str(q))
            self.assertEqual(q['options']['num_predict'],512)
            self.assertEqual(len(json.loads(user[2])),8)
            prompts.append(user)
        self.assertNotEqual(prompts[0][2],prompts[1][2])
        self.assertEqual(prompts[0][:2]+prompts[0][3:],prompts[1][:2]+prompts[1][3:])
    def test_budget_and_order(self):
        for group in (h.FRESH,h.HISTORY):
            self.assertEqual(sum(h.ORDER[d][0]=='fixed' for d in group),len(group)//2)
            self.assertTrue(all(sorted(h.ORDER[d])==sorted(h.ARMS) for d in group))
    def test_no_probe_overlap(self):
        self.assertEqual(len({tuple(r[:-2]) for r in ROWS+[measure(h.PROBES[D])]}),33)
    def test_measurement_count_exact(self):
        for bad in (ROWS[:31],ROWS+[measure(h.PROBES[D])]):
            with self.assertRaises(ValueError):h.select(D,bad)
    def test_input_shift(self):
        with self.assertRaises(ValueError):h.neighbors(D,FIRST[::-1])
    def test_invalid_input(self):
        for x in [[True,2,1],[2,1,False],[2,0,1],[0,3,1],[1,4,10],[1,2]]:
            self.assertFalse(h.legal(D,x))
    def test_all_domain_bounds(self):
        for d in h.DOMAINS:
            self.assertTrue(all(h.legal(d,x) for x in h.INPUTS[d]+[h.PROBES[d]]))
            self.assertFalse(h.legal(d,[999]*len(h.NAMES[d])))
    def test_duplicates(self):
        with self.assertRaises(ValueError):h.select(D,ROWS[:-1]+[ROWS[1]])
    def test_invalid_flags(self):
        for k in (-1,-2):
            r=deepcopy(ROWS)
            r[0][k]=int(r[0][k])
            with self.assertRaises(ValueError):h.select(D,r)
    def test_misreported_old_behavior(self):
        r=deepcopy(ROWS)
        r[-1][-2]=not r[-1][-2]
        with self.assertRaises(ValueError):h.measurements(D,r,OLD)
    def test_changed_selectors(self):
        m=deepcopy(MEASURED)
        m['indices']['dynamic']=m['indices']['fixed']
        with self.assertRaises(ValueError):h.packet(D,'dynamic',m,OLD)
    def test_no_extra_leak(self):
        for extra in ['source','probe','arm','answer','indices']:
            with self.assertRaises(ValueError):h.prompt(dict(h.packet(D,'fixed',MEASURED,OLD),**{extra:NEW}))
    def test_no_unknown_methods(self):
        with self.assertRaises(ValueError):h.packet(D,'other',MEASURED,OLD)


class Types(unittest.TestCase):
    def test_deterministic_builder(self):
        self.assertEqual(NEW,'tail == ((length - 1) % chunk + 1)')
        self.assertEqual(h.outputs(D,NEW,ROWS),[r[-1] for r in ROWS])
    def test_no_boolean_output(self):
        for x in ['length < chunk','not (length == chunk)','(length==1) and (chunk==1)']:
            with self.assertRaises(TypeError):h.build(D,x)
    def test_no_implicit_truthiness(self):
        for x in ['0 if length else 1','length and chunk','not chunk','(1 < 2) == length']:
            with self.assertRaises(TypeError):h.build(D,x)
    def test_no_boolean_coercion(self):
        for x in ['(length > chunk) + 1','-(length==1)','(length < 1) * chunk','0 if length == 1 else length == chunk']:
            with self.assertRaises(TypeError):h.build(D,x)
    def test_typed_conditional(self):
        x=h.build(D,'length if length < chunk and not (length == 1) else 1')
        self.assertIs(h.outputs(D,x,[[2,3,2,None,None]])[0],True)
    def test_no_expected_output_input(self):
        with self.assertRaises(ValueError):h.build(D,'tail')
    def test_no_alternate_spelling(self):
        for x in ['00','0x1','0b1','0_0','True','False','3','1.0']:
            with self.assertRaises(ValueError):h.build(D,x)
    def test_reject_calls_and_assignment(self):
        for x in ['min(length,chunk)','(a:=1)','a.b','[length]','length # comment']:
            with self.assertRaises((SyntaxError,ValueError)):h.build(D,x)
    def test_expression_length(self):
        with self.assertRaises(ValueError):h.build(D,'1'+' '*512)
    def test_no_conversion_of_abstentions(self):
        self.assertEqual(h.recognized({'answer':'ABSTAIN'}),(None,'ABSTAINED'))
        self.assertEqual(h.recognized({'answer':1}),(None,'INVALID_RESPONSE'))


class Verification(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.good=grade(NEW)
    def test_correct_full_domain(self):
        self.assertEqual(h.classify(D,OLD,NEW,self.good),'PASS')
        self.assertEqual(self.good['seed']['heldout']['total'],h.TOTALS[D]-33)
    def test_old_exposure_size_rejected(self):
        p=deepcopy(self.good)
        p['seed']['heldout']['total']=h.TOTALS[D]-9
        with self.assertRaises(ValueError):h.classify(D,OLD,NEW,p)
    def test_missing_heldout_proof(self):
        p=deepcopy(self.good)
        del p['draft']['heldout']['errors']
        with self.assertRaises(ValueError):h.classify(D,OLD,NEW,p)
    def test_any_loss_vetoed(self):
        raw=h.build(D,'1')
        self.assertEqual(h.classify(D,OLD,raw,grade(raw)),'REGRESSION')
    def test_partial_gain_held(self):
        raw=h.build(D,'length % chunk if chunk > 1 else 1')
        self.assertEqual(h.classify(D,OLD,raw,grade(raw)),'INCOMPLETE')
    def test_no_credit_for_rewording(self):
        raw=h.build(D,'length % chunk')
        self.assertEqual(h.classify(D,OLD,raw,grade(raw)),'NO_PROGRESS')
    def test_zero_divisor_is_invalid(self):
        raw=h.build(D,'length // (chunk - chunk)')
        self.assertEqual(h.classify(D,OLD,raw,grade(raw)),'INVALID_RESULT')
    def test_no_binding_swap(self):
        with self.assertRaises(ValueError):h.classify(D,OLD,OLD,self.good)
    def test_catalog_requires_identity(self):
        with self.assertRaises(ValueError):lookup79.diagnose({},'stale',D,8,4,4)
    def test_no_catalog_outside_domain(self):
        bank=dict(schema=lookup79.SCHEMA,prior={},entries={D:{}})
        with patch.object(lookup79,'PRIOR',digest({})):
            with self.assertRaises(ValueError):lookup79.diagnose(bank,digest(bank),D,1,0,1)
    def test_scheduling_ceiling(self):
        spec=dict(max_calls=17,attempt_limit=1)
        with TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):trial.execute(Path(tmp),None,spec,None,None)
    def test_missing_proof_cannot_score(self):
        r=dict(method='fixed',domain=D,outcome='PASS',reason='VERIFIED',queue='READY_FOR_REVIEW',
               integration='PASS',passed=h.TOTALS[D],lost_seed=0,lost_draft=0,first_fixed=True,failed=[])
        with self.assertRaises(ValueError):report.section([D],dict(results={'tiles_fixed':r}))
    def test_one_fresh_win_insufficient(self):
        a=dict(wins=dict(dynamic=['pitch'],fixed=[]))
        self.assertEqual(report.coaching(a,dict(wins=dict(fixed=[],dynamic=[])))['t9'],1)
    def test_need_strict_lead(self):
        a=dict(wins=dict(dynamic=['pitch'],fixed=['tiles']))
        b=dict(wins=dict(dynamic=['stripe'],fixed=[]))
        self.assertFalse(report.coaching(a,b)['qualified'])
    def test_unique_win_both_groups(self):
        a=dict(wins=dict(dynamic=['pitch'],fixed=[]))
        b=dict(wins=dict(dynamic=['stripe'],fixed=[]))
        self.assertTrue(report.coaching(a,b)['qualified'])
