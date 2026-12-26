"""Feed previous tails into successive callbacks and verify each delivery."""
import random
import struct
import unittest

from pcm_packets import packetize


def expected_callback(chunks, width, carry):
    """Accumulate individual octets with no slicing or division."""
    pending = bytearray(carry)
    complete = []
    for chunk in chunks:
        for octet in chunk:
            pending.append(octet)
            if len(pending) == width:
                complete.append(bytes(pending))
                pending.clear()
    return complete, bytes(pending)


class Streaming(unittest.TestCase):
    def check_callback(self, chunks, frame, count, carry):
        expected = expected_callback(chunks, frame * count, carry)
        result = packetize(chunks, frame, count, carry)
        self.assertIs(type(result), tuple)
        packets, tail = result
        self.assertIs(type(packets), list)
        self.assertIs(type(tail), bytes)
        self.assertEqual(len(packets), len(expected[0]))
        for index, packet in enumerate(packets):
            self.assertIs(type(packet), bytes)
            self.assertEqual(packet, expected[0][index], index)
        self.assertEqual(tail, expected[1])
        return result

    def check_stream(self, callbacks, frame, count, source):
        received = []
        carry = b''
        for chunks in callbacks:
            packets, carry = self.check_callback(chunks, frame, count, carry)
            received.extend(packets)
        self.assertEqual(b''.join(received) + carry, source)
        return received, carry

    def test_signed_mono_one_byte_per_callback(self):
        samples = (-32768, -1, 0, 1, 32767, -83, 91, 0, 145)
        source = struct.pack('<9h', *samples)
        callbacks = ([bytes([octet])] for octet in source)
        packets, tail = self.check_stream(callbacks, 2, 4, source)
        self.assertEqual([struct.unpack('<4h', p) for p in packets],
                         [samples[:4], samples[4:8]])
        self.assertEqual(struct.unpack('<h', tail), samples[8:])

    def test_packed_stereo_24_bit_channel_order(self):
        pairs = [(-8388608, 8388607), (0, -1), (-256, 256), (123456, -654321),
                 (-1, 0), (1, -2), (0, 0)]
        frames = [b''.join(n.to_bytes(3, 'little', signed=True) for n in pair)
                  for pair in pairs]
        source = b''.join(frames)
        callbacks = [[source[:1], source[1:8]], [source[8:17], source[17:19]],
                     [source[19:23], b'', source[23:]]]
        packets, tail = self.check_stream(callbacks, 6, 3, source)
        self.assertEqual(packets, [b''.join(frames[:3]), b''.join(frames[3:6])])
        self.assertEqual(tail, frames[6])

    def test_idle_callbacks_and_silence_leave_partial_frame(self):
        source = b'\xff' + bytes(49) + b'\x80'
        callbacks = [[source[:15]], [], [b'', b''], [source[15:16]],
                     [source[16:32], source[32:]], [], [b'']]
        packets, tail = self.check_stream(callbacks, 4, 4, source)
        self.assertEqual(packets, [b'\xff' + bytes(15), bytes(16), bytes(16)])
        self.assertEqual(tail, b'\0\0\x80')

    def test_interleaved_recorders_have_independent_tails(self):
        left, right = b'', b''
        for tick in range(64):
            _, left = self.check_callback([bytes([tick]), b'\x00'], 2, 5, left)
            _, right = self.check_callback([b'\xff', bytes([255 - tick]), b''], 4, 3, right)
        self.assertEqual(left, b'<\0=\0>\0?\0')
        self.assertEqual(right, b'\xff\xc3\xff\xc2\xff\xc1\xff\xc0')

    def test_seeded_variable_reads_across_pcm_formats(self):
        rng = random.Random(74219)
        for frame, count in ((1, 1), (2, 80), (3, 147), (4, 48), (6, 64), (8, 128)):
            source = rng.randbytes(16387)
            callbacks = []
            cursor = 0
            while cursor < len(source):
                chunks = []
                for _ in range(rng.randrange(1, 8)):
                    size = rng.randrange(1, 513)
                    chunks.append(source[cursor:cursor + size])
                    cursor += size
                callbacks.append(chunks)
            self.check_stream(callbacks, frame, count, source)

    def test_large_burst_followed_by_a_short_read(self):
        source = bytes(range(256)) * 2048
        callbacks = [[source[:3]], [source[3:-5]], [source[-5:]]]
        self.check_stream(callbacks, 6, 48, source)
