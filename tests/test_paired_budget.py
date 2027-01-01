"""No provider access. Validate receipts and reservations at both budget boundaries."""
from copy import deepcopy
import unittest

from aura.paired_budget import LIMITS, charge, preflight


SOLO = dict(role='engineer', max_output=768, timeout_seconds=600,
            input_tokens=2304, output_tokens=768, elapsed_seconds=600)
LEAD = dict(role='manager', max_output=160, timeout_seconds=180,
            input_tokens=800, output_tokens=160, elapsed_seconds=180)
ENGINEER = dict(role='engineer', max_output=608, timeout_seconds=420,
                input_tokens=1504, output_tokens=608, elapsed_seconds=420)


class PairedBudget(unittest.TestCase):
    def test_identical_aggregate_ceilings(self):
        self.assertEqual(LIMITS, dict(solo=dict(engineer=(768,600)),
                                      guided=dict(manager=(160,180),engineer=(608,420))))
        for arm, rows in [('solo',[SOLO]), ('guided',[LEAD,ENGINEER])]:
            result = charge(arm, rows)
            for key,value in dict(calls=len(rows),input_tokens=2304,output_tokens=768,
                                  combined_tokens=3072,elapsed_seconds=600).items():
                self.assertEqual(result[key], value)
            self.assertIs(type(result['calls']), int)

    def test_actual_cost_includes_manager_without_rounding_or_mutation(self):
        rows = [dict(LEAD,input_tokens=712,output_tokens=71,elapsed_seconds=90.125),
                dict(ENGINEER,input_tokens=882,output_tokens=350,elapsed_seconds=211.25,
                     provider='ollama')]
        original = deepcopy(rows)
        result = charge('guided',rows)
        self.assertEqual(result['elapsed_seconds'],301.375)
        self.assertEqual(result['input_tokens'],1594)
        self.assertEqual(result['output_tokens'],421)
        self.assertEqual(result['combined_tokens'],2015)
        self.assertEqual(rows,original)

    def test_recorded_prefix_never_passes_as_a_complete_arm(self):
        with self.assertRaises(ValueError):
            charge('guided',[LEAD])
        self.assertEqual(charge('guided',[LEAD],complete=False)['combined_tokens'],960)
        self.assertEqual(charge('guided',[LEAD,ENGINEER],complete=False)['calls'],2)
        with self.assertRaises(ValueError):
            charge('guided',[LEAD],complete=0)

    def test_wrong_role_order_or_count(self):
        for arm,rows in [('solo',[LEAD]),('solo',[SOLO,SOLO]),('guided',[ENGINEER]),
                         ('guided',[LEAD,LEAD]),('guided',[ENGINEER,LEAD]),
                         ('guided',[LEAD,ENGINEER,ENGINEER]),('guided',[dict(LEAD,role='lead')]),
                         ('guided',[]),('guided',None),('guided',[None]),('solo',{}),
                         ('other',[SOLO]),([], [SOLO])]:
            with self.subTest(arm=arm,rows=rows),self.assertRaises(ValueError):
                charge(arm,rows,complete=False)

    def test_each_field_is_mandatory_and_no_substitute_for_metering(self):
        for key in SOLO:
            row = dict(SOLO)
            del row[key]
            with self.subTest(key=key),self.assertRaises(ValueError):
                charge('solo',[row])
        for key in ('input_tokens','output_tokens','elapsed_seconds','max_output','timeout_seconds'):
            for value in (True,False,None,'1',-1,0,1.5 if key!='elapsed_seconds' else -0.5,
                          float('inf'),float('nan'),10**400):
                with self.subTest(key=key,value=value),self.assertRaises(ValueError):
                    charge('solo',[dict(SOLO,**{key:value})])

    def test_per_call_caps_cannot_be_transferred(self):
        cheap = dict(LEAD,input_tokens=10,output_tokens=10,elapsed_seconds=1)
        for change in [dict(timeout_seconds=419),dict(timeout_seconds=599),
                       dict(max_output=607),dict(max_output=758),dict(max_output=608.0),
                       dict(output_tokens=609),dict(elapsed_seconds=420.0001)]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                charge('guided',[cheap,dict(ENGINEER,**change)])
        for change in [dict(output_tokens=161),dict(elapsed_seconds=180.0001)]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                charge('guided',[dict(cheap,**change)],complete=False)

    def test_excess_input_or_output_invalidates_whole_arm(self):
        for arm,rows in [('solo',[dict(SOLO,input_tokens=2305)]),
                         ('guided',[dict(LEAD,input_tokens=801),ENGINEER]),
                         ('guided',[LEAD,dict(ENGINEER,input_tokens=1505)])]:
            with self.subTest(arm=arm),self.assertRaises(ValueError):
                charge(arm,rows)

    def test_reserve_full_next_output_after_measured_prior_usage(self):
        self.assertEqual(preflight('solo',[],'engineer',2304),(768,600))
        self.assertEqual(preflight('guided',[],'manager',800),(160,180))
        self.assertEqual(preflight('guided',[LEAD],'engineer',1504),(608,420))
        previous = dict(LEAD,output_tokens=100)
        self.assertEqual(preflight('guided',[previous],'engineer',1564),(608,420))
        for arm,rows,role,bound in [('solo',[],'engineer',2305),
                                    ('guided',[LEAD],'engineer',1505),
                                    ('guided',[previous],'engineer',1565)]:
            with self.subTest(arm=arm,bound=bound),self.assertRaises(ValueError):
                preflight(arm,rows,role,bound)

    def test_preflight_rejects_repeats_wrong_order_and_damaged_history(self):
        for arm,rows,role in [('missing',[],'engineer'),('guided',[],'engineer'),
                              ('guided',[LEAD],'manager'),('solo',[],'manager'),
                              ('solo',[SOLO],'engineer'),('guided',[LEAD,ENGINEER],'engineer'),
                              ('guided',[dict(LEAD,elapsed_seconds=0)],'engineer'),
                              ('guided',None,'manager'),('solo',{},'engineer')]:
            with self.subTest(arm=arm,rows=rows,role=role),self.assertRaises(ValueError):
                preflight(arm,rows,role,10)
        for bound in (True,None,0,-1,9.0,'100',float('inf')):
            with self.subTest(bound=bound),self.assertRaises(ValueError):
                preflight('solo',[],'engineer',bound)
