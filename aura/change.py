"""Static Python source comparison for the repair workflow. Never run a proposal."""
import ast

from .engineering import check_sources


_KINDS = ('IDENTICAL', 'COSMETIC', 'CHANGED', 'INVALID')
_SCOPES = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)


def _structure(name, text):
    # Match the UTF-8 files written by run_suite, including Python encoding cookies.
    tree = ast.parse(text.encode('utf-8'), filename=name)
    # Parsing alone accepts a module-level return and other invalid constructs.
    compile(tree, name, 'exec', dont_inherit=True)
    for node in ast.walk(tree):
        if isinstance(node, _SCOPES) and ast.get_docstring(node, clean=False) is not None:
            del node.body[0]
        elif isinstance(node, ast.Constant) and node.kind == 'u':
            node.kind = None
    return ast.dump(tree, include_attributes=False)


def _classify(name, before, after):
    try:
        left = _structure(name, before)
        if before == after:
            return 'IDENTICAL'
        right = _structure(name, after)
    except (SyntaxError, ValueError, OverflowError, RecursionError):
        return 'INVALID'
    return 'COSMETIC' if left == right else 'CHANGED'


def compare_sources(before: dict[str, str], after: dict[str, str]) -> dict:
    """Classify a fixed set of AURA Python modules, ordered by filename.

    INVALID overrides CHANGED, which overrides COSMETIC, then IDENTICAL.
    COSMETIC means the syntax trees match after ignoring source locations,
    comments, docstrings and Unicode string prefixes. This is a heuristic.
    Code can observe its own documentation and source positions, and even a
    CHANGED tree may behave exactly as before. Verification still decides.
    """
    if not isinstance(before, dict) or not isinstance(after, dict):
        return {'kind': 'INVALID', 'files': {}}
    names = before.keys() | after.keys()
    if not all(isinstance(k, str) for k in names):
        return {'kind': 'INVALID', 'files': {}}
    try:
        check_sources(before)
        check_sources(after)
    except ValueError:
        return {'kind': 'INVALID', 'files': dict.fromkeys(sorted(names), 'INVALID')}
    files = {name: _classify(name, before[name], after[name])
             if name in before and name in after else 'INVALID'
             for name in sorted(names)}
    return {'kind': max(files.values(), key=_KINDS.index), 'files': files}
