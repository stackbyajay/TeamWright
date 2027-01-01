"""Check delivery against the original records at every local read boundary."""
import random
import struct
import unittest

from frames import decode


class Reads(unittest.TestCase):
    def check_reads(self, payloads, callbacks, *, missing=0):
        # Derive delivery positions from the encoder, without decoding the stream.
        records = [struct.pack('>H', len(data)) + data for data in payloads]
        source = b''.join(records)
        ends = [0]
        for record in records:
            ends.append(ends[-1] + len(record))

        position = delivered = 0
        tail = b''
        received = []
        for widths in callbacks:
            chunks = []
            for width in widths:
                chunks.append(source[position:position + width])
                position += width
            before = chunks.copy()
            result = decode(chunks, tail)
            self.assertEqual(chunks, before)
            self.assertIs(type(result), tuple)
            batch, tail = result
            self.assertIs(type(batch), list)
            self.assertIs(type(tail), bytes)

            first = delivered
            while delivered < len(records) and ends[delivered + 1] <= position:
                delivered += 1
            self.assertEqual(len(batch), delivered - first)
            for index, data in enumerate(batch, first):
                self.assertIs(type(data), bytes)
                self.assertEqual(data, payloads[index], index)
            self.assertEqual(tail, source[ends[delivered]:position])
            received.extend(batch)

        self.assertEqual(position, len(source) - missing)
        self.assertEqual(received, payloads[:delivered])
        self.assertEqual(delivered, len(payloads) - int(missing > 0))

    def test_one_byte_per_read(self):
        data = [b'', b'\xff', b'abc', b'', b'\0\x01']
        total = sum(len(item) + 2 for item in data)
        self.check_reads(data, [[1]] * total)

    def test_empty_reads_during_header_and_payload(self):
        self.check_reads([b'ABC', b'', b'xyz'],
                         [[1], [], [0, 0], [1, 1], [], [0], [2, 2], [], [5]])

    def test_final_partial_header_after_a_burst(self):
        self.check_reads([b''] * 8192 + [b'last', b'ab'],
                         [[16384], [2, 4, 1], []], missing=3)

    def test_unfinished_payload_containing_header_bytes(self):
        self.check_reads([b'\x80', b'\0\0\0\x02ab\xff'],
                         [[3, 2], [1], [0, 3], [2]], missing=1)

    def test_interleaved_readers(self):
        left = decode([b'\0\x04AB'])
        right = decode([b'\0\x01R\0'])
        self.assertEqual(left, ([], b'\0\x04AB'))
        self.assertEqual(right, ([b'R'], b'\0'))
        self.assertEqual(decode([b'CD\0\0'], left[1]), ([b'ABCD', b''], b''))
        self.assertEqual(decode([b'\x02XY'], right[1]), ([b'XY'], b''))

    def test_seeded_variable_reads_and_lengths(self):
        rng = random.Random(40217)
        lengths = [0, 255, 256, 32768, 65535] + [rng.randrange(600) for _ in range(120)]
        data = [rng.randbytes(size) for size in lengths]
        remaining = sum(lengths) + 2 * len(lengths)
        callbacks = []
        while remaining:
            widths = []
            for _ in range(rng.randrange(1, 6)):
                size = min(remaining, rng.randrange(1, 2049))
                widths.append(size)
                remaining -= size
            callbacks.append(widths)
        self.check_reads(data, callbacks)
