"""Bound public diagnostics by UTF-8 bytes. Never drop a failing method to fit."""
import ast
from collections import Counter

from . import feedback
from .engineering import require


def _single_line(text):
    """Escape control characters without making a measured failure disappear."""
    return text if text.isprintable() else repr(text)[1:-1]


def _tight(text):
    # Preserve punctuation and whitespace inside string literals.
    if "'" in text or '"' in text:
        return text
    return text.replace(', ', ',').replace(' != ', '!=')


def _example(body):
    """Recognise direct public calls only. Never guess which line of a loop failed."""
    nodes = ast.parse(body).body
    if len(nodes) != 1 or not isinstance(nodes[0], ast.Expr):
        return ''
    check = nodes[0].value
    if not isinstance(check, ast.Call):
        return ''
    method = ast.unparse(check.func)
    if method == 'self.assertRaises' and len(check.args) >= 2:
        call = ast.Call(func=check.args[1], args=check.args[2:], keywords=check.keywords)
    elif method.startswith('self.assert') and check.args and isinstance(check.args[0], ast.Call):
        call = check.args[0]
    else:
        return ''
    return _tight(ast.unparse(call))


def _symptom(note):
    kind, detail = note['kind'], _single_line(note['detail'].strip())
    require(kind.isidentifier(), 'invalid observation')
    if kind != 'AssertionError' or not detail:
        return kind, (kind + ' ' + detail).strip()
    if ' not raised by ' in detail:
        error = detail.split(' not raised by ')[0]
        if error.isidentifier():
            return 'no ' + error, 'no ' + error
    detail = detail.removeprefix('Lists differ: ').removeprefix('Tuples differ: ').strip()
    return ('mismatch' if ' != ' in detail else kind), _tight(detail) or kind


def render(job, prior, evidence, max_bytes, *, minimum_only=False):
    """One line per failed public method, with an explicit count for grouped events."""
    require(type(max_bytes) is int and max_bytes > 0, 'positive byte allowance required')
    feedback.failures(job, prior, evidence)  # Check counts, identities, status and both digests.
    cases = feedback._examples(job['public'])
    groups = {}
    for note in evidence['observations']:
        key = note['test'].split(' ')[0]
        groups.setdefault(key, []).append(note)
    names = Counter(key.split('.')[-1] for key in cases)
    lines, upgrades = [], []
    for key, notes in sorted(groups.items()):
        short = key.split('.')[-1]
        name = short if names[short] == 1 else key
        count = len(notes)
        first = name if count == 1 else f'{name} [1/{count} shown]'
        examples = []
        for note in notes:
            context = _single_line(note['test'][len(key):])
            kind, detail = _symptom(note)
            if not examples:
                symptom = kind
            examples.append((context + ' ' + detail).strip())
        call = _example(cases[key])
        lines.append(first + ' ' + symptom)
        upgrades.append((first + ' ' + examples[0],
                         name + ' ' + ' | '.join(examples),
                         name + ' ' + (call + ' ' if call else '') + ' | '.join(examples)))

    if minimum_only:
        return '\n'.join(min([line,*choices],key=lambda s:len(s.encode()))
                         for line,choices in zip(lines,upgrades))
    # Reserve every method first, then prefer measured differences to optional call syntax.
    spare = max_bytes - len('\n'.join(lines).encode())
    for tier in zip(*upgrades):
        costs = [len(line.encode()) - len(old.encode()) for line, old in zip(tier, lines)]
        for i in sorted(range(len(lines)), key=costs.__getitem__):
            if costs[i] <= 0 or costs[i] <= spare:
                lines[i] = tier[i]
                spare -= costs[i]
    require(spare >= 0, 'insufficient room for all public failures')
    return '\n'.join(lines)
