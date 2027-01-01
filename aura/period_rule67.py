"""A bounded calculator for PCM index proposals. No source execution or answer lookup."""
import ast
from itertools import product
import re

from .engineering import require

NAMES=('i','width','size','local')


def parse(rule):
    require(type(rule) is str and 0<len(rule)<=96 and rule.isascii() and
            re.fullmatch(r'[a-z01 ()+*\-]+',rule) is not None, 'invalid expression text')
    try:
        tree=ast.parse(rule.strip(),mode='eval').body
    except (SyntaxError,ValueError,RecursionError) as exc:
        raise ValueError('invalid expression') from exc
    tape=[]
    def add(node):
        if isinstance(node,ast.Name):
            require(node.id in NAMES,'unknown variable')
            tape.append(node.id)
            return 1
        if isinstance(node,ast.Constant):
            require(type(node.value) is int and ast.get_source_segment(rule.strip(),node) in ('0','1'),
                    'invalid literal')
            tape.append(node.value)
            return 0
        require(isinstance(node,ast.BinOp) and type(node.op) in (ast.Add,ast.Sub,ast.Mult),
                'only binary + - *')
        left,right=add(node.left),add(node.right)
        tape.append({ast.Add:'+',ast.Sub:'-',ast.Mult:'*'}[type(node.op)])
        return left+right if type(node.op) is ast.Mult else max(left,right)
    degree=add(tree)
    require(degree<=2 and len(tape)<=15,'expression too complex')
    return tuple(tape)


def calculate(tape,i,width,size,local):
    values=dict(zip(NAMES,(i,width,size,local)))
    require(all(type(x) is int for x in values.values()) and i>=0 and 0<size<=width
            and -1<=local<size,'invalid period coordinates')
    if local==-1:
        return -1
    stack=[]
    for item in tape:
        if type(item) is int:
            stack.append(item)
        elif item in values:
            stack.append(values[item])
        else:
            right=stack.pop()
            left=stack.pop()
            stack.append(left+right if item=='+' else left-right if item=='-' else left*right)
    require(len(stack)==1,'invalid operation count')
    return stack[0]


def consistent(tape):
    # At most quadratic in each input. Three distinct values on every axis
    # rule out a nonzero difference polynomial of degree at most two.
    coordinates=product(range(3),range(6,9),range(3,6),range(3))
    return all(calculate(tape,i,width,size,local)==i*width+local
               for i,width,size,local in coordinates)


def apply(tape,main,probe,observed,split,detect):
    """Only public inputs, measured faulty outputs and reviewed helpers are used."""
    def predict(args):
        samples,width,limit=args
        result=[]
        for i,block in enumerate(split(samples,width)):
            local=detect(block,limit)
            result.append((local,calculate(tape,i,width,len(block),local)))
        return result
    original=predict(main)
    other=predict(probe)
    require(len(original)==len(observed) and other,'bad observation count')
    first=next((i for i,(_,v) in enumerate(original) if v!=observed[i]),None)
    if first is None:
        return None
    return dict(block=first,local=original[first][0],expected=original[first][1],probe=other[-1][1])
