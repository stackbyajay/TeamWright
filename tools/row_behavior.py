"""Compare inspected row workers in a child process. No request or repair logic."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from itertools import product
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aura import feedback85, label84, providers, row87
from aura.engineering import digest, require


def _cases():
    for size in range(1, 9):
        for group in product((0, 1), repeat=size):
            yield [[128 - bit for bit in group]], 128
    yield [], 128
    yield [[]], 0
    yield [[], []], 256
    yield row87.PUBLIC, 128
    yield row87.PUBLIC[::-1], 128
    yield [[255] * 8 + [0, 128], [0, 128] * 4 + [255, 255]], 128
    yield [[0] * 8 + [1] * 8 + [0], [1] * 8 + [0] * 8 + [1]], 1
    for cutoff in (0, 19, 255, 256):
        yield [[0, 18, 19, 20, 127, 128, 129, 254, 255]], cutoff


def _switch(reply):
    return [1 - bit for bit in reply] if type(reply) is list else reply ^ 255


def _expected(rows, cutoff, switch):
    """Build ordered call obligations from the project's existing helper oracle."""
    calls = []

    def expect(role, args):
        reply = label84.predict(label84.EXPECTED, role, args)
        if len(calls) == switch:
            reply = _switch(reply)
        calls.append([role, args, reply])
        return reply

    for row in rows:
        bits = expect('a', [row, cutoff])
        for start in range(0, len(bits), 8):
            expect('b', [bits[start:start + 8]])
    return calls


def _probes():
    for rows, cutoff in _cases():
        direct = _expected(rows, cutoff, None)
        yield rows, cutoff, None, direct
        for index, (_, _, reply) in enumerate(direct):
            if reply != []:  # No bits to invert on an empty row.
                yield rows, cutoff, index, _expected(rows, cutoff, index)


def _snapshot(value):
    """Copy at call time. Keep invalid bool, float and tuple results distinct."""
    if type(value) is int:
        return value
    if type(value) is list:
        return [_snapshot(item) for item in value]
    invalid = {'type': type(value).__name__}
    if type(value) in (tuple, bytes, bytearray):
        invalid['items'] = _snapshot(list(value))
    elif type(value) in (bool, float, str):
        invalid['value'] = repr(value)
    return invalid


def _observe(encode, worker, helpers, rows, cutoff, switch, expected):
    calls, returns = [], []
    inputs = [r[:] for r in rows]

    # Match the requested occurrence by arguments. Skipping an earlier call
    # must not redirect a switched return to an unrelated group.
    target = expected[switch][:2] if switch is not None else None
    skip = sum(event[:2] == target for event in expected[:switch])

    def measure(role, *args):
        nonlocal skip
        event = [role, _snapshot(list(args)), None]
        calls.append(event)
        reply = helpers[role](*args)
        if event[:2] == target:
            if skip == 0:
                reply = _switch(reply)
            skip -= 1
        event[2] = _snapshot(reply)
        return reply

    # The adapter's list.extend would otherwise hide a tuple returned by a worker.
    def capture(frame, event, value):
        if event == 'return' and frame.f_code is worker:
            returns.append(_snapshot(value))

    encode.__globals__.update(ink_bits=lambda row, cutoff: measure('a', row, cutoff),
                              pack_byte=lambda bits: measure('b', bits))
    original = sys.getprofile()
    output = error = None
    try:
        sys.setprofile(capture)
        output = _snapshot(encode(inputs, cutoff))
    except Exception as exc:
        error = type(exc).__name__
    finally:
        sys.setprofile(original)
    return dict(calls=calls, returns=returns, output=output, inputs=_snapshot(inputs), error=error)


def _assess(source, helpers, probes):
    env = {}
    exec(row87.assemble(source), env)
    encode = env['encode_rows']
    worker, = (c for c in encode.__code__.co_consts if getattr(c, 'co_name', '') == 'encode_row')
    responses, defects = [], []
    failures = set()
    total = missed = wrong_direct = 0
    for i, (rows, cutoff, switch, expected) in enumerate(probes):
        actual = _observe(encode, worker, helpers, rows, cutoff, switch, expected)
        responses.append(actual)
        # Match individual calls by occurrence. A missing first call must not
        # turn all subsequent calls into misses. Score ordering separately.
        unmatched = [event[:2] for event in actual['calls']]
        missing = []
        for index, event in enumerate(expected):
            if event[:2] in unmatched:
                unmatched.remove(event[:2])
            else:
                missing.append(index)
                failures.add((i, index))
        missed += len(missing)
        if actual['calls'] != expected:
            defects.append([i, missing])
            failures.add((i, 'trace'))
        per_row = []
        for role, _, reply in expected:
            if role == 'a':
                per_row.append([])
            else:
                per_row[-1].append(reply)
        if (actual['returns'] != per_row
                or actual['output'] != [value for row in per_row for value in row]):
            failures.add((i, 'output'))
            wrong_direct += switch is None
        if actual['inputs'] != rows:
            failures.add((i, 'mutation'))
        if (actual['error'] or len(actual['returns']) != len(rows)
                or any(type(row) is not list for row in actual['returns'])):
            failures.add((i, 'return'))
        total += len(expected) + 4
    metrics = dict(source=sha256(source.encode()).hexdigest(), behavior=digest(responses),
                   defect=digest(defects), missed_calls=missed, failed_traces=len(defects),
                   passed=total - len(failures), total=total,
                   probes_passed=len(probes) - len({i for i, _ in failures}),
                   wrong_direct=wrong_direct, wrong_outputs=sum(key == 'output' for _, key in failures),
                   mutations=sum(key == 'mutation' for _, key in failures))
    return metrics, failures


def compare(previous: str, proposed: str) -> dict:
    """Score each required call, full trace, output, input and row return per probe."""
    require(type(previous) is type(proposed) is str, 'expected two inspected source strings')
    pinned, env = feedback85.baseline(), {}
    for name in ('ink_bits.py', 'pack_byte.py'):
        exec(pinned[name], env)
    helpers = dict(a=env['ink_bits'], b=env['pack_byte'])
    probes = list(_probes())
    baseline, old = _assess(previous, helpers, probes)
    candidate, new = _assess(proposed, helpers, probes)
    same_defect = candidate['failed_traces'] > 0 and candidate['defect'] == baseline['defect']
    repeat = same_defect or (bool(new) and candidate['behavior'] == baseline['behavior'])
    return dict(baseline=baseline, candidate=candidate, lost=len(new - old),
                restored=len(old - new), repeat=repeat, complete=not new, probes=len(probes))


if __name__ == '__main__':
    require(sys.flags.isolated and sys.flags.no_site, 'run this child with -IBS')
    payload = providers._decode(sys.stdin.buffer.read())
    require(set(payload) == {'previous', 'proposed'}, 'wrong comparison fields')
    with redirect_stdout(StringIO()) as captured:
        result = compare(**payload)
    require(not captured.tell(), 'unexpected worker output')
    print(label84.compact(result))
