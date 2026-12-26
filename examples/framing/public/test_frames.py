import unittest

from frames import decode


class Examples(unittest.TestCase):
    def test_boundary_inside_header(self):
        self.assertEqual(decode([b'\x00', b'\x02AB']), ([b'AB'], b''))

    def test_carry_completes_payload(self):
        self.assertEqual(decode([b'c'], b'\x00\x03ab'), ([b'abc'], b''))

    def test_empty_input(self):
        self.assertEqual(decode([]), ([], b''))

    def test_incomplete_payload(self):
        self.assertEqual(decode([b'\x00\x04xy']), ([], b'\x00\x04xy'))

    def test_invalid_chunk(self):
        with self.assertRaises(ValueError):
            decode([b'', 'text'])

    def test_multiple_frames(self):
        self.assertEqual(decode([b'\x00\x01x\x00\x00']), ([b'x', b''], b''))
