"""Opt-in one-edit repair for trusted, three-stage integer pipelines.

Public cases specify (input, first, second, final). Static predictions are
committed before measuring the original. Only the ordinary repair session
can run a proposed tree. A passing candidate still needs independent review.
"""
import ast
import io
import keyword
import operator
import os
from pathlib import Path
import tokenize

from .engineering import check_sources, digest, require
from .repair_session import RepairSession
from .review_store import encode, lease
from .verified_findings import PracticeJob


_BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
           ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.BitAnd: operator.and_,
           ast.BitOr: operator.or_, ast.BitXor: operator.xor, ast.LShift: operator.lshift,
           ast.RShift: operator.rshift}
_FAMILIES = (('+', '-', '*', '//', '%'), ('&', '|', '^'), ('<<', '>>'))


def _integer(value):
    require(type(value) is int and value.bit_length() <= 128, 'expected bounded integer')
    return value


def _expression(name, source):
    """Accept a single pure return expression. Never eval the submitted source."""
    require(len(source) <= 4096 and source.isascii(), 'unsupported source')
    raw = source.encode('ascii')
    encoding, _ = tokenize.detect_encoding(io.BytesIO(raw).readline)
    require(encoding == 'utf-8' and '\r' not in source.replace('\r\n', ''), 'unsupported encoding')
    tree = ast.parse(raw)
    compile(tree, name + '.py', 'exec', dont_inherit=True)
    require(len(tree.body) == 1 and isinstance(tree.body[0], ast.FunctionDef), 'one function')
    fn = tree.body[0]
    args = fn.args
    require(fn.name == name and not (fn.decorator_list or fn.returns or getattr(fn, 'type_params', []))
            and len(args.args) == 1 and not args.args[0].annotation
            and not (args.posonlyargs or args.vararg or args.kwarg or args.kwonlyargs or args.defaults)
            and len(fn.body) == 1 and isinstance(fn.body[0], ast.Return)
            and sum(1 for _ in ast.walk(fn)) <= 80, 'unsupported function')
    return fn.body[0].value, args.args[0].arg


def _predict(expr, value):
    node, arg = expr

    def read(term):
        if isinstance(term, ast.Name) and term.id == arg:
            return value
        if isinstance(term, ast.Constant):
            return _integer(term.value)
        if isinstance(term, ast.UnaryOp) and isinstance(term.op, (ast.USub, ast.UAdd)):
            n = read(term.operand)
            return -n if isinstance(term.op, ast.USub) else n
        require(isinstance(term, ast.BinOp) and type(term.op) in _BINARY, 'unsupported operation')
        left, right = read(term.left), read(term.right)
        if isinstance(term.op, (ast.LShift, ast.RShift)):
            require(0 <= right <= 127, 'unsupported shift')
        return _integer(_BINARY[type(term.op)](left, right))

    return read(node)


def _edits(source):
    """Keep every byte outside the selected token, including formatting and comments."""
    lines = io.StringIO(source).readlines()
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        text = token.string
        if token.type == tokenize.NUMBER:
            n = int(text, 0)
            options = [str(n + d) for d in (-1, 1) if n + d >= 0]
        else:
            options = next((group for group in _FAMILIES if text in group), ())
        line, start = token.start
        for new in options:
            if new == text:
                continue
            offset = sum(map(len, lines[:line - 1])) + start
            require(source[offset:offset + len(text)] == text, 'token offset changed')
            yield (dict(line=line, column=start, old=text, new=new),
                   source[:offset] + new + source[offset + len(text):])


def _search(name, source, examples):
    """Count symbolic alternatives separately from executable submissions."""
    checked = 0
    matches = []
    for change, draft in _edits(source):
        checked += 1
        try:
            expr = _expression(name, draft)
            if all(_predict(expr, x) == y for x, y in examples):
                matches.append((change, draft))
        except (ValueError, ArithmeticError, SyntaxError):
            continue
    return checked, matches


def _forecast(stages, files, cases):
    expressions = [_expression(name, files[name + '.py']) for name in stages]
    predictions = []
    for row in cases:
        isolated, chain = [], []
        actual = row[0]
        for i, expr in enumerate(expressions):
            isolated.append(_predict(expr, row[i]))
            actual = _predict(expr, actual)
            chain.append(actual)
        predictions.append(dict(isolated=isolated, chain=chain))
    return predictions


def _suite(stages, cases):
    """Python executes each real module on contractual inputs and in sequence."""
    lines = ['import unittest']
    for i, name in enumerate(stages):
        lines.append(f'from {name} import {name} as stage{i}')
    lines.extend(['class Contract(unittest.TestCase):',
                  '    def verify(self, got, expected):',
                  '        if type(got) is not int: raise TypeError("integer required")',
                  '        if got != expected: self.fail(str(got))'])
    checks = {}
    components = {name + '.py': [] for name in stages}
    for j, row in enumerate(cases):
        chain = repr(row[0])
        for i, name in enumerate(stages):
            chain = f'stage{i}({chain})'
            for kind, call in [('isolated', f'stage{i}({row[i]})'), ('chain', chain)]:
                method = f'test_{kind}_{j}_{i}'
                key = 'test_flow.Contract.' + method
                checks[key] = (kind, j, i)
                if kind == 'isolated':
                    components[name + '.py'].append(key)
                lines.append(f'    def {method}(self): self.verify({call}, {row[i+1]})')
    return {'test_flow.py': '\n'.join(lines) + '\n'}, checks, components


