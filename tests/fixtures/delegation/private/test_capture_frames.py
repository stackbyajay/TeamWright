import unittest
from capture_frames import parse


class Boundaries(unittest.TestCase):
    def test_duplicates(self):
        self.assertEqual(parse('255,-32768,32767\r\n255,000,-0'), [(255, -32768, 32767), (255, 0, 0)])
        self.assertEqual(parse('  \n\t'), [])

    def test_outside_format(self):
        for row in ('256,0,0', '-1,0,0', '1,-32769,0', '2,0,32768', '3,2_2,1', '4,,0', '5,0,0,0'):
            with self.subTest(row=row), self.assertRaises(ValueError):
                parse('2,3,4\n' + row)
