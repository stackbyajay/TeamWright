"""Extract complete functions and choose a reproducible four-part assembly."""
import ast
import keyword
import unicodedata

from .engineering import MAX_BYTES, require


SLOTS = 'ABCD'
_TYPES = {'int', 'float', 'str', 'bytes', 'bytearray', 'bool', 'tuple', 'list',
          'dict', 'set', 'frozenset', 'object', 'complex', 'memoryview'}


def _name(value):
    return (type(value) is str and value.isidentifier() and not value.startswith('_')
            and not keyword.iskeyword(value) and unicodedata.normalize('NFKC', value) == value)


def _signature(node):
    # Defaults and annotations may execute when importing an assembled module.
    require(not node.decorator_list and not getattr(node, 'type_params', ()),
            'need ordinary functions without decorators or type parameters')
    args = node.args
    for default in [*args.defaults, *args.kw_defaults]:
        if default is not None:
            require(not any(isinstance(n, ast.Call) for n in ast.walk(default)),
                    'calls in default arguments are not allowed')
            ast.literal_eval(default)
    params = [*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg]
    annotations = [a.annotation for a in params if a is not None] + [node.returns]
    for annotation in annotations:
        if annotation is None:
            continue
        for n in ast.walk(annotation):
            require(isinstance(n, (ast.Constant, ast.Tuple, ast.Subscript, ast.Load,
                                   ast.BinOp, ast.BitOr)) or
                    (isinstance(n, ast.Name) and n.id in _TYPES),
                    'use built-in or quoted annotations')


def _definitions(source):
    require(type(source) is str and source.strip() and len(source.encode()) <= MAX_BYTES,
            'invalid source')
    try:
        tree = ast.parse(source)
        require(tree.body, 'empty submission')
        result = {}
        for node in tree.body:
            require(isinstance(node, ast.FunctionDef) and _name(node.name)
                    and node.name not in result, 'expected unique public functions')
            _signature(node)
            # AST columns are byte offsets. Slicing Python strings by them can
            # attach a comment or truncate the last statement after Unicode.
            result[node.name] = ast.get_source_segment(source, node)
        # Catch duplicate parameters and invalid control flow without invoking it.
        compile(tree, '<candidate>', 'exec', dont_inherit=True)
        return result
    except (SyntaxError, TypeError, ValueError, RecursionError, OverflowError):
        raise ValueError('invalid function submission') from None


def parts(source, names, slots=SLOTS):
    """Map only the assigned top-level definitions to their contract slots."""
    require(type(names) is list and len(names) == 4 and all(map(_name, names))
            and len(set(names)) == 4, 'need four distinct public names')
    require(type(slots) is str and slots and set(slots) <= set(SLOTS)
            and len(set(slots)) == len(slots), 'invalid assignment')
    contract = dict(zip(SLOTS, names, strict=True))
    functions = _definitions(source)
    require(functions.keys() == {contract[s] for s in slots}, 'wrong assignment coverage')
    return {s: functions[contract[s]] for s in slots}


def combine(parts_by_slot):
    """Join one whole function per slot in contract order, regardless of arrival."""
    require(type(parts_by_slot) is dict and parts_by_slot.keys() == set(SLOTS),
            'need exactly four slots')
    blocks = []
    for slot in SLOTS:
        functions = _definitions(parts_by_slot[slot])
        require(len(functions) == 1, 'each slot must contain one function')
        blocks.extend(functions.values())
    source = '\n\n\n'.join(blocks) + '\n'
    _definitions(source)
    return source


def choose(public, votes):
    """Select by public passes, then votes, then a predeclared alternating tie rule."""
    require(type(public) is dict and public.keys() == {'x', 'y'}
            and all(type(row) is dict and row.keys() == set(SLOTS) for row in public.values()),
            'expected two complete public results')
    require(type(votes) is list and len(votes) == 2
            and all(type(row) is dict and row.keys() == set(SLOTS)
                    and all(type(v) is str and v in ('x', 'y', 'tie') for v in row.values())
                    for row in votes), 'expected two complete ballots')
    owners, why = {}, {}
    disagreements = 0
    for slot in SLOTS:
        x, y = public['x'][slot], public['y'][slot]
        require(all(type(r) is list and len(r) == 2 and all(type(i) is int for i in r)
                    and 0 <= r[0] <= r[1] for r in (x, y)) and x[1] == y[1] > 0,
                'need matching, nonempty public tests')
        picks = [row[slot] for row in votes]
        disagreements += picks[0] != picks[1]
        if x[0] != y[0]:
            owners[slot], why[slot] = ('x' if x[0] > y[0] else 'y'), 'public'
        elif picks.count('x') != picks.count('y'):
            owners[slot], why[slot] = ('x' if picks.count('x') > picks.count('y') else 'y'), 'votes'
        else:
            owners[slot], why[slot] = ('x' if slot in 'AC' else 'y'), 'tie_break'
    return dict(owners=owners, why=why, disagreements=disagreements)
