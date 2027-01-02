"""Prove equality of integer expressions by checking a finite set of residues."""

import ast
import keyword
import math
import operator


_OPERATIONS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
}
_MAX_PERIOD = 65536
_MAX_NODES = 256
_MAX_LITERAL_BITS = 2048
_MAX_WORK = 2_000_000


class _Analysis:
    def __init__(self):
        self.nodes = 0
        self.literal_bits = 0

    def derive(self, node, name):
        """Return p, d and f such that f(x + p) = f(x) + d for every integer x."""
        self.nodes += 1
        if self.nodes > _MAX_NODES:
            raise ValueError
        if type(node) is ast.Constant:
            value = node.value
            if type(value) is not int:
                raise ValueError
            self.literal_bits += value.bit_length()
            if self.literal_bits > _MAX_LITERAL_BITS:
                raise ValueError
            return 1, 0, lambda x: value
        if type(node) is ast.Name:
            if type(node.id) is not str or node.id != name or type(node.ctx) is not ast.Load:
                raise ValueError
            return 1, 1, lambda x: x
        if type(node) is ast.UnaryOp:
            p, d, f = self.derive(node.operand, name)
            if type(node.op) is ast.UAdd:
                return p, d, f
            if type(node.op) is ast.USub:
                return p, -d, lambda x: -f(x)
            raise ValueError
        if type(node) is ast.BinOp and type(node.op) in (ast.RShift, ast.LShift):
            # Python right shifts round down, including for negative integers.
            if (type(node.right) is not ast.Constant or type(node.right.value) is not int
                    or not 0 <= node.right.value <= 127):
                raise ValueError
            op = ast.FloorDiv() if type(node.op) is ast.RShift else ast.Mult()
            return self.derive(ast.BinOp(node.left, op, ast.Constant(1 << node.right.value)), name)
        if type(node) is not ast.BinOp or type(node.op) not in _OPERATIONS:
            raise ValueError

        op = _OPERATIONS[type(node.op)]
        a, da, f = self.derive(node.left, name)
        b, db, g = self.derive(node.right, name)
        if op in (operator.add, operator.sub):
            p = math.lcm(a, b)
            d = op(da * (p // a), db * (p // b))
        elif op is operator.mul:
            # A zero increment at period one proves the factor is constant.
            if (a, da) == (1, 0):
                p, d = b, f(0) * db
            elif (b, db) == (1, 0):
                p, d = a, da * g(0)
            else:
                raise ValueError
        else:
            if type(node.right) is not ast.Constant or node.right.value <= 0:
                raise ValueError
            k = node.right.value
            # Shift by enough periods to preserve the remainder, even for da < 0.
            scale = k // math.gcd(da, k)
            p = a * scale
            d = da * scale // k if op is operator.floordiv else 0
        if p > _MAX_PERIOD:
            raise ValueError
        return p, d, lambda x: op(f(x), g(x))


def prove(expressions):
    """Return a proof summary for equal expressions, or None if unproven."""
    if type(expressions) is not list or not 2 <= len(expressions) <= _MAX_NODES:
        return None
    forms = []
    period = 1
    analysis = _Analysis()
    try:
        for pair in expressions:
            if type(pair) not in (tuple, list) or len(pair) != 2:
                return None
            node, names = pair
            if type(names) is not list or len(names) != 1:
                return None
            name = names[0]
            if (
                type(name) is not str
                or not name.isidentifier()
                or keyword.iskeyword(name)
                or name == "__debug__"
            ):
                return None
            form = analysis.derive(node, name)
            period = math.lcm(period, form[0])
            if period > _MAX_PERIOD or period * analysis.nodes > _MAX_WORK:
                return None
            forms.append(form)

        # Every integer is q * period + r, including negative integers.
        first_period, first_delta, first = forms[0]
        increment = first_delta * (period // first_period)
        if any(d * (period // p) != increment for p, d, _ in forms):
            return None
        others = [f for _, _, f in forms[1:]]
        for r in range(period):
            value = first(r)
            if any(f(r) != value for f in others):
                return None
        return {"period": period, "increment": increment, "checked": period}
    except (AttributeError, TypeError, ValueError, RecursionError):
        return None
