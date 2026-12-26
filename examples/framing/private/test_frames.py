"""Held-out frame boundaries, ownership and validation."""
import unittest

from frames import decode


class Boundaries(unittest.TestCase):
    def test_lone_header_byte(self):
        self.assertEqual(decode([b'\xff', b'', b'']), ([], b'\xff'))

    def test_complete_header_awaits_first_payload_byte(self):
        self.assertEqual(decode([b'\0\0\0\x01']), ([b''], b'\0\x01'))

    def test_partial_header_after_final_payload(self):
        self.assertEqual(decode([b'\0\x01a\0\x01b\x80']), ([b'a', b'b'], b'\x80'))

    def test_header_split_between_carry_and_chunks(self):
        self.assertEqual(decode([b'', b'\x01', b'', b'\xff'], b'\0'), ([b'\xff'], b''))

    def test_carry_with_multiple_frames_and_unfinished_payload(self):
        carry = b'\0\0\0\x03abc\0\x02x'
        self.assertEqual(decode([], carry), ([b'', b'abc'], b'\0\x02x'))

    def test_payload_bytes_are_opaque(self):
        chunks = [b'\0\x06\0', b'\0\0\x01', b'', b'\xff\x80\0\x01\x80']
        self.assertEqual(decode(chunks), ([b'\0\0\0\x01\xff\x80', b'\x80'], b''))

    def test_both_length_bytes_are_significant(self):
        data = bytes(range(256)) + b'ab'
        self.assertEqual(decode([b'\x01\x02', data, b'\0\0']), ([data, b''], b''))

    def test_maximum_length_one_byte_short(self):
        partial = b'\xff\xff' + b'x' * 65534
        self.assertEqual(decode([partial]), ([], partial))

    def test_maximum_length_in_tiny_chunks(self):
        chunks = [b'\xff\xff'] + [b'x', b'', b'y', b'z'] * 21845
        self.assertEqual(decode(chunks), ([b'xyz' * 21845], b''))

    def test_exact_output_types_and_keyword_arguments(self):
        result = decode(chunks=[b'b\0\0\0\x04x'], carry=b'\0\x02a')
        self.assertIs(type(result), tuple)
        self.assertEqual(result, ([b'ab', b''], b'\0\x04x'))
        payloads, tail = result
        self.assertIs(type(payloads), list)
        self.assertIs(type(tail), bytes)
        for payload in payloads:
            self.assertIs(type(payload), bytes)

    def test_fresh_lists_and_input_ownership(self):
        for original, expected in [([], []), ([b'\0\x02', b'', b'hi'], [b'hi'])]:
            chunks = original.copy()
            first = decode(chunks)
            second = decode(chunks)
            self.assertEqual(first, (expected, b''))
            self.assertIs(type(first), tuple)
            self.assertIs(type(first[0]), list)
            self.assertIs(type(first[1]), bytes)
            self.assertIsNot(first[0], chunks)
            self.assertIsNot(first[0], second[0])
            first[0].append(b'changed')
            self.assertEqual(second, (expected, b''))
            self.assertEqual(chunks, original)


class InvalidInputs(unittest.TestCase):
    def test_non_list_container(self):
        for chunks in (None, b'', '', {}, (), (b'ab',), iter([b'a'])):
            with self.assertRaises(ValueError, msg=type(chunks).__name__):
                decode(chunks)

    def test_list_subclass(self):
        class Pieces(list):
            pass

        with self.assertRaises(ValueError):
            decode(Pieces([b'\0\0']))

    def test_invalid_chunks_including_empty_values(self):
        for piece in (None, 0, False, '', [], bytearray(), memoryview(b'x')):
            with self.assertRaises(ValueError, msg=type(piece).__name__):
                decode([piece])

    def test_chunk_subclass(self):
        class Piece(bytes):
            pass

        with self.assertRaises(ValueError):
            decode([Piece(b'\0\0')])

    def test_late_invalid_chunk_preserves_input(self):
        chunks = [b'\0\0', b'', b'\x02', bytearray(b'xy')]
        with self.assertRaises(ValueError):
            decode(chunks, b'\0\x01a')
        self.assertEqual(chunks, [b'\0\0', b'', b'\x02', bytearray(b'xy')])
        self.assertIs(type(chunks[-1]), bytearray)

    def test_invalid_carry_without_chunks(self):
        for carry in (None, 0, False, '', [], bytearray(), memoryview(b'x')):
            with self.assertRaises(ValueError, msg=type(carry).__name__):
                decode([], carry)

    def test_carry_subclass(self):
        class Prefix(bytes):
            pass

        with self.assertRaises(ValueError):
            decode([b'x'], Prefix(b'\0\x01'))
