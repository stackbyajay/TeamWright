import unittest

from period_log import parse


class Log(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(parse('\n{"seq":65535,"stream":"left"}\n'), [('left', 65535)])

    def test_invalid(self):
        with self.assertRaisesRegex(ValueError, '2'):
            parse('\n{"seq":true,"stream":"left"}')
