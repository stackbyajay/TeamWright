"""Propose one reproducible operator fix from trusted, named public checks."""
import ast
from bisect import bisect_left
import hashlib
import io
import tokenize
from typing import Callable

from .engineering import check_sources, require


_FLIPS = {
    ast.Lt: ('<', '<='), ast.LtE: ('<=', '<'),
    ast.Gt: ('>', '>='), ast.GtE: ('>=', '>'),
    ast.Eq: ('==', '!='), ast.NotEq: ('!=', '=='),
    ast.Add: ('+', '-'), ast.Sub: ('-', '+'),
}


def _edits(source, budget):
    # Match tokens only between the operands of an actual binary operation.
    # AST offsets count UTF-8 bytes. Token offsets count Unicode characters.
    positions = []
    tokens = []
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type == tokenize.OP:
            line, column = token.start
            positions.append((line, len(token.line[:column].encode())))
            tokens.append(token)
    starts = [0] + [i + 1 for i, char in enumerate(source) if char == '\n']
    edits = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.BinOp):
            steps = [(node.left, node.op, node.right)]
        elif isinstance(node, ast.Compare):
            steps = zip([node.left, *node.comparators], node.ops, node.comparators)
        else:
            continue
        for left, op, right in steps:
            if type(op) not in _FLIPS:
                continue
            # A mutated __main__ guard can dispatch a command during import.
            if isinstance(node, ast.Compare) and any(
                    isinstance(part, ast.Name) and part.id == '__name__'
                    for part in (left, right)):
                continue
            old, new = _FLIPS[type(op)]
            start = bisect_left(positions, (left.end_lineno, left.end_col_offset))
            end = bisect_left(positions, (right.lineno, right.col_offset))
            matches = [token for token in tokens[start:end] if token.string == old]
            require(len(matches) == 1, 'cannot locate a unique operator token')
            line, column = matches[0].start
            offset = starts[line - 1] + column
            require(source.startswith(old, offset), 'operator location mismatch')
            edits.append((offset, dict(line=line, column=column + 1, old=old, new=new)))
            require(len(edits) <= budget, 'candidate budget cannot cover all edits')
    require(edits, 'no supported operator edits')
    return sorted(edits, key=lambda item: item[0])


def _sha(source):
    return hashlib.sha256(source.encode()).hexdigest()


def repair(source: str, evaluate: Callable[[str], dict[str, bool]], *,
           max_candidates: int = 16) -> tuple[str, dict]:
    """Search single comparison and addition/subtraction flips or abstain.

    Direct comparisons against __name__ are excluded to preserve import guards.
    The caller controls isolation, timeouts and which public checks are run.
    Probe errors must raise, never masquerade as ordinary assertion failures.
    Each distinct source is probed twice. The result still needs independent
    verification, since uniqueness applies only to this small search space.
    """
    check_sources({'draft.py': source})
    require(type(max_candidates) is int and max_candidates > 0, 'invalid candidate budget')
    edits = _edits(source, max_candidates)

    def probe(code):
        compile(code, 'draft.py', 'exec')
        results = evaluate(code)
        require(type(results) is dict and results and
                all(type(k) is str and k.strip() and type(v) is bool
                    for k, v in results.items()), 'invalid public outcomes')
        return results.copy()

    def repeat(code):
        first = probe(code)
        require(first == probe(code), 'inconsistent public outcomes')
        return first

    before = repeat(source)
    fixed = sorted(name for name, ok in before.items() if not ok)
    require(fixed, 'no failing public cases')
    candidates = []
    winner = None
    for offset, edit in edits:
        variant = source[:offset] + edit['new'] + source[offset + len(edit['old']):]
        results = repeat(variant)
        require(results.keys() == before.keys(), 'changed public case inventory')
        failed = sorted(name for name, ok in results.items() if not ok)
        candidates.append(dict(edit=edit, failed=failed, sha256=_sha(variant)))
        if not failed:
            require(winner is None, 'ambiguous repair')
            winner = variant, edit, results
    require(winner is not None, 'no single edit passes all public cases')
    patched, edit, after = winner
    evidence = dict(before=before, after=after, edit=edit, fixed=fixed,
                    preserved=sorted(name for name, ok in before.items() if ok),
                    candidates=candidates, evaluations=2 * (1 + len(candidates)),
                    before_sha256=_sha(source), after_sha256=_sha(patched))
    return patched, evidence


def operator_variants(source, limit=16):
    """Enumerate the complete bounded flip set without evaluating any code."""
    check_sources({'draft.py': source})
    require(type(limit) is int and 1 <= limit <= 16, 'invalid candidate budget')
    edits = _edits(source, limit)
    return [(source[:pos] + edit['new'] + source[pos + len(edit['old']):], edit)
            for pos, edit in edits]
