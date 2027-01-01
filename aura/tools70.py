"""Contract-directed diagnostic discovery, admission and narrow repair reuse."""
import ast
import hashlib

from .engineering import digest, require
from . import diagnostics69

SCHEMA = 'minimum-full-coverage.v1'
ARGS = ['amount', 'capacity', 'count']
FROZEN = '6271f40ec5fe3004ff31ff6ccb06b20eaacff522c91e28484a9a44adc7be3add'
LIMIT = 2**53 - 1
NODES = (ast.Name, ast.Load, ast.Constant, ast.BinOp, ast.UnaryOp, ast.IfExp,
         ast.Add, ast.Sub, ast.Mult, ast.FloorDiv, ast.Mod, ast.USub, ast.UAdd,
         ast.Compare, ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE,
         ast.BoolOp, ast.And, ast.Or, ast.Not)


def fingerprint(source):
    return hashlib.sha256(source.encode('ascii')).hexdigest()


def expression(source, params, limit=512):
    """Allow only bounded arithmetic trees with no calls, attributes or strings."""
    require(type(source) is str and source.isascii() and '#' not in source and 0 < len(source) <= limit, 'bad size')
    node = ast.parse(source, mode='eval').body
    parts = list(ast.walk(node))
    require(len(parts) <= 180 and all(type(x) in NODES for x in parts), 'outside grammar')
    for x in parts:
        if isinstance(x, ast.Name):
            require(x.id in params, 'wrong binding')
        if isinstance(x, ast.Constant):
            require(type(x.value) in (int, bool) and x.value in (0,1), 'bad literal')
    return node


def render(project, expr):
    result = ast.unparse(expression(expr, project['params'], 4096))
    return "def {}({}):\n    return {}\n".format(project['function'], ', '.join(project['params']), result)


def body(project, source):
    require(source.isascii() and '#' not in source and len(source) <= 4096, 'bad function')
    tree = ast.parse(source)
    template = ast.parse(render(project, '0'))
    fn = tree.body[0] if len(tree.body)==1 else None
    require(type(fn) is ast.FunctionDef and len(fn.body)==1 and
            type(fn.body[0]) is ast.Return and fn.body[0].value is not None, 'single return required')
    template.body[0].body[0].value = fn.body[0].value
    require(ast.dump(template)==ast.dump(tree), 'signature or scope changed')
    return expression(ast.unparse(fn.body[0].value), project['params'], 4096)


def compute(node, bindings):
    # Reparse the expression under the closed grammar before evaluation.
    safe = expression(ast.unparse(node), list(bindings), 4096)
    require(all(type(x) is int and abs(x)<=LIMIT+1 for x in bindings.values()), 'bad input')
    return eval(compile(ast.fix_missing_locations(ast.Expression(safe)), '<arithmetic>', 'eval'),
                {'__builtins__': {}}, bindings)


def verify_gate(report, source, project=None):
    total = 6822 if project else 110939
    require(report.get('source_sha256') == fingerprint(source) and report.get('status')=='PASS'
            and report.get('frozen_sha256')==FROZEN and report.get('passed')==total
            and report.get('total')==total, 'incomplete independent verification')
    if project:
        require(report.get('function')==project['function'] and report.get('parameters')==project['params'],
                'wrong interface')
        body(project, source)
    else:
        expression(source, ARGS)


def discover(schema, catalog, verify, *, trace=None):
    """Only an exact capability match is reusable. Never trust cached approval alone."""
    if schema=='pcm.position.v1':
        return diagnostics69.select(trace)
    if schema!=SCHEMA:
        return {'action':'HOLD'}
    entries = [x for x in catalog if x['schema']==schema]
    if not entries:
        return {'action':'CREATE'}
    if len(entries)!=1:
        return {'action':'HOLD'}
    entry = entries[0]
    source = entry['source']
    report = verify(source)
    verify_gate(report, source)
    require(entry==dict(schema=schema, source=source, verification=digest(report)), 'catalog changed')
    return dict(action='REUSE', rule_id=digest(entry), verification=digest(report), source=source)


def check(node, n, w, k):
    require(all(type(x) is int for x in (n,w,k)) and 0<=n<=LIMIT and 1<=w<2**31
            and 0<=k<=LIMIT+1, 'out of contract')
    result = compute(node, dict(zip(ARGS,(n,w,k))))
    require(type(result) is bool, 'not a predicate')
    return result


def diagnose(project, decision):
    require(decision['action']=='REUSE' and project['schema']==SCHEMA, 'missing diagnostic')
    expected = dict(schema=SCHEMA, source=decision['source'], verification=decision['verification'])
    require(digest(expected)==decision['rule_id'], 'rule changed')
    tool = expression(decision['source'], ARGS)
    faulty = body(project, project['source'])
    rows = []
    for n,w in project['public']:
        observed = compute(faulty, dict(zip(project['params'],(n,w))))
        # A separate interval invariant guards measurements outside the admission fixtures.
        correct = check(tool,n,w,observed)
        require(correct == ((observed-1)*w < n <= observed*w), 'contradictory observation')
        rows.append([n,w,observed,correct])
    require({r[-1] for r in rows}=={False,True}, 'need a failure and a passing control')
    return dict(rule=decision['rule_id'], source_sha256=fingerprint(decision['source']), project=digest(project), rows=rows)


def substitute(node, mapping):
    class Rename(ast.NodeTransformer):
        def visit_Name(self, name):
            return ast.parse(mapping[name.id], mode='eval').body
    return ast.unparse(Rename().visit(ast.parse(ast.unparse(node), mode='eval')))


def direct(project, selection, evidence):
    """Use a one-unit adjustment only when all public failures uniquely agree."""
    require(digest(diagnose(project,selection))==digest(evidence), 'stale diagnosis')
    tool = expression(selection['source'], ARGS)
    options = {-1,1}
    for n,w,k,ok in evidence['rows']:
        if not ok:
            options &= {d for d in (-1,1) if 0<=k+d<=LIMIT+1 and check(tool,n,w,k+d)
                        and (k+d-1)*w < n <= (k+d)*w}
    require(len(options)==1, 'no consistent unit correction')
    old = ast.unparse(body(project, project['source']))
    guard = substitute(tool, dict(zip(ARGS, project['params']+[old])))
    return render(project, f'({old}) if ({guard}) else ({old}) + ({options.pop()})')


def transfer(donor, recipient, source, verify):
    """A verified donor can propose a rename only on the same normalized faulty tree."""
    def normalized(p):
        return substitute(body(p,p['source']), dict(zip(p['params'], ARGS[:2])))
    require(donor['schema']==recipient['schema']==SCHEMA and normalized(donor)==normalized(recipient),
            'incompatible donor')
    verify_gate(verify(source), source, donor)
    expr = substitute(body(donor,source), dict(zip(donor['params'], recipient['params'])))
    return render(recipient, expr)
