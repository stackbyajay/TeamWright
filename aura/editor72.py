"""Offline one-edit search. No model, verifier, test file or filesystem access."""
import ast
from copy import deepcopy
from . import repair72 as r
from .engineering import require,digest

# Replace one arithmetic or comparison operator, or shift one integer subtree.
FAMILIES=((ast.Add,ast.Sub,ast.Mult,ast.FloorDiv,ast.Mod),
          (ast.Eq,ast.NotEq,ast.Lt,ast.LtE,ast.Gt,ast.GtE),(ast.And,ast.Or))


def proposals(domain,source,*,names=None):
    initial=r.tree(domain,source,names=names)
    seen={ast.dump(initial)}
    def change(node):
        if isinstance(node,(ast.Name,ast.UnaryOp,ast.BinOp,ast.IfExp,ast.Constant)):
            for op in (ast.Sub,ast.Add):
                yield ast.BinOp(node,op(),ast.Constant(1))
        families=next((group for group in FAMILIES if type(node) in group),())
        for kind in families:
            if type(node)!=kind:
                yield kind()
    def replace(root,route,part):
        if not route:
            return part
        field,i=route[0]
        out=deepcopy(root)
        if i is None:
            setattr(out,field,replace(getattr(out,field),route[1:],part))
        else:
            items=getattr(out,field)
            items[i]=replace(items[i],route[1:],part)
        return out
    def paths(node,path):
        yield node,path
        for field,value in ast.iter_fields(node):
            if isinstance(value,ast.AST):
                yield from paths(value,path+[(field,None)])
            elif isinstance(value,list):
                for pos,item in enumerate(value):
                    if isinstance(item,ast.AST):
                        yield from paths(item,path+[(field,pos)])
    for node,path in paths(initial,[]):
        for new in change(node):
            candidate=replace(initial,path,new)
            key=ast.dump(candidate)
            if key not in seen:
                text=ast.unparse(candidate)
                try:
                    parsed=r.tree(domain,text,names=names)
                except (ValueError,SyntaxError):
                    continue
                if ast.dump(parsed)==key:
                    seen.add(key)
                    yield text


def search(domain,source,examples):
    require(len(examples)==9,'expected the public teaching pool')
    candidates=list(proposals(domain,source))
    matches=[expr for expr in candidates if r.measure(domain,expr,examples)['passed']==len(examples)]
    # Rank before consulting the independent grade. No second choice on rejection.
    def rank(expr):
        return (len(list(ast.walk(r.tree(domain,expr)))),len(expr),expr)
    return dict(original=r.lang.fingerprint(source),examples=digest(examples),examined=len(candidates),
                matched=len(matches),selected=min(matches,key=rank) if matches else None)
