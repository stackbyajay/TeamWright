"""Check literal arithmetic trees against independent quotient/remainder examples."""
import ast
import json
import sys


def value(expr, args):
    # Read only a tiny arithmetic grammar. Never import or execute submitted Python.
    match expr:
        case ast.Name(id=name):
            return args[name]
        case ast.Constant(value=x) if type(x) is int:
            return x
        case ast.BinOp(left=a, op=op, right=b):
            x, y = value(a, args), value(b, args)
            if isinstance(op, ast.Mult):
                return x * y
            if isinstance(op, ast.Sub):
                return x - y
            if isinstance(op, ast.Add):
                return x + y
            if isinstance(op, ast.FloorDiv):
                return divmod(x, y)[0]
    raise ValueError("unsupported syntax")


def inspect(packet):
    functions = {}
    for text in packet['files'].values():
        fn = ast.parse(text).body[-1]
        functions[fn.name] = ([arg.arg for arg in fn.args.args], fn.body[-1].value)
    if packet['task'] == '@integration' and set(functions) != {'frames_at', 'packet_bytes'}:
        return 'The pair must expose both the clock boundary and the payload function.'
    for rate, frequency, width in ((44100, 1000, 4), (48000, 1000, 6), (5, 8, 3)):
        whole, remainder = divmod(rate, frequency)
        frames = phase = 0
        for tick in range(32):
            carry, phase = divmod(phase + remainder, frequency)
            increment = whole + carry
            cases = {'frames_at': ((tick, rate, frequency), frames),
                     'packet_bytes': ((tick, rate, frequency, width), width * increment)}
            for name, (params, expr) in functions.items():
                args, expected = cases[name]
                if value(expr, dict(zip(params, args, strict=True))) != expected:
                    return f'Counterexample {name}{args} == {expected}'
            frames += increment
    return None


if __name__ == '__main__':
    packet = json.load(sys.stdin)['packet']
    reply = {key: packet[key] for key in ('request_id', 'task', 'reviewer', 'handle')}
    try:
        problem = inspect(packet)
    except (SyntaxError, AttributeError, ValueError, KeyError, ArithmeticError, IndexError):
        problem = 'The submitted arithmetic could not be checked for all requested inputs.'
    print(json.dumps(dict(**reply, decision='REQUEST_CHANGES' if problem else 'APPROVE',
                          note=problem or 'The arithmetic matches accumulated frame remainders at three clock ratios.')))
