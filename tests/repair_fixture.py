"""Trusted label-printer examples for offline repair tests.

A grayscale value below 128 prints a black dot. Pack black dots as ones,
leftmost first in the high bit. Zero-pad each row to a whole byte before
starting the next row. Expected bytes below are hand-derived.
"""

_THRESHOLD = """def dots(samples):
    return [int(value < 128) for value in samples]
"""

_PACK = """def pack_row(bits):
    out = bytearray()
    for start in range(0, len(bits), 8):
        group = bits[start:start + 8]
        out.append(sum(bit << (7 - i) for i, bit in enumerate(group)))
    return bytes(out)
"""

_HEADER = """from threshold import dots
from packing import pack_row


def encode(rows):
"""

_TESTS = """import unittest
from threshold import dots
from packing import pack_row
from label import encode


class Helpers(unittest.TestCase):
    def test_grayscale_extremes(self):
        self.assertEqual(dots([0, 255]), [1, 0])

    def test_threshold_boundary(self):
        self.assertEqual(dots([127, 128]), [1, 0])

    def test_bit_order(self):
        self.assertEqual(pack_row([1, 0, 1, 0, 0, 1, 0, 0]), bytes([0xA4]))

    def test_partial_byte(self):
        self.assertEqual(pack_row([0, 1, 1]), bytes([0x60]))

    def test_trailing_white_dot(self):
        self.assertEqual(pack_row([1] * 8 + [0]), bytes([0xFF, 0x00]))


class Labels(unittest.TestCase):
    def test_empty_label(self):
        self.assertEqual(encode([]), b'')

    def test_aligned_rows(self):
        self.assertEqual(encode([[0] * 8, [255] * 8]), bytes([0xFF, 0x00]))

    def test_single_short_row(self):
        self.assertEqual(encode([[0, 255, 0]]), bytes([0xA0]))

    def test_separate_row_origins(self):
        self.assertEqual(encode([[0], [0]]), bytes([0x80, 0x80]))

    def test_padding_before_next_row(self):
        rows = [[255, 0, 255], [0, 255, 0]]
        self.assertEqual(encode(rows), bytes([0x40, 0xA0]))

    def test_no_silent_dot_shift(self):
        rows = [[255] * 5, [0, 255, 255, 255, 255]]
        self.assertEqual(encode(rows), bytes([0x00, 0x80]))

    def test_wide_rows(self):
        rows = [[255] * 8 + [0], [0] + [255] * 8]
        self.assertEqual(encode(rows), bytes([0x00, 0x80, 0x80, 0x00]))
"""


def project():
    """Return independent file maps for the starting point and each proposed edit."""
    baseline = {
        'threshold.py': _THRESHOLD,
        'packing.py': _PACK.replace('len(bits)', 'len(bits) - 7'),
        'label.py': _HEADER + '    return pack_row(dots([v for row in rows for v in row]))\n',
    }
    partial = {**baseline, 'packing.py': _PACK}
    stalled = {**partial, 'label.py': _HEADER + """    bits = []
    for row in rows:
        bits.extend(dots(row))
    return pack_row(bits)
"""}
    fixed = {**partial, 'label.py': _HEADER + "    return b''.join(pack_row(dots(row)) for row in rows)\n"}
    regression = {**fixed, 'threshold.py': _THRESHOLD.replace('< 128', '<= 128')}
    reformatted = {**regression, 'threshold.py': '# Grayscale conversion\n' + regression['threshold.py']}
    return baseline, {'test_label.py': _TESTS}, {
        'partial': partial, 'regression': regression, 'reformatted': reformatted,
        'stalled': stalled, 'fixed': fixed,
    }


def practice():
    from aura.verified_findings import PracticeJob

    files, tests, candidates = project()
    pack = ('bit_order', 'partial_byte', 'trailing_white_dot')
    helper = tuple('test_label.Helpers.test_' + name for name in pack)
    inventory = helper + ('test_label.Helpers.test_threshold_boundary',
                          'test_label.Helpers.test_grayscale_extremes') + tuple(
        'test_label.Labels.test_' + name for name in
        ('empty_label', 'aligned_rows', 'single_short_row', 'separate_row_origins',
         'padding_before_next_row', 'no_silent_dot_shift', 'wide_rows'))
    return (PracticeJob('printer', __doc__.strip(), files, tests, inventory, 'engineer', 'qa'),
            {'packing.py': helper}, candidates)
