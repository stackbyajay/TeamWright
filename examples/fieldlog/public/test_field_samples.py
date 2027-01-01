import unittest

from field_samples import parse_samples


class Samples(unittest.TestCase):
    def test_last_reading_wins(self):
        text = '9,12\n  2 , 0010 \n\n09,7\n'
        self.assertEqual(parse_samples(text), ((2, 10), (9, 7)))

    def test_blank(self):
        self.assertEqual(parse_samples(' \n\t\n'), ())

    def test_bad_records(self):
        for text in ['-1,500', '5,6001', '1,2,3', '3,']:
            with self.assertRaises(ValueError):
                parse_samples(text)
