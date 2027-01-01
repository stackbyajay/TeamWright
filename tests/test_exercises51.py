"""Fresh controls on published problems. The model is never contacted."""
import gzip
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from aura import exercises51 as ex
from aura import human_eval as old


ROOT = Path(__file__).resolve().parents[1]/'vendor'
HE = ROOT/'human-eval'/'HumanEval.jsonl.gz'
MB = ROOT/'mbpp'/'sanitized-mbpp.json'


def references():
    with gzip.open(HE, 'rt', encoding='utf-8') as file:
        human = list(map(json.loads, file))[10:30]
    return human, json.loads(MB.read_bytes())[:5]


class PacketTests(unittest.TestCase):
    def test_prompts_withheld_references_original_order(self):
        packets = ex.tasks(ROOT)
        self.assertEqual(list(packets), [f'HumanEval/{n}' for n in range(10,30)] +
                         [f'MBPP/{n}' for n in (2,3,4,6,7)])
        human, mbpp = references()
        for row in human:
            self.assertEqual(packets[row['task_id']],row['prompt'])
        for row in mbpp:
            prompt = packets['MBPP/'+str(row['task_id'])]
            self.assertEqual(prompt.split('\nRequired signature: ')[0],row['prompt'])
            for private in [*row['test_list'],row['code']]:
                self.assertNotIn(private,prompt)
        self.assertIn('differ_At_One_Bit_Pos(a, b)',packets['MBPP/6'])
        self.assertNotIn('is_Power_Of_Two',packets['MBPP/6'])

    @patch('aura.exercises51.subprocess.run')
    def test_wrong_or_incomplete_data(self, run):
        with tempfile.TemporaryDirectory() as td:
            copy = Path(td)
            for path in (MB,HE):
                new = copy/path.relative_to(ROOT)
                new.parent.mkdir()
                new.write_bytes(path.read_bytes())
            self.assertEqual(ex.tasks(copy),ex.tasks(ROOT))
            for path in (MB,HE):
                new = copy/path.relative_to(ROOT)
                data = new.read_bytes()
                for changed in (data[:-1],data+b'!',b'!'+data[1:]):
                    new.write_bytes(changed)
                    with self.assertRaises(ValueError):
                        ex.tasks(copy)
                    self.assertEqual(ex.grade(copy,'MBPP/2','pass')['reason'],'INVALID_DATASET')
                new.write_bytes(data)
        for task in ('HumanEval/0','HumanEval/30','MBPP/5','MBPP/8',None,[]):
            self.assertEqual(ex.grade(ROOT,task,'pass')['reason'],'UNKNOWN_TASK')
        for text in [None,'','    ',3,['pass'],'\ud800','a'*16385,'€'*6000,'```\npass\n```']:
            self.assertEqual(ex.grade(ROOT,'MBPP/2',text)['status'],'FAIL')
        run.assert_not_called()

    @patch('aura.exercises51.subprocess.run')
    def test_fail_closed_and_input_bytes(self, run):
        key='HumanEval/23'
        raw='    return len(string)\r\n'
        for code in (0,1,42,-9,47,49,99):
            run.return_value = subprocess.CompletedProcess([],code)
            self.assertNotEqual(ex.grade(ROOT,key,raw)['status'],'PASS')
        args, kw = run.call_args
        self.assertEqual(args[0][1:4],['-I','-S','-B'])
        self.assertEqual(kw['env'],{})
        self.assertEqual(kw['input'],raw.encode())
        self.assertFalse(Path(kw['cwd']).exists())
        self.assertEqual(kw['timeout'],5)
        for error in (OSError(),subprocess.TimeoutExpired([],5)):
            run.side_effect = error
            self.assertEqual(ex.grade(ROOT,key,raw)['status'],'ERROR')
        self.assertEqual(run.call_count,9)


class IsolatedVerifier(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        probe = ex.grade(ROOT,'HumanEval/23','    return len(string)')
        if probe['reason']=='ISOLATION_UNAVAILABLE':
            raise unittest.SkipTest('requires Linux libseccomp and resource limits')
        if probe['status']!='PASS':
            raise AssertionError(probe)

    def test_reference_and_wrong_answers_for_each_task(self):
        human,mbpp=references()
        for row in human:
            key=row['task_id']
            with self.subTest(task=key):
                self.assertEqual(ex.grade(ROOT,key,row['canonical_solution'])['status'],'PASS')
                self.assertEqual(ex.grade(ROOT,key,'    return None')['reason'],'ASSERTION_FAILED')
        for row in mbpp:
            key='MBPP/'+str(row['task_id'])
            with self.subTest(task=key):
                self.assertEqual(ex.grade(ROOT,key,row['code'])['status'],'PASS')
                signature = ex.tasks(ROOT)[key].splitlines()[-1].removeprefix('Required signature: ')
                self.assertEqual(ex.grade(ROOT,key,signature+'\n    return []')['reason'],'ASSERTION_FAILED')
        self.assertNotIn('bin',old._BUILTINS)
        self.assertNotIn('swapcase',old._METHODS)
        self.assertEqual(list(old.tasks(HE)),[f'HumanEval/{i}' for i in range(10)])

    def test_preserve_helpers_and_validate_entire_candidate(self):
        key='MBPP/6'
        fn='def differ_At_One_Bit_Pos(a,b):\n    return helper(a ^ b)'
        self.assertEqual(ex.grade(ROOT,key,fn+'\ndef helper(x): return x.bit_count()==1')['status'],'PASS')
        self.assertEqual(ex.grade(ROOT,key,fn+'\ndef helper(x): return False')['reason'],'ASSERTION_FAILED')
        self.assertEqual(ex.grade(ROOT,key,fn+'\ndef helper(x): return x.unknown()')['status'],'ERROR')
        bare='def differ_At_One_Bit_Pos(a,b):\n    return bin(a^b).count("1")==1'
        for bad in [bare+'\npass',bare+'\n'+bare,bare.replace('(a,b)','(a,b,c=0)'),
                    bare.replace('differ_At_One_Bit_Pos','other')]:
            self.assertEqual(ex.grade(ROOT,key,bad)['reason'],'SIGNATURE_MISMATCH')
        self.assertEqual(ex.grade(ROOT,'HumanEval/23','    return len(string)\npass')['status'],'FAIL')
        self.assertEqual(ex.grade(ROOT,'HumanEval/23','    # absent')['status'],'FAIL')
        self.assertEqual(ex.grade(ROOT,'HumanEval/23','    return (')['reason'],'INVALID_PYTHON')
        self.assertEqual(ex.grade(ROOT,'HumanEval/23','    return 1/0')['reason'],'RUNTIME_EXCEPTION')

    def test_only_declared_imports_and_calls(self):
        valid='    from math import gcd as g\n    return g(a,b)'
        self.assertEqual(ex.grade(ROOT,'HumanEval/13',valid)['status'],'PASS')
        for line in ['from math import factorial','from typing import List','import statistics',
                     'import math.other','return helper(string)','return string.unknown()']:
            with self.subTest(line=line):
                self.assertEqual(ex.grade(ROOT,'HumanEval/23','    '+line+'\n    return len(string)'),
                                 dict(status='ERROR',reason='UNSUPPORTED_SYNTAX'))
