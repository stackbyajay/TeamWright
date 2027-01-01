"""Regression coverage for paired change measurement and exact project outcomes."""
import unittest
from aura import measure60 as m
from aura.duel60 import decode, delta

def body(seq):
    return 'def f(x):\n'+''.join('    x = '+str(i)+'\n' for i in seq)+'    return x\n'

class Scope(unittest.TestCase):
    def test_repeated_lines_match_in_order(self):
        result=m.edit(body([0,0,1,0]),body([1,2,0,2]))
        self.assertTrue(result['targeted'])
        self.assertEqual(result['retained'],3)

    def test_docstring_is_not_a_change(self):
        orig=body([0,1])
        self.assertFalse(m.edit(orig,orig.replace('f(x):','f(x):\n    "note"'))['changed'])

    def test_duplicate_cannot_count_twice(self):
        self.assertFalse(m.edit(body([0,1,2,3,4]),body([0]*5))['targeted'])

    def test_insertions_count_separately(self):
        self.assertTrue(m.edit(body([0,1,2]),body([0,1,2,3,4]))['targeted'])
        self.assertFalse(m.edit(body([0,1,2]),body([0,1,2,3,4,5]))['targeted'])

    def test_deletion_rounds_down(self):
        self.assertTrue(m.edit(body([0,1,2,3]),body([0,1]))['targeted'])
        self.assertFalse(m.edit(body([0,1,2,3]),body([0]))['targeted'])

    def test_signature_and_comment_padding(self):
        old=body([0,1,2,3])
        self.assertFalse(m.edit(old,old.replace('f(x)','f(z)'))['targeted'])
        self.assertFalse(m.edit(old+'    # unchanged\n'*20,'def f(x):\n    return 2\n'+'    # unchanged\n'*20)['targeted'])

    def test_packed_statements_and_dead_code_are_rejected(self):
        old=body([0,1,2,3,4])
        for new in (old+'    x = 8\n',old.replace('x = 2','x = 4; x = 3'),
                    old.replace('x = 2','return 7'),old.replace('x = 2','if x: return x')):
            self.assertFalse(m.edit(old,new)['targeted'])

    def test_invalid_program(self):
        self.assertFalse(m.edit(body([]),'def f(x):')['targeted'])

    def test_no_implicit_diagnosis(self):
        for text in ['{}','{"source":"a"}','{"source":"a","diagnosis":"  "}',
                     '{"source":"a","source":"b","diagnosis":"z"}','[]','not json']:
            self.assertIsNone(decode(text))

    def test_gain_does_not_cancel_regression(self):
        good,bad=dict(status='PASS'),dict(status='FAIL')
        result=delta(dict(a=good,b=bad,c=bad),dict(a=bad,b=good,c=good))
        self.assertEqual(result['gains'],['b','c'])
        self.assertEqual(result['losses'],['a'])

    def test_missing_case_is_not_an_improvement(self):
        with self.assertRaises(ValueError):
            delta(dict(x=dict(status='ERROR')),{})

class Evaluation(unittest.TestCase):
    def check(self,text):
        source='def quiet_runs(samples, threshold, gap, minimum):\n    '+text
        return m.measure({'runs.py':source},{'runs':[[[[0],0,1,1],[[0,1]]]]},'public')['public/runs/01']

    def test_exact_values_and_shapes(self):
        self.assertEqual(self.check('return [(0,1)]'),dict(status='PASS'))
        for expr in ('[(False,1)]','[(0,1.0)]','[[0,1]]','((0,1),)'):
            self.assertEqual(self.check('return '+expr)['reason'],'EXPECTED_LIST_OF_INT_PAIRS')

    def test_alias_and_equal_mutation(self):
        self.assertEqual(self.check('return samples')['reason'],'INPUT_ALIAS')
        self.assertEqual(self.check('samples[0]=False\n    return [(0,1)]')['reason'],'INPUT_CHANGED')

    def test_observed_wrong_answer(self):
        self.assertEqual(self.check('return [(0,3)]'),dict(status='FAIL',actual=[[0,3]]))

    def test_exception_message_withheld(self):
        self.assertEqual(self.check('raise ValueError("internal")'),dict(status='ERROR',reason='ValueError'))

    def test_unsupported_never_runs(self):
        self.assertEqual(self.check('import os\n    return [(0,1)]')['status'],'UNSUPPORTED')

    def test_pipeline_uses_both(self):
        files={'runs.py':'def quiet_runs(samples, threshold, gap, minimum): return [(0,2)]',
               'blocks.py':'def mute_blocks(runs, length, keep, block): return runs.copy()'}
        cases={'integrated':[[[[0,0],0,0,1,0,1],[[0,2]]]]}
        def check():
            return m.measure(files,cases,'private')['private/integrated/01']['status']
        self.assertEqual(check(),'PASS')
        for k in files:
            old=files[k]
            files[k]=old.partition('return')[0]+'return []'
            self.assertEqual(check(),'FAIL')
            files[k]=old
