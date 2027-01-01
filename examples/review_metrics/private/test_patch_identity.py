import unittest

from patch_identity import same_patch


class ProviderIdentityChecks(unittest.TestCase):
    def test_valid_and_cross_revision(self):
        target = ("x+y@mail.org", 4, 3, 3)
        self.assertIs(same_patch(requested=target, reported=tuple(list(target))), True)
        for variant in [("X+y@mail.org", 4, 3, 3), ("x+y@mail.org", 3, 3, 3),
                        ("x+y@mail.org", 4, 2, 3), ("x+y@mail.org", 4, 3, 4)]:
            with self.subTest(variant=variant):
                self.assertIs(same_patch(target, variant), False)
                self.assertIs(same_patch(variant, target), False)

    def test_bad_message_ids(self):
        class Alias(str):
            pass

        for name in [None, "", "a", "a@", "@b", "a@@b", "a@b c", "a\tb@c",
                     "<a@b>", "a@b>", "a@b\n", Alias("a@b")]:
            record = (name, 1, 1, 1)
            with self.subTest(name=name):
                self.assertIs(same_patch(record, record), False)

    def test_invalid_position_and_types(self):
        for numbers in [(0, 1, 1), (-1, 1, 1), (1, 2, 1), (1, 1, 0),
                        (True, 1, 1), (1, True, 1), (1, 1, True), (1.0, 1, 1),
                        ("1", 1, 1), (1, None, 1), (1, 1, 1.0)]:
            record = ("id@example", *numbers)
            with self.subTest(numbers=numbers):
                self.assertIs(same_patch(record, record), False)

    def test_wrong_shape(self):
        target = ("a@b", 1, 1, 1)
        for record in [(), target[:3], target + ("extra",), list(target), "a@b"]:
            with self.subTest(record=record):
                self.assertIs(same_patch(record, record), False)
                self.assertIs(same_patch(target, record), False)
                self.assertIs(same_patch(record, target), False)


if __name__ == "__main__":
    unittest.main()
