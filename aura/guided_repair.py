"""Public-only selection and sealed verification of small integer repairs."""
import argparse
import ast
import hashlib
import io
import tokenize
import json
from pathlib import Path
import tempfile

from . import trial_sandbox
from .boundary_debug import operator_variants
from .engineering import digest, require, unique_object


# No expected outputs are passed to a candidate. Exceptions and non-integers
# have different outcomes from a completed but incorrect calculation.
_JUDGE = '''import json
from candidate import solve
rows = []
for args in json.load(open("inputs.json")):
    try:
        value = solve(*args)
    except Exception as error:
        rows.append(["exception", type(error).__name__])
    else:
        if type(value) != int or value.bit_length() > 128:
            rows.append(["invalid", None])
        else:
            rows.append(["integer", value])
print(json.dumps(rows))
'''
_NODES = (
    ast.Module, ast.FunctionDef, ast.arguments, ast.arg, ast.Return, ast.Assign,
    ast.AugAssign, ast.If, ast.IfExp, ast.Name, ast.Load, ast.Store, ast.Constant,
    ast.UnaryOp, ast.USub, ast.UAdd, ast.Not, ast.BinOp, ast.Add, ast.Sub, ast.Mult,
    ast.FloorDiv, ast.Mod, ast.Compare, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq,
    ast.NotEq, ast.BoolOp, ast.And, ast.Or, ast.Call, ast.BitAnd, ast.BitOr,
    ast.BitXor, ast.Invert, ast.LShift, ast.RShift, ast.In, ast.NotIn, ast.Tuple,
)
_FUNCTIONS = {'min', 'max', 'int', 'abs'}


def _hash(source):
    return hashlib.sha256(source.encode()).hexdigest()


def _integer(value):
    return type(value) is int and value.bit_length() <= 128


def _validate(source, arity):
    require(type(source) is str and 0 < len(source.encode()) <= 4096, 'source size')
    encoding, _ = tokenize.detect_encoding(io.BytesIO(source.encode()).readline)
    require(encoding == 'utf-8', 'expected UTF-8 source')
    tree = ast.parse(source)
    require(len(tree.body) == 1 and type(tree.body[0]) is ast.FunctionDef,
            'expected one function')
    fn = tree.body[0]
    args = fn.args
    require(fn.name == 'solve' and not (fn.decorator_list or fn.returns or
            getattr(fn, 'type_params', []) or args.kwarg or args.vararg or
            args.posonlyargs or args.kwonlyargs or args.defaults)
            and len(args.args) == arity, 'unsupported signature')
    local = {arg.arg for arg in args.args}
    nodes = list(ast.walk(tree))
    require(sum(type(n) is ast.FunctionDef for n in nodes) == 1, 'nested function')
    require(len(nodes) <= 256 and all(type(n) in _NODES for n in nodes), 'unsupported syntax')
    local.update(n.id for n in nodes if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store))
    require(not local.intersection(_FUNCTIONS) and all(not n.startswith('_') for n in local),
            'invalid local name')
    for n in nodes:
        if isinstance(n, ast.arg):
            require(n.annotation is None, 'annotations unsupported')
        if isinstance(n, ast.Name):
            require(n.id in local or n.id in _FUNCTIONS, 'unexpected name')
        if isinstance(n, ast.Constant):
            require(_integer(n.value), 'expected integer constant')
        if isinstance(n, ast.Call):
            require(isinstance(n.func, ast.Name) and n.func.id in _FUNCTIONS
                    and not n.keywords, 'unexpected call')
    compile(tree, 'candidate.py', 'exec')


def _rows(*groups):
    combined = []
    seen = set()
    for group in groups:
        require(type(group) is list and 1 <= len(group) <= 64, 'invalid case count')
        for row in group:
            require(type(row) is list and len(row) == 2 and type(row[0]) is list
                    and 1 <= len(row[0]) <= 4 and all(map(_integer, row[0]))
                    and _integer(row[1]), 'invalid integer case')
            require(not combined or len(row[0]) == len(combined[0][0]), 'inconsistent arity')
            key = tuple(row[0])
            require(key not in seen, 'repeated or overlapping input')
            seen.add(key)
            combined.append(row)
    return combined


def _run(source, inputs):
    with tempfile.TemporaryDirectory(prefix='tw-guided-') as folder:
        root = Path(folder)
        (root / 'candidate.py').write_bytes(source.encode())
        (root / 'inputs.json').write_text(json.dumps(inputs))
        (root / 'judge.py').write_text(_JUDGE)
        rc, out, err = trial_sandbox.run(root, ['judge.py'])
    require(rc == 0 and not err, 'sandbox did not complete cleanly')
    rows = json.loads(out)
    require(type(rows) is list and len(rows) == len(inputs), 'incomplete outcome inventory')
    for row in rows:
        require(type(row) is list and len(row) == 2 and (
            (row[0] == 'integer' and _integer(row[1])) or
            (row[0] == 'invalid' and row[1] is None) or
            (row[0] == 'exception' and type(row[1]) is str and row[1].isidentifier())),
            'malformed observation')
    return rows


