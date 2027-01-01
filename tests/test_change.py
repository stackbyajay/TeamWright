"""Static comparisons only, including two synthetic repair sequences."""
import unittest

from aura.change import compare_sources
from aura.engineering import MAX_BYTES


class Change(unittest.TestCase):
    def check(self, before, after, expected):
        result = compare_sources({'x.py': before}, {'x.py': after})
        self.assertEqual(result, {'kind': expected, 'files': {'x.py': expected}})

    def test_identity_never_executes(self):
        source = 'raise RuntimeError("module must never run")'
        self.check(source, source, 'IDENTICAL')
        self.check(source, source + '\n# touched', 'COSMETIC')

    def test_formatting_and_documentation(self):
        left = '''"module"
class Foo:
    "class"
    @staticmethod
    async def f(x):
        "method"
        def helper():
            ""
            return 0x10
        return helper()+x
'''
        right = '''# notes
class Foo:
    @staticmethod
    async def f(x):
        def helper():
            return 16
        return helper() + x
'''
        self.check(left, right, 'COSMETIC')
        self.check("label = u'one'", 'label="one"\r\n', 'COSMETIC')

    def test_values_and_strings_outside_docstrings_matter(self):
        for left, right in [
            ('x = 1', 'x = True'),
            ('x = 1', 'x = 1.0'),
            ('x = "a"', 'x = "b"'),
            ('def f(): return "a"', 'def f(): return "b"'),
            ('def f(): f"{a()}"', 'def f(): f"{b()}"'),
            ('def f(): b"a"', 'def f(): b"b"'),
            ('if flag: "a"', 'if flag: "b"'),
            ('"doc"\n"a"', '"doc"\n"b"'),
            ('class C:\n    "doc"\n    "a"', 'class C:\n    "doc"\n    "b"'),
            ('@a\ndef f(): pass', '@b\ndef f(): pass'),
            ('if a: pass', 'if not a: pass'),
            ('x = "é"', '# coding: latin-1\nx = "é"'),
            ('x = 2 + 2', 'x = 4'),
        ]:
            with self.subTest(left=left):
                self.check(left, right, 'CHANGED')

    def test_invalid_source_even_if_identical(self):
        for code in ['def broken(:', 'return 42', 'break', 'await f()', 'def f(a,a): pass',
                     'x = "\x00"', '\udc00', '# coding: bad-encoding\npass']:
            with self.subTest(code=code):
                self.check(code, code, 'INVALID')
                self.check('pass', code, 'INVALID')
                self.check(code, 'pass', 'INVALID')

    def test_scope_and_text_validation(self):
        for malformed in [None, [], {}, {'not_python.txt':'pass'}, {'../m.py':'pass'},
                          {1: 'pass'}, {'m.py': ''}, {'m.py': 7}, {'m.py': ' '*MAX_BYTES+'x'},
                          {f'm{n}.py':'pass' for n in range(33)}]:
            self.assertEqual(compare_sources(malformed, malformed)['kind'], 'INVALID')
        self.assertEqual(compare_sources({'a.py':'pass'}, {'b.py':'pass'}),
                         {'kind':'INVALID', 'files':{'a.py':'INVALID', 'b.py':'INVALID'}})

    def test_multiple_files_preserve_names_and_priority(self):
        before = {'d.py': 'pass', 'b.py': 'pass', 'c.py': 'pass', 'a.py': 'pass'}
        after = dict(before)
        for file, code, expected in [('c.py', '# cosmetic\npass', 'COSMETIC'),
                                     ('a.py', 'x = 1', 'CHANGED'),
                                     ('b.py', 'return 0', 'INVALID')]:
            after[file] = code
            self.assertEqual(compare_sources(before, after)['kind'], expected)
        result = compare_sources(before, after)
        self.assertEqual(list(result['files']), sorted(before))
        self.assertEqual(result['files'], {'a.py':'CHANGED', 'b.py':'INVALID',
                                           'c.py':'COSMETIC', 'd.py':'IDENTICAL'})
        self.assertEqual(before, dict.fromkeys(before, 'pass'))

    def test_repeated_attempts(self):
        for module in ('counter', 'gaps'):
            initial = {module + '.py': f'def {module}(x): return x + 1'}
            previous = initial
            for n, expected in enumerate(('COSMETIC', 'IDENTICAL'), 1):
                current = {module + '.py': f'def {module}(x):  return x+1'}
                with self.subTest(module=module, attempt=n):
                    self.assertEqual(compare_sources(previous, current)['kind'], expected)
                    self.assertEqual(compare_sources(initial, current)['kind'], 'COSMETIC')
                previous = current
