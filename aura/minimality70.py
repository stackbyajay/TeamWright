"""Recover a minimum using a recognized monotone coverage condition.

This is deterministic, limited to the approved minimum-coverage contract and
never a substitute for independent checks of the resulting rule.
"""
import ast
from . import tools70 as t
from .engineering import require


def certified_atom(node):
    if type(node) is not ast.Compare or len(node.ops)!=1:
        return False
    a,b=node.left,node.comparators[0]
    if type(node.ops[0]) is ast.GtE:
        a,b=b,a
    elif type(node.ops[0]) is not ast.LtE:
        return False
    return (type(a) is ast.Name and a.id=='amount'
            and type(b) is ast.BinOp and type(b.op) is ast.Mult
            and type(b.left) is ast.Name and type(b.right) is ast.Name
            and {b.left.id,b.right.id}=={'capacity','count'})


def recover(schema, source):
    require(schema==t.SCHEMA,'unrecognized contract')
    tree=t.expression(source,t.ARGS)
    parts=tree.values if type(tree) is ast.BoolOp else [tree]
    matches=[x for x in parts if certified_atom(x)]
    require(len(matches)==1,'need a unique coverage constraint')
    atom=matches[0]
    prior=t.substitute(atom, dict(amount='amount',capacity='capacity',count='count - 1'))
    # For positive capacity, feasible counts are an upper interval. Its first
    # integer is feasible and its predecessor is infeasible, even at zero.
    result=f'({ast.unparse(atom)}) and not ({prior})'
    t.expression(result,t.ARGS)
    return dict(source_sha256=t.fingerprint(source), atom=ast.unparse(atom), result=result,
                method='coverage_and_not_predecessor', origin='deterministic', model_calls=0)
