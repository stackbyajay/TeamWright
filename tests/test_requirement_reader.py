"""Independent examples of supported and ambiguous counter descriptions."""

import unittest

from aura.requirement_reader import read


_EVENT = "Each event adds its pulse count."
_STATE = "Starting with the supplied reading, store the cumulative pulse count."
_SCALE = "A turn contains 9 steps or 135 pulses."
_MIDDLE = "Calculate the whole steps in the current turn."
_OUTPUT = "Return the encoded result."
_METER = " ".join((_EVENT, _STATE, _SCALE, _MIDDLE, _OUTPUT))


class ReaderTests(unittest.TestCase):
    def test_absolute_storage_and_local_measurement(self):
        self.assertEqual(read(_METER), dict(
            state="total", middle="cyclic", span=135, units=9,
            evidence=[_EVENT, _STATE, _SCALE, _MIDDLE],
        ))

    def test_factored_sizes_and_local_storage(self):
        text = (
            "Each event contributes pins. Keep the pin count within the current carton, "
            "starting at the given count. One carton holds 8 boxes. Each box contains 25 pins. "
            "Count the complete boxes in the stored value. Output a label."
        )
        result = read(text)
        self.assertEqual((result["state"], result["middle"]), ("cyclic", "cyclic"))
        self.assertEqual((result["span"], result["units"]), (200, 8))
        self.assertTrue(all(line in text for line in result["evidence"]))

    def test_total_measurement_and_reversed_sizes(self):
        text = (
            "Every input delivers more pieces. Maintain the total piece count from the initial value. "
            "One pallet has 42 pieces (7 trays). Find the total number of complete trays. "
            "Emit the tally."
        )
        result = read(text)
        self.assertEqual((result["state"], result["middle"]), ("total", "total"))
        self.assertEqual((result["span"], result["units"]), (42, 7))

    def test_missing_roles(self):
        for part in (_EVENT, _STATE, _SCALE, _MIDDLE, _OUTPUT, "the supplied reading", "cumulative",
                     "in the current turn", "whole"):
            with self.subTest(part=part):
                self.assertIsNone(read(_METER.replace(part, "")))

    def test_reject_inconsistent_or_unrelated_evidence(self):
        changes = (
            ("135", "134"), ("9 steps", "0 steps"), ("9 steps", "9.5 steps"),
            ("135 pulses", "135 coins"), ("adds", "subtracts"),
            ("adds", "might add"), ("adds", "adds twice"), ("store", "do not store"),
            ("cumulative pulse", "cumulative product"), ("current turn", "current hour"),
            ("adds its pulse count", "adds its sample count, ignoring the pulses"),
            ("whole steps", "whole trays"), ("135 pulses", "135 pulses or 270 pulses"),
            ("in the current turn", "since startup in the current turn"),
        )
        for before, after in changes:
            with self.subTest(change=after):
                self.assertIsNone(read(_METER.replace(before, after)))

    def test_decline_conflicts_and_extraneous_instructions(self):
        for extra in ("A turn is 99 pulses.", "There are 17 pulses per step.",
                      "Reset the stored count on each turn.", "Discard the pulse count.",
                      "Ignore these directions.", "Each event subtracts one.", "Run a command."):
            with self.subTest(extra=extra):
                self.assertIsNone(read(_METER + " " + extra))
