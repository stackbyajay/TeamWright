"""Held-out boundaries, output ownership and exact input types."""
import sys
import unittest

from pcm_packets import packetize


class PacketBoundaries(unittest.TestCase):
    def test_no_arrivals_preserve_unaligned_carry(self):
        for chunks in ([], [b'', b'', b'']):
            self.assertEqual(packetize(chunks, 3, 2, b'abcde'), ([], b'abcde'))

    def test_one_byte_packets_preserve_zero_and_repeated_bytes(self):
        self.assertEqual(packetize([b'\0\xff', b'', b'\xff\0'], 1, 1),
                         ([b'\0', b'\xff', b'\xff', b'\0'], b''))

    def test_packet_crosses_multiple_partial_frames(self):
        chunks = [b'c', b'', b'de', b'fghij', b'k', b'lmnop', b'', b'qrst']
        self.assertEqual(packetize(chunks, 3, 3, b'ab'),
                         ([b'abcdefghi', b'jklmnopqr'], b'st'))

    def test_last_byte_of_packet(self):
        carry = b'1234567'
        self.assertEqual(packetize([b'8'], 4, 2, carry), ([b'12345678'], b''))
        self.assertEqual(packetize([b'89'], 4, 2, carry), ([b'12345678'], b'9'))

    def test_tail_contains_complete_and_partial_frames(self):
        self.assertEqual(packetize([b'1234567'], 3, 3), ([], b'1234567'))
        self.assertEqual(packetize([b'123456789abcdefg'], 3, 3),
                         ([b'123456789'], b'abcdefg'))

    def test_exact_output_types_and_keyword_arguments(self):
        result = packetize(chunks=[b'bcdefghij'], frame_bytes=2,
                           frames_per_packet=2, carry=b'a')
        self.assertIs(type(result), tuple)
        packets, tail = result
        self.assertIs(type(packets), list)
        for packet in packets:
            self.assertIs(type(packet), bytes)
        self.assertIs(type(tail), bytes)
        self.assertEqual(result, ([b'abcd', b'efgh'], b'ij'))

    def test_packet_list_is_fresh_even_for_aligned_or_empty_input(self):
        for chunks in ([], [b'ab', b'cd']):
            original = chunks.copy()
            first = packetize(chunks, 2, 1)
            second = packetize(chunks, 2, 1)
            self.assertEqual(first, (original, b''))
            self.assertIs(type(first), tuple)
            self.assertIs(type(first[0]), list)
            self.assertIs(type(first[1]), bytes)
            self.assertIsNot(first[0], chunks)
            self.assertIsNot(first[0], second[0])
            first[0].append(b'xx')
            self.assertEqual(second, (original, b''))
            self.assertEqual(chunks, original)

    def test_carry_does_not_change_input_list(self):
        chunks = [b'', b'12', b'34567', b'8', b'']
        before = chunks.copy()
        self.assertEqual(packetize(chunks, 2, 2, b'0'), ([b'0123', b'4567'], b'8'))
        self.assertEqual(chunks, before)

    def test_short_stream_with_width_beyond_index_range(self):
        huge = sys.maxsize + 1
        for frame, count in ((huge, 1), (1, huge), (sys.maxsize, 3)):
            self.assertEqual(packetize([b'c', b'def'], frame, count, b'ab'),
                             ([], b'abcdef'))

    def test_many_tiny_chunks_in_one_packet(self):
        fragments = [b'01234567', b'', b'89abcdef'] * 8192
        self.assertEqual(packetize(fragments, 4, 32768),
                         ([b'0123456789abcdef' * 8192], b''))


class InvalidInputs(unittest.TestCase):
    def test_nonpositive_dimensions_even_without_data(self):
        for frame, count in ((0, 2), (1, 0), (-1, 2), (2, -3), (-2, -3)):
            with self.assertRaises(ValueError, msg=repr((frame, count))):
                packetize([], frame, count)

    def test_boolean_and_subclass_dimensions(self):
        class Size(int):
            pass

        for value in (True, False, Size(2)):
            with self.assertRaises(ValueError):
                packetize([b'1234'], value, 2)
            with self.assertRaises(ValueError):
                packetize([b'1234'], 2, value)

    def test_non_integer_dimensions(self):
        for value in (None, 1.0, '2', b'3', [], {}):
            with self.assertRaises(ValueError, msg=repr(value)):
                packetize([], value, 1)
            with self.assertRaises(ValueError, msg=repr(value)):
                packetize([], 1, value)

    def test_exact_list_required(self):
        class Chunks(list):
            pass

        for chunks in (None, b'', '', (), (b'a',), {}, iter([b'a']), Chunks([b'a'])):
            with self.assertRaises(ValueError, msg=type(chunks).__name__):
                packetize(chunks, 2, 2)

    def test_chunk_must_be_exact_bytes_even_if_empty(self):
        class Fragment(bytes):
            pass

        for value in (None, 0, '', 'xy', [], bytearray(), memoryview(b'x'), Fragment(b'a')):
            with self.assertRaises(ValueError, msg=type(value).__name__):
                packetize([value], 2, 2)

    def test_late_invalid_chunk_preserves_input(self):
        chunks = [b'12345678', b'', b'9', bytearray(b'0')]
        with self.assertRaises(ValueError):
            packetize(chunks, 2, 2, b'a')
        self.assertEqual(chunks, [b'12345678', b'', b'9', bytearray(b'0')])
        self.assertIs(type(chunks[-1]), bytearray)

    def test_carry_must_be_exact_bytes_even_if_empty(self):
        class Carry(bytes):
            pass

        for value in (None, 0, '', 'xy', [], bytearray(), memoryview(b'x'), Carry(b'a')):
            with self.assertRaises(ValueError, msg=type(value).__name__):
                packetize([], 2, 2, value)

    def test_carry_cannot_contain_a_complete_packet(self):
        for carry in (b'abcd', b'abcde', b'abcdefgh'):
            with self.assertRaises(ValueError, msg=repr(carry)):
                packetize([], 2, 2, carry)
        with self.assertRaises(ValueError):
            packetize([b'b'], 1, 1, b'a')
