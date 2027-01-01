"""Static checks on toy sources. Nothing from a candidate is executed."""
import unittest

from aura.edits import apply, numbered, schema
from aura.engineering import MAX_BYTES


def change(start, end, text):
    return dict(start=start, end=end, text=text)


class EditTests(unittest.TestCase):
    draft = {'toy.py': 'def f(x):\n    a = x\n    b = 2\n    return a\n'}

    def test_schema_and_strict_fields(self):
        top = schema()
        self.assertFalse(top['additionalProperties'])
        self.assertEqual(top['required'], ['cause', 'edits'])
        batch = top['properties']['edits']
        self.assertEqual(batch['minItems'], 1)
        self.assertFalse(batch['items']['additionalProperties'])
        self.assertEqual(batch['items']['required'], ['start', 'end', 'text'])
        self.assertEqual(batch['items']['properties']['start']['minimum'], 1)

    def test_physical_line_numbers(self):
        text = "def f():\r\n\n    return 'a\u2028b'\r"
        self.assertEqual(numbered(text), "1|def f():\n2|\n3|    return 'a\u2028b'")
        self.assertEqual(numbered('a\nb'), '1|a\n2|b')
        self.assertEqual(numbered(''), '')
        with self.assertRaises(ValueError):
            numbered(None)

    def test_indices_are_original_and_input_order_does_not_matter(self):
        edits = [change(4, 4, '    return b-a'), change(2, 2, '    x += 1\n    a = x')]
        source = dict(self.draft)
        result = apply(source, edits)
        self.assertEqual(result['toy.py'], 'def f(x):\n    x += 1\n    a = x\n    b = 2\n    return b-a\n')
        self.assertEqual(result, apply(source, edits[::-1]))
        self.assertEqual(source, self.draft)
        self.assertEqual(edits[0]['start'], 4)

    def test_deletion_and_adjacent_multiline_range(self):
        self.assertEqual(apply(self.draft, [change(2, 3, ''), change(4, 4, '    return x + 1\n')]),
                         {'toy.py': 'def f(x):\n    return x + 1\n'})

    def test_static_only_and_mixed_endings(self):
        source = {'x.py': 'raise RuntimeError()\r\na=0\nb=2\r'}
        result = apply(source, [change(2, 2, 'a=1\r\n')])
        self.assertEqual(result, {'x.py': 'raise RuntimeError()\r\na=1\nb=2\r'})

    def test_preserve_line_terminators(self):
        for ending in ('\n', '\r\n', '\r'):
            with self.subTest(ending=ending):
                source = {'x.py': 'a=0'+ending+'b=1'+ending+'c=2'}
                edits = [change(2, 2, 'b=3\nd=4\n'), change(3, 3, 'c=5\n')]
                self.assertEqual(apply(source, edits), {'x.py': ending.join(('a=0','b=3','d=4','c=5'))})

    def test_reject_unowned_scope_and_invalid_shapes(self):
        valid = change(2, 2, '    a = 3')
        for files in [{}, {'../other.py':'a=0\nb=1'}, {**self.draft, 'other.py':'a=1'}]:
            with self.subTest(files=files), self.assertRaises(ValueError):
                apply(files, [valid])
        for bad in [None, {}, [], [None], [dict(valid, filename='other.py')],
                    [dict(valid, text=False)], [{'start':2, 'text':'pass'}]]:
            with self.subTest(edits=bad), self.assertRaises(ValueError):
                apply(self.draft, bad)

    def test_reject_invalid_bounds_without_mutation(self):
        for a,b in [(True,2), (1,True), (1.0,2), (1,2.0), ('1',1), (1,None), (2,1),
                    (0,1), (-1,1), (1,5), (5,5)]:
            source = dict(self.draft)
            with self.subTest(bounds=(a,b)), self.assertRaises(ValueError):
                apply(source, [change(a,b,'    a = x+2')])
            self.assertEqual(source, self.draft)

    def test_reject_collisions_and_whole_module_replacement(self):
        for edits in [[change(2,3,''),change(3,4,'    return x')],
                      [change(2,2,''),change(2,2,'    a=4')],
                      [change(1,4,'a=1')],
                      [change(3,4,'b=1'),change(1,2,'a=2')]]:
            with self.subTest(edits=edits), self.assertRaises(ValueError):
                apply(self.draft, edits)
        with self.assertRaises(ValueError):
            apply({'toy.py':'# header\n\nx=1\n'}, [change(3,3,'x=2')])

    def test_reject_cosmetic_invalid_and_oversized_results(self):
        for value in ['    a = x','    a=x # note','    a=','    a=1\x00', '    a=3\n#'+'x'*MAX_BYTES]:
            with self.subTest(size=len(value)), self.assertRaises(ValueError):
                apply(self.draft, [change(2,2,value)])
        with self.assertRaises(ValueError):
            apply({'x.py':'a=0\nb=1'}, [change(2,2,'return 2')])
