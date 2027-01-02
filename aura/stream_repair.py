"""Trusted offline stream repair. Infer a single edit from end observations only."""
import ast
from dataclasses import replace
import io
import keyword
import os
from pathlib import Path
import re
import sys
import tokenize

from . import stage_repair as arithmetic
from .change import _structure
from .engineering import check_sources, digest, require
from .repair_session import RepairSession
from .review_store import encode, lease
from .verified_findings import PracticeJob, PracticeReview


def _parse(name, text, arity):
    require(text.isascii() and len(text) <= 4096 and '\r' not in text.replace('\r\n', ''),
            'unsupported source')
    raw = text.encode('ascii')
    require(tokenize.detect_encoding(io.BytesIO(raw).readline)[0] == 'utf-8', 'unsupported encoding')
    tree = ast.parse(raw)
    compile(tree, name, 'exec', dont_inherit=True)
    require(len(tree.body) == 1 and isinstance(tree.body[0], ast.FunctionDef), 'one function')
    fn = tree.body[0]
    args = fn.args
    require(fn.name == name and not (fn.decorator_list or fn.returns or getattr(fn, 'type_params', []))
            and len(args.args) == arity and not any(a.annotation for a in args.args)
            and not (args.posonlyargs or args.vararg or args.kwarg or args.kwonlyargs or args.defaults)
            and len(fn.body) == 1 and isinstance(fn.body[0], ast.Return)
            and sum(1 for _ in ast.walk(fn)) <= 80, 'unsupported function')
    return fn.body[0].value, [a.arg for a in args.args]


def _evaluate(formula, *values):
    """Bound all arithmetic, including shifts, before considering a patch."""
    expr, names = formula
    def read(node):
        if isinstance(node, ast.Name) and node.id in names:
            return values[names.index(node.id)]
        if isinstance(node, ast.Constant):
            return arithmetic._integer(node.value)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            v = read(node.operand)
            return -v if isinstance(node.op, ast.USub) else v
        require(isinstance(node, ast.BinOp) and type(node.op) in arithmetic._BINARY, 'unsupported')
        left, right = read(node.left), read(node.right)
        if isinstance(node.op, (ast.LShift, ast.RShift)):
            require(0 <= right <= 127, 'unbounded shift')
        return arithmetic._integer(arithmetic._BINARY[type(node.op)](left, right))
    return read(expr)


def _trace(program, cases):
    rows = []
    for initial, events, _ in cases:
        state = initial
        for event in events:
            state = _evaluate(program[0], state, event)
            middle = _evaluate(program[1], state)
            rows.append([state, middle, _evaluate(program[2], middle)])
    return rows


def _edits(text, formula, limits):
    yield from arithmetic._edits(text)
    expr, names = formula
    lines = io.StringIO(text).readlines()
    for limit in limits:
        for role in [None, *names]:
            nodes = [expr] if role is None else [
                n for n in ast.walk(expr) if isinstance(n, ast.Name) and n.id == role]
            if not nodes:
                continue
            draft = text
            for node in sorted(nodes, key=lambda n: (n.lineno, n.col_offset), reverse=True):
                start = sum(map(len, lines[:node.lineno - 1])) + node.col_offset
                end = sum(map(len, lines[:node.end_lineno - 1])) + node.end_col_offset
                draft = draft[:start] + f'(({text[start:end]}) % {limit})' + draft[end:]
            yield dict(wrap=role or 'return', modulus=limit), draft


_INVALID = (SyntaxError, ValueError, ArithmeticError, RecursionError)


def _infer(project):
    stages, cases, files = (project[k] for k in ('stages', 'cases', 'files'))
    program = [_parse(s, files[s + '.py'], 2 if i == 0 else 1) for i, s in enumerate(stages)]
    actual = _trace(program, cases)
    wanted = [y for _, _, outputs in cases for y in outputs]
    if [r[-1] for r in actual] == wanted:
        return dict(status='NO_FAILURE'), None
    # Decimal quantities are possibilities, never trusted labels for a particular stage.
    limits = sorted({int(n) for n in re.findall(r'\b[1-9][0-9]{0,9}\b', project['requirement'])
                     if int(n) > 1})
    require(len(limits) <= 16, 'too many quantities')
    matches = []
    searched = 0
    for i, stage in enumerate(stages):
        key = stage + '.py'
        seen = {ast.dump(program[i][0])}
        for edit, draft in _edits(files[key], program[i], limits):
            try:
                parsed = _parse(stage, draft, len(program[i][1]))
                signature = ast.dump(parsed[0])
                if signature in seen:
                    continue
                seen.add(signature)
                searched += 1
                forecast = _trace(program[:i] + [parsed] + program[i+1:], cases)
            except _INVALID:
                continue
            if [r[-1] for r in forecast] == wanted:
                matches.append((key, edit, draft, forecast))
    info = dict(searched=searched, matches=len(matches), original_trace=actual,
                first_output_error=next(j for j, row in enumerate(actual) if row[-1] != wanted[j]))
    if len(matches) != 1:
        info.update(status='AMBIGUOUS' if matches else 'NO_MATCH',
                    alternatives=[dict(file=k, edit=e) for k, e, _, _ in matches])
        # A public output can hide different internal states. Identify the first
        # observation that could distinguish surviving explanations, if one exists.
        for pos in range(len(actual)):
            for i in (0, 1):
                values = sorted({m[3][pos][i] for m in matches})
                if len(values) > 1:
                    info['distinguish'] = dict(index=pos, stage=stages[i], values=values)
                    return info, None
        return info, None
    key, edit, draft, inferred = matches[0]
    first = next(j for j, (x, y) in enumerate(zip(actual, inferred)) if x != y)
    result = dict(info, status='PREDICTED', target=key, edit=edit,
                  first_divergence=first, inferred_trace=inferred)
    return result, {**files, key: draft}