def _confirmed(public, predictions, cases, checks):
    expected = {k: str(predictions[j][kind][i]) for k, (kind, j, i) in checks.items()
                if predictions[j][kind][i] != cases[j][i + 1]}
    seen = {item['test']: item['detail'] for item in public['observations']
            if item['kind'] == 'AssertionError'}
    return seen == expected and set(expected) == set(public['failed_ids'])


def run(home, *, name, requirement, files, stages, cases):
    """Create or recover a local practice run. Reuse exactly the original inputs."""
    home = Path(home)
    files = dict(files)
    check_sources(files)
    stages = tuple(stages)
    cases = tuple(tuple(row) for row in cases)
    require(len(stages) == 3 and len(set(stages)) == 3 and
            all(n.isidentifier() and not keyword.iskeyword(n) for n in stages) and
            set(files) == {n + '.py' for n in stages}, 'expected three distinct stages')
    require(1 <= len(cases) <= 64 and len({r[0] for r in cases if len(r) == 4}) == len(cases)
            and all(_integer(x) == x for row in cases for x in row), 'invalid public cases')
    require(all(type(s) is str and s.strip() == s and s for s in (name, requirement)), 'invalid job')
    result = dict(source=digest(files), attempts=0, target=None, searched=0, matches=0,
                  files=files, status='UNSUPPORTED')
    try:
        predictions = _forecast(stages, files, cases)
    except (SyntaxError, ValueError, ArithmeticError, RecursionError):
        require(not home.exists(), 'changed or unsupported project')
        return result
    suspects = [stages[i] + '.py' for i in range(3)
                if any(p['isolated'][i] != row[i + 1] for p, row in zip(predictions, cases))]
    tests, checks, locks = _suite(stages, cases)
    plan = dict(name=name, requirement=requirement, stages=stages, cases=cases,
                source=result['source'], suite=digest(tests), predictions=predictions, suspects=suspects,
                policy=digest(Path(__file__).read_text(encoding='utf-8')))
    result.update(predictions=predictions, plan=digest(plan), checks=len(checks))
    if not any(p['chain'][-1] != r[-1] for p, r in zip(predictions, cases)):
        require(not home.exists(), 'changed project has no final witness')
        return dict(result, status='NO_FINAL_WITNESS')
    try:
        home.mkdir(mode=0o700)
        new = True
    except FileExistsError:
        new = False
    with lease(home, 'diagnose') as owner:
        require(owner, 'diagnosis in progress')
        path = home / 'prediction.json'
        if new:
            with path.open('x', encoding='utf-8') as out:
                out.write(encode(plan))
                out.flush()
                os.fsync(out.fileno())
        require(path.is_file() and path.read_text(encoding='utf-8') == encode(plan),
                'changed prediction or project')
        job = PracticeJob(name, requirement + '\nPlan ' + result['plan'], files, tests,
                          tuple(checks), 'integer-repair', 'public-runner')
        session = RepairSession(home / 'journal', job, components=locks)
        # A missing journal after baseline reservation may contain a spent
        # attempt. Never initialise it again, even if the source still matches.
        marker = home / 'baseline.started'
        if marker.exists():
            require((session.home / 'repair.sqlite3').is_file(), 'incomplete journal, hold for review')
            state = session.current()
        else:
            require(not session.home.exists(), 'missing reservation, hold for review')
            marker.touch(exist_ok=False)
            state = session.start()
        original = state['history'][0]['public']
        result.update(baseline=digest(original), failed=original['failed_ids'])
        if not _confirmed(original, predictions, cases, checks):
            return dict(result, status='PREDICTION_MISMATCH')
        # A propagated symptom alone never assigns blame. Each component is
        # checked on the correct upstream input, even when the chain diverges.
        targets = [i for i, stage in enumerate(stages)
                   if set(locks[stage + '.py']).intersection(original['failed_ids'])]
        require(suspects == [stages[i] + '.py' for i in targets], 'target prediction mismatch')
        if len(targets) != 1:
            return dict(result, status='AMBIGUOUS_STAGE')
        i, = targets
        stage = stages[i]
        target = stage + '.py'
        examples = [(row[i], row[i + 1]) for row in cases]
        witness = next(j for j, p in enumerate(predictions)
                       if p['isolated'][i] != cases[j][i + 1])
        result.update(target=target, witness=dict(row=witness, input=cases[witness][i],
                      observed=predictions[witness]['isolated'][i], expected=cases[witness][i + 1]))
        count, matches = _search(stage, files[target], examples)
        result.update(searched=count, matches=len(matches))
        if len(matches) != 1:
            return dict(result, status='AMBIGUOUS_EDIT' if matches else 'NO_EDIT')
        edit, replacement = matches[0]
        candidate = {**files, target: replacement}
        ticket = digest([result['plan'], result['baseline'], edit, digest(candidate)])
        if len(state['history']) == 1:
            state = session.attempt(ticket, result['source'], candidate)
        last = state['history'][-1]
        require(last['ticket'] == ticket and last['base'] == result['source'] and
                last['changed'] == [target] and state['remaining'] == 0, 'unexpected repair history')
        result.update(attempts=1, edit=edit, ticket=ticket, outcome=last['outcome'],
                      evidence=digest(last), candidate=digest(candidate))
        if (last['outcome'] != 'PUBLIC_PASS' or state['next_action'] != 'INDEPENDENT_REVIEW'
                or state['files'] != candidate):
            return dict(result, status='HOLD')
        return dict(result, status='AWAITING_REVIEW', files=candidate)
