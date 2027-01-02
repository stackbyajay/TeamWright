"""No provider calls. The positive path exercises the grader using trusted controls."""
from collections import Counter
from copy import deepcopy
import json
from unittest import TestCase
from unittest.mock import patch

from aura.assignments813 import public_tasks
from aura import oracles813 as grade


class AssignmentBank(TestCase):
    def test_five_categories_unique_and_fresh_copies(self):
        tasks = public_tasks()
        self.assertEqual(Counter(t['category'] for t in tasks),
                         dict.fromkeys(('audio','state','bitmasks','timing','boundaries'),4))
        for key in ('id','contract','starter'):
            self.assertEqual(len({t[key] for t in tasks}),20)
        self.assertEqual(tasks,json.loads(json.dumps(tasks)))
        tasks[0]['probes'][0][0].reverse()
        tasks[0]['public'].clear()
        self.assertNotEqual(tasks,public_tasks())

    def test_packets_contain_only_public_data(self):
        for t in public_tasks():
            self.assertEqual(set(t),{'id','category','contract','starter','public','probes'})
            public = t['public']
            self.assertEqual(set(public),{'args','actual','expected'})
            self.assertEqual(len(t['probes']),2)
            self.assertTrue(all(type(a) is list for a in t['probes']))
            self.assertNotIn(grade.rival_description(t['id']),json.dumps(t))
            inputs = [public['args'],*t['probes'],*(a for a,_ in grade._CONTROLS[t['id']])]
            self.assertEqual(len({json.dumps(a) for a in inputs}),len(inputs))

    def test_rival_and_control_probes(self):
        for task in public_tasks():
            key = task['id']
            with self.subTest(key=key):
                hyp, visible, a, b = grade._RIVALS[key]
                self.assertEqual(hyp,grade.rival_description(key))
                self.assertEqual(task['public']['actual'],visible)
                values = grade.probe_key(key)
                self.assertEqual(set(values),{'actual','expected'})
                self.assertEqual([grade._starter(key)(*p) for p in task['probes']],values['actual'])
                matches = [x == y for x,y in zip(values['actual'],values['expected'],strict=True)]
                self.assertEqual(sorted(matches),[False,True])
                different = [n for n,x,y in zip('AB',values['actual'],[a,b],strict=True) if x != y]
                self.assertEqual(different,[grade.distinguishing_probe(key)])

    def test_deterministic_baselines(self):
        report = grade.audit()
        self.assertEqual(report,grade.audit())
        for metric,want in [('total',10384),('independent_controls',101),
                            ('original_passes',3327),('original_failures',7057)]:
            self.assertEqual(sum(row[metric] for row in report),want)
        for row in report:
            self.assertGreater(row['original_passes'],0)
            self.assertGreater(row['original_failures'],0)
            self.assertEqual(row['original_passes']+row['original_failures'],row['total'])

    def test_all_controls_reject_starters_and_accept_known_good(self):
        for packet in public_tasks():
            key = packet['id']
            with self.subTest(key=key):
                # Using the reference on both sides is a harness control only.
                # The literal, separately calculated cases must also agree.
                positive = grade.compare(key,grade._EXPECT[key])
                self.assertEqual(positive['status'],'PASS')
                self.assertEqual(positive['candidate_passes'],positive['total'])
                self.assertEqual(positive['regressions'],0)
                self.assertEqual(positive['fixed'],positive['original_failures'])
                self.assertEqual(positive['controls_passed'],positive['independent_controls'])
                negative = grade.compare(key,grade._starter(key))
                self.assertEqual(negative['status'],'FAIL')
                self.assertEqual(negative['candidate_failures'],positive['fixed'])
                self.assertLess(negative['controls_passed'],positive['independent_controls'])
                self.assertEqual(negative['fixed'],0)

    def test_bad_reference_even_if_public_result_matches(self):
        key='state-02'
        reference=grade._EXPECT[key]
        def bad_reference(events):
            return 99 if events == [2,0,1] else reference(events)
        with patch.dict(grade._EXPECT,{key:bad_reference}):
            with self.assertRaisesRegex(ValueError,'control mismatch'):
                grade.compare(key,bad_reference)

    def test_duplicate_or_non_distinguishing_rival_is_blocked(self):
        key='boundaries-02'
        hyp,visible,*_ = grade._RIVALS[key]
        with patch.dict(grade._RIVALS,{key:(hyp,visible,*grade.probe_key(key)['actual'])}):
            with self.assertRaisesRegex(ValueError,'ambiguous rival'):
                grade.distinguishing_probe(key)

    def test_mutation_type_confusion_and_input_alias_are_rejected(self):
        args = [[1,0]]
        before = deepcopy(args)
        def mutator(xs):
            xs.clear()
            return [1,0]
        for fn in (mutator,lambda xs:xs,lambda xs:[True,0],lambda xs:(1,0),lambda xs:1/0):
            self.assertFalse(grade._passes(fn,args,[1,0]))
        self.assertEqual(args,before)

    def test_constant_answer_and_regressions_are_rejected(self):
        row = grade.compare('state-02',lambda events:1)
        self.assertEqual(row['status'],'FAIL')
        self.assertGreater(row['regressions'],0)
        self.assertEqual(row['original_failures']-row['fixed']+row['regressions'],
                         row['candidate_failures'])