def _suite(project, diagnosis):
    """Final output checks plus a separate consistency check for each predicted trace."""
    cases = project['cases']
    a, b, c = project['stages']
    initial = digest(diagnosis['original_trace'])
    revised = digest(diagnosis.get('inferred_trace', []))
    lines = [f'''import hashlib, json, unittest
from {a} import {a} as update
from {b} import {b} as middle
from {c} import {c} as finish

class Stream(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trace = []
        cls.expected = []
        for state, events, outputs in {cases!r}:
            cls.expected.extend(outputs)
            for event in events:
                state = update(state, event)
                y = middle(state)
                z = finish(y)
                if any(type(v) is not int for v in (state, y, z)):
                    raise TypeError("expected exact integer stages")
                cls.trace.append([state, y, z])

    def test_prediction(self):
        passed = [r[-1] for r in self.trace] == self.expected
        raw = json.dumps(self.trace, separators=(',', ':')).encode()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), '{revised}' if passed else '{initial}')
''']
    keys = ['test_stream.Stream.test_prediction']
    for j in range(len(diagnosis['original_trace'])):
        lines.append(f'    def test_event_{j}(self): self.assertEqual(self.trace[{j}][-1], self.expected[{j}])')
        keys.append(f'test_stream.Stream.test_event_{j}')
    return {'test_stream.py': '\n'.join(lines) + '\n'}, tuple(keys)


def _project(name, requirement, files, stages, cases):
    check_sources(files)
    require(all(type(v) is str and v.strip() == v and v for v in (name, requirement)), 'bad labels')
    require(type(stages) in (list, tuple) and type(cases) in (list, tuple)
            and all(type(row) in (list, tuple) and len(row) == 3
                    and all(type(xs) in (list, tuple) for xs in row[1:]) for row in cases),
            'ordered sequences required')
    require(len(stages) == len(files) == 3 and all(type(n) is str for n in stages) and {n + '.py' for n in stages} == files.keys()
            and all(n.isidentifier() and not keyword.iskeyword(n)
                    and n not in sys.stdlib_module_names and n != 'test_stream' for n in stages),
            'invalid stages')
    rows = []
    for initial, events, outputs in cases:
        require(0 < len(events) == len(outputs) <= 256, 'one final value per event')
        rows.append((arithmetic._integer(initial), tuple(map(arithmetic._integer, events)),
                     tuple(map(arithmetic._integer, outputs))))
    require(0 < sum(len(x) for _, x, _ in rows) <= 256, 'expected 1 to 256 events')
    require(len({(s, e) for s, e, _ in rows}) == len(rows), 'repeated input')
    return dict(name=name, requirement=requirement, stages=tuple(stages), files=dict(files), cases=rows)


def _session(home, project, diagnosis, candidate, *, create):
    tests, ids = _suite(project, diagnosis)
    policy = digest([Path(module).read_bytes().hex() for module in (__file__, arithmetic.__file__)])
    plan = dict(project=digest(project), policy=policy, tests=digest(tests),
                diagnosis=diagnosis, candidate=digest(candidate))
    path = home / 'forecast.json'
    if create:
        with path.open('x', encoding='utf-8') as fp:
            fp.write(encode(plan))
            fp.flush()
            os.fsync(fp.fileno())
    require(path.is_file() and path.read_text(encoding='utf-8') == encode(plan), 'forecast drift')
    job = PracticeJob(project['name'], project['requirement'] + '\nPlan ' + digest(plan),
                      project['files'], tests, ids, 'stream-repair', 'stream-runner')
    return RepairSession(home / 'journal', job, components={}), digest(plan)


