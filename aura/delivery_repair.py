"""Bounded, offline repair proposals for a two-module JSON command."""
import ast
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from . import paired_delivery, trial_sandbox
from .engineering import digest, require, unique_object


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def restore_draft(prior):
    """Restore only exact prior bytes after proven line separator corruption.

    A final with any other broken Python remains invalid. No decoding of
    arbitrary escape sequences, original string literals or rewritten tests.
    """
    require(type(prior) is dict and set(prior) == set(paired_delivery.STAGES),
            'need a complete submission')
    draft = paired_delivery.validate('draft', prior['draft'])
    paired_delivery.validate('test', prior['test'])
    final = prior['final']
    require(type(final) is dict and set(final) == {'core', 'cli', 'readme'}
            and all(type(t) is str and 0 < len(t.encode()) <= 24576 for t in final.values()),
            'invalid final submission')
    candidate, changes = final.copy(), []
    for name, old in draft.items():
        new = final[name]
        if new != old and '\n' in old and new == old.replace('\n', r'\n'):
            # A legitimate literal containing a backslash is not a repair signal.
            try:
                compile(new, name + '.py', 'exec', dont_inherit=True)
            except SyntaxError:
                candidate[name] = old
                changes.append(dict(module=name, cause='ESCAPED_LINE_BREAKS',
                                    original=_sha(new), proposed=_sha(old)))
    proposal = paired_delivery.delivery({**prior, 'final': candidate})
    return proposal, changes


def _run(files, raw):
    """One CLI probe. Nothing supplied by a worker runs on the host."""
    with TemporaryDirectory() as tmp:
        home = Path(tmp)
        inputs = {'core.py': files['core'].encode(), 'cli.py': files['cli'].encode(), 'in': raw}
        for name, data in inputs.items():
            (home / name).write_bytes(data)
        sentinel = b'previous report\0'
        target = home / 'out'
        target.write_bytes(sentinel)
        status, stdout, stderr = trial_sandbox.run(home, ['cli.py', 'in', 'out'])
        require(status not in (124, 125), 'sandbox unavailable or command timed out')
        require(not stdout and {p.name for p in home.iterdir()} == set(inputs) | {'out'},
                'unexpected command side effect')
        for name, data in inputs.items():
            path = home / name
            require(path.is_file() and not path.is_symlink() and path.stat().st_size == len(data)
                    and path.read_bytes() == data, 'input or module changed')
        require(target.is_file() and not target.is_symlink() and target.stat().st_size <= 262144,
                'unsafe output')
        after = target.read_bytes()
        if status:
            require(after == sentinel, 'failed command changed the prior report')
        if status == 0 and not stderr:
            return 'OK', json.loads(after.decode('utf-8'), object_pairs_hook=unique_object)
        if status == 2 and 'Traceback' not in stderr:
            return 'REJECTED', None
        if (status == 1 and 'RecursionError:' in stderr and 'Traceback' in stderr
                and '/json/decoder.py' in stderr):
            return 'UNCAUGHT_RECURSION', None
        raise ValueError('unexpected command failure')


def _parse_handler(source):
    """Identify the one existing ValueError handler around json.loads in main."""
    tree = ast.parse(source)
    functions = [f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name == 'main']
    require(len(functions) == 1, 'expected one main function')
    found = []
    for block in functions[0].body:
        if not isinstance(block, ast.Try):
            continue
        for handler in block.handlers:
            typ = handler.type
            names = typ.elts if isinstance(typ, ast.Tuple) else [typ]
            if not all(isinstance(n, ast.Name) for n in names):
                continue
            if 'ValueError' not in {n.id for n in names}:
                continue
            for statement in block.body:
                if (not isinstance(statement, ast.Assign) or len(statement.targets) != 1
                        or not isinstance(statement.targets[0], ast.Name)):
                    continue
                call = statement.value
                if (isinstance(call, ast.Call) and ast.unparse(call.func) == 'json.loads'
                        and len(call.args) == 1 and not call.keywords):
                    found.append(statement)
    require(len(found) == 1, 'no unique JSON parse assignment')
    stmt = found[0]
    line = stmt.lineno
    require('\r' not in source, 'unsupported line endings')
    rows = source.encode().split(b'\n')
    row = rows[line - 1]
    pad, original = row[:stmt.col_offset], row[stmt.col_offset:]
    require(line == stmt.end_lineno and pad and not pad.strip() and b'\t' not in pad
            and not row[stmt.end_col_offset:].strip(), 'ambiguous statement')
    # Leave the existing handler alone. Recursion in later business logic
    # must still be visible to the reviewer.
    rows[line - 1] = b'\n'.join((pad + b'try:', pad + b'    ' + original,
                                 pad + b'except RecursionError:',
                                 pad + b'    raise ValueError() from None'))
    updated = b'\n'.join(rows).decode()
    compile(updated, 'cli.py', 'exec', dont_inherit=True)
    return updated, line


def _probe(files, cases):
    results = {}
    for index, case in enumerate(cases):
        require(type(case) is dict and set(case) == {'input', 'output'}
                and type(case['input']) is str and len(case['input'].encode()) <= 65536
                and type(case['output']) is dict, 'invalid public example')
        state, output = _run(files, case['input'].encode())
        require(state == 'OK' and digest(output) == digest(case['output']),
                'public example mismatch')
        results['example_' + str(index)] = digest(output)
    for key, data in [('invalid_utf8', b'\xff'), ('malformed', b'{')]:
        state, _ = _run(files, data)
        require(state == 'REJECTED', 'ordinary invalid input was not rejected')
        results[key] = state
    for key, size in [('nested_json', 2048), ('deep_json', 65536)]:
        results[key] = _run(files, b'[' * size)[0]
        require(results[key] in ('REJECTED', 'UNCAUGHT_RECURSION'), 'unknown deep input outcome')
    return results


def repair_json(files, cases):
    """Propose one narrow error-handling edit and preserve every prior pass."""
    require(type(cases) is list and 1 <= len(cases) <= 8, 'provide 1..8 public success examples')
    before = _probe(files, cases)
    require(before == _probe(files, cases), 'unstable baseline')
    if before['deep_json'] == before['nested_json'] == 'REJECTED':
        return dict(files), dict(before=before, after=before, edit=None)
    source, line = _parse_handler(files['cli'])
    proposed = dict(files, cli=source)
    expected = dict(before, deep_json='REJECTED', nested_json='REJECTED')
    for _ in range(2):
        require(_probe(proposed, cases) == expected, 'repair failed or regressed')
    return proposed, dict(before=before, after=expected,
                          edit=dict(cause='UNCAUGHT_RECURSION', module='cli', line=line,
                                    original=_sha(files['cli']), proposed=_sha(source)))
