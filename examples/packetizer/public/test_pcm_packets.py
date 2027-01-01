import unittest
from pcm_packets import packetize


class Examples(unittest.TestCase):
    def test_split_frame(self):
        self.assertEqual(packetize([b'ab', b'cde'], 2, 2), ([b'abcd'], b'e'))

    def test_carry(self):
        self.assertEqual(packetize([b'bc'], 3, 1, b'a'), ([b'abc'], b''))

    def test_long(self):
        self.assertEqual(packetize([b'abcdefg'], 1, 3), ([b'abc', b'def'], b'g'))

    def test_no_chunks(self):
        self.assertEqual(packetize([], 4, 1, b'a'), ([], b'a'))

    def test_empty_chunk(self):
        self.assertEqual(packetize([b'a', b''], 2, 1), ([], b'a'))

    def test_invalid(self):
        with self.assertRaises(ValueError):
            packetize([b'x'], True, 1)
