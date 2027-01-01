import unittest

from patch_identity import same_patch


class MatchingExamples(unittest.TestCase):
    def test_same_record(self):
        record = ("patch.1@example.org", 2, 1, 3)
        self.assertIs(same_patch(record, record), True)

    def test_wrong_position(self):
        self.assertIs(same_patch(("a@b", 2, 1, 3), ("a@b", 2, 2, 3)), False)

    def test_different_total(self):
        self.assertIs(same_patch(("a@b", 2, 1, 3), ("a@b", 2, 1, 2)), False)

    def test_cover_letter(self):
        record = ("cover@example.org", 1, 0, 3)
        self.assertIs(same_patch(record, record), False)


if __name__ == "__main__":
    unittest.main()