def _observe(source, cases):
    try:
        _validate(source, len(cases[0][0]))
    except (SyntaxError, ValueError, RecursionError):
        return dict(status='INVALID_SOURCE', runs=0)
    inputs = [row[0] for row in cases]
    first = _run(source, inputs)
    require(first == _run(source, inputs), 'observations disagree')
    failed = [i for i, ((_, expected), result) in enumerate(zip(cases, first, strict=True))
              if result[0] == 'integer' and result[1] != expected]
    errors = [i for i, result in enumerate(first) if result[0] != 'integer']
    return dict(status='ERROR' if errors else 'MISMATCH' if failed else 'PASS',
                runs=2, outcomes=first, failed=failed, errors=errors)


def _counterexample(cases, original, public_count):
    # Minimise within the supplied finite oracle only. Never infer missing labels.
    def rank(i):
        args = cases[i][0]
        return (sum(map(abs, args)), args)
    index = min(original['failed'], key=rank)
    args, expected = cases[index]
    return dict(group='public' if index < public_count else 'probe',
                args=args, expected=expected, observed=original['outcomes'][index][1],
                assertion=f'assert solve({", ".join(map(str, args))}) == {expected}')


def select(packet, *, trusted=False, search=True):
    """Keep public controls, prefer a verified proposal, else try a unique flip."""
    require(trusted is True and type(search) is bool, 'explicit trust and search mode required')
    require(type(packet) is dict and set(packet) == {'draft', 'proposal', 'public', 'probes'},
            'expected only draft, proposal, public and probes')
    draft, proposal = packet['draft'], packet['proposal']
    require(type(draft) is str and type(proposal) is str and
            len(proposal.encode()) <= 4096, 'invalid source packet')
    cases = _rows(packet['public'], packet['probes'])
    original = _observe(draft, cases)
    require(original['status'] in ('PASS', 'MISMATCH'), 'draft execution error')
    proposed = _observe(proposal, cases)
    record = dict(packet_id=digest(packet), search=search, original=original,
                  proposed=proposed, candidates=[], counterexample=None)

    def finish(reason, code=None):
        record.update(reason=reason, status='HOLD' if code is None else 'PUBLIC_ONLY',
                      source=code, source_sha256=None if code is None else _hash(code))
        return record

    if original['status'] == 'PASS':
        return finish('preserved', draft)
    record['counterexample'] = _counterexample(cases, original, len(packet['public']))
    if proposed['status'] == 'PASS':
        return finish('proposal', proposal)
    if not search:
        return finish('no passing proposal')
    try:
        variants = operator_variants(draft)
    except ValueError as error:
        return finish(str(error))
    passing = []
    for variant, edit in variants:
        result = _observe(variant, cases)
        record['candidates'].append(dict(edit=edit, source_sha256=_hash(variant), result=result))
        if result['status'] == 'PASS':
            passing.append(variant)
    if len(passing) != 1:
        return finish('ambiguous' if passing else 'no passing edit')
    return finish('unique public repair', passing[0])


def verify(packet, record, hidden, *, receipt_id, hidden_id, trusted=False):
    """Reconstruct the decision against its external pin before using private cases."""
    require(trusted is True, 'explicit trust required')
    require(type(record) is dict and digest(record) == receipt_id and digest(hidden) == hidden_id,
            'changed receipt or private cases')
    _rows(packet['public'], packet['probes'], hidden)
    replay = select(packet, trusted=trusted, search=record.get('search'))
    require(digest(replay) == receipt_id, 'selection did not reproduce')
    if replay['status'] == 'HOLD':
        return dict(status='HOLD', reason=replay['reason'], receipt_id=receipt_id,
                    hidden_id=hidden_id, private=dict(status='NOT_RUN'))
    result = _observe(replay['source'], hidden)
    return dict(status='PASS' if result['status'] == 'PASS' else 'HOLD',
                receipt_id=receipt_id, hidden_id=hidden_id, private=result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('packet', type=Path)
    parser.add_argument('--trusted-code', action='store_true', required=True)
    parser.add_argument('--verify', nargs=4, metavar=('RECEIPT', 'RECEIPT_ID', 'HIDDEN', 'HIDDEN_ID'))

    def read(path):
        path = Path(path)
        require(path.is_file() and path.stat().st_size <= 1 << 20, 'expected bounded JSON')
        return json.loads(path.read_bytes(), object_pairs_hook=unique_object)

    args = parser.parse_args()
    try:
        packet = read(args.packet)
        if args.verify:
            receipt, receipt_id, hidden, hidden_id = args.verify
            result = verify(packet, read(receipt), read(hidden), receipt_id=receipt_id,
                            hidden_id=hidden_id, trusted=args.trusted_code)
        else:
            result = select(packet, trusted=args.trusted_code)
        print(json.dumps(result, sort_keys=True))
    except (OSError, ValueError, TypeError, KeyError, RecursionError) as exc:
        parser.exit(2, f'guided repair held: {exc}\n')
    if result['status'] == 'HOLD':
        parser.exit(2)


if __name__ == '__main__':
    main()
