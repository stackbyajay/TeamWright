import ast
import json
import unittest

from aura.expression_equivalence import prove


def expression(source, name="x"):
    return ast.parse(source, mode="eval").body, [name]


class ExpressionEquivalenceTests(unittest.TestCase):
    def test_common_period_and_argument_renaming(self):
        result = prove([
            expression("x // 4 + x % 6"),
            expression("(y - y % 4) // 4 + y - 6 * (y // 6)", "y"),
            expression("+(z % 6) + z // 4", "z"),
        ])
        self.assertEqual(json.loads(json.dumps(result)),
                         {"period": 12, "increment": 3, "checked": 12})

    def test_negative_increments_and_floor_rounding(self):
        result = prove([expression("(-7 * x + 3) // 5"),
                        expression("-((x * 7 + 1) // 5)")])
        self.assertEqual(result, {"period": 5, "increment": -7, "checked": 5})

    def test_scale_uses_gcd_and_accepts_constant_factors(self):
        result = prove([expression("x * (2 + 4) // 4"), expression("3 * x // 2")])
        self.assertEqual(result, {"period": 2, "increment": 3, "checked": 2})

    def test_scale_to_common_period_across_expressions(self):
        result = prove([expression("x"), expression("(x // 7) * 7 + x % 7")])
        self.assertEqual(result, {"period": 7, "increment": 7, "checked": 7})

    def test_equal_residues_but_different_increments(self):
        self.assertIsNone(prove([expression("x"), expression("x % 11")]))

    def test_single_disagreement_outside_small_samples(self):
        self.assertIsNone(prove([expression("x % 257"), expression("(x % 257) % 256")]))

    def test_fixed_shifts_follow_integer_semantics(self):
        self.assertIsNotNone(prove([expression("(-x) >> 4"), expression("(-x) // 16")]))
        self.assertIsNotNone(prove([expression("x << 2"), expression("x * 4")]))
        for source in ("x >> -1", "x << 10000", "x >> x", "x >> True"):
            self.assertIsNone(prove([expression(source)] * 2))

    def test_unsupported_even_when_identical(self):
        for source in ("x * x", "x / 2", "x // 0", "x % -2", "x // (1 + 1)",
                       "x % x", "x & 7", "x ** 2", "abs(x)", "y", "True", "2.0",
                       "None", "'3'", "x // True", "x % 2.0"):
            with self.subTest(source=source):
                self.assertIsNone(prove([expression(source)] * 2))

    def test_malformed_inputs(self):
        item = expression("x")
        cycle = ast.UnaryOp(op=ast.UAdd())
        cycle.operand = cycle
        for items in (None, [], [item], [item, (cycle, ["x"])], [item, ()], [item, (ast.BinOp(), ["x"])],
                      [item, (ast.Name(id="x", ctx=ast.Store()), ["x"])],
                      [item, (None, ["x"])], [item, (item[0], [])],
                      [item, (item[0], ["x", "y"])], [item, expression("1", "if")]):
            with self.subTest(items=items):
                self.assertIsNone(prove(items))

    def test_resource_bounds(self):
        for items in ([expression("x % 1000000007")] * 2,
                      [expression("x % 257 - x % 257"), expression("x % 263 - x % 263")],
                      [(ast.Constant(value=1 << 4096), ["x"])] * 2,
                      [expression("x" + "+ 1" * 150)] * 2,
                      [expression("x % 65536")] * 12):
            with self.subTest(items=items):
                self.assertIsNone(prove(items))


if __name__ == "__main__":
    unittest.main()