def _process(home, project, *, readonly):
    result = dict(source=digest(project['files']), files=project['files'], attempts=0)
    try:
        finding, candidate = _infer(project)
    except _INVALID:
        finding, candidate = dict(status='UNSUPPORTED'), None
    if finding['status'] in ('NO_FAILURE', 'UNSUPPORTED'):
        require(not home.exists() and not readonly, 'incompatible project')
        return dict(result, **finding)
    if readonly:
        require(home.is_dir(), 'missing public run')
    try:
        home.mkdir(mode=0o700)
        create = True
    except FileExistsError:
        create = False
    with lease(home, 'stream') as acquired:
        require(acquired, 'stream run is busy')
        session, seal = _session(home, project, finding, candidate, create=create)
        marker = home / 'started'
        if marker.exists():
            require((session.home / 'repair.sqlite3').is_file(), 'incomplete journal')
            state = session.current()
        else:
            require(not readonly and not session.home.exists(), 'incomplete reservation')
            marker.touch(exist_ok=False)
            state = session.start()
        result.update(finding, plan=seal)
        history = state['history']
        baseline = history[0]['public']
        result.update(baseline=digest(baseline), attempts=len(history) - 1)
        if 'test_stream.Stream.test_prediction' in baseline['failed_ids']:
            return dict(result, status='PREDICTION_MISMATCH')
        if candidate is None:
            require(len(history) == 1, 'unexpected submission')
            return result
        ticket = digest([seal, result['baseline']])
        if len(history) == 1:
            if readonly:
                return dict(result, status='HOLD')
            state = session.attempt(ticket, result['source'], candidate)
        last = state['history'][-1]
        require(last['ticket'] == ticket and last['base'] == result['source']
                and last['changed'] == [finding['target']] and state['remaining'] == 0,
                'unexpected attempt')
        result.update(attempts=1, outcome=last['outcome'], evidence=digest(last), ticket=ticket)
        if (state['next_action'] != 'INDEPENDENT_REVIEW' or last['outcome'] != 'PUBLIC_PASS'
                or state['files'] != candidate):
            return dict(result, status='HOLD')
        return dict(result, files=candidate, candidate=digest(candidate), status='AWAITING_REVIEW')


def run(home, **project):
    """Recover a sealed practice session or submit at most one unique proposal."""
    return _process(Path(home), _project(**project), readonly=False)


def review(home, project, *, tests, inventory, reviewer):
    """Independent operator supplies separately authored tests. Never submit from review."""
    frozen = _project(**project)
    public = _process(Path(home), frozen, readonly=True)
    held = dict(status='HOLD', files=frozen['files'], source=public['source'])
    if public['status'] != 'AWAITING_REVIEW':
        return held
    require(type(reviewer) is str and reviewer.strip().casefold() not in
            ('', 'stream-repair', 'stream-runner'), 'independent reviewer required')
    suite, ids = _suite(frozen, public)
    check_sources(tests)
    inventory = tuple(inventory)
    known = _structure('test_stream.py', suite['test_stream.py'])
    require(not tests.keys() & suite.keys() and not set(ids).intersection(inventory)
            and all(_structure(k, text) != known for k, text in tests.items()),
            'public checks cannot serve as independent review')
    original = PracticeJob(frozen['name'], public['plan'], frozen['files'], tests,
                           inventory, 'stream-repair', reviewer)
    # Reserve the first reviewer and suite before any private checks. A
    # crash or veto cannot be turned into a pass by retrying different cases.
    plan = digest([public['ticket'], public['evidence'], tests, inventory, reviewer])
    home = Path(home)
    with lease(home, 'independent') as acquired:
        require(acquired, 'review in progress')
        reserved, passed = home / 'review.plan', home / 'review.pass'
        if reserved.exists():
            require(reserved.read_text() == plan, 'changed review plan')
            if not passed.exists():
                return held
            evidence, seal = passed.read_text().split()
            require(seal == digest([plan, evidence]), 'damaged review evidence')
        else:
            require(not passed.exists(), 'missing review plan')
            with reserved.open('x') as out:
                out.write(plan)
                out.flush()
                os.fsync(out.fileno())
            gate = PracticeReview(sharing=False, budget=3)
            proposed = replace(original, files=public['files'])
            try:
                before = gate.observe(original, 'triage')
                first = gate.observe(proposed, 'integration')
                second = gate.observe(proposed, 'audit')
            except (OSError, ValueError, KeyError, TypeError):
                return held
            if not before.failed or first.failed or first != second:
                return held
            require(digest(proposed.files) == public['candidate'], 'changed candidate')
            evidence = digest([public['evidence'], before.evidence, first.evidence, second.evidence])
            with passed.open('x') as out:
                out.write(evidence + ' ' + digest([plan, evidence]))
                out.flush()
                os.fsync(out.fileno())
        return dict(status='AWAITING_HUMAN_REVIEW', source=public['candidate'],
                    files=public['files'], evidence=evidence)
