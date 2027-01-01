"""A single-row assignment with a checked helper prediction and a fixed batch adapter."""
import ast
from hashlib import sha256
from math import isfinite
from textwrap import indent

from . import feedback85, label84, providers
from .engineering import digest, require

ARMS = ('row',)
LIMITS = {'plan':128, 'code':384}
PUBLIC = [[128,127],[128,255]]
CUTOFF = 128
HEADER = 'def encode_rows(rows, cutoff):\n'
TAIL = """    encoded_rows = []
    for pixels in rows:
        encoded_rows.extend(encode_row(pixels, cutoff))
    return encoded_rows
"""
ROW = 'encode_row.py'


def assemble(source):
    """Preserve the worker function. The adapter delegates each row exactly once."""
    require(type(source) is str and 0 < len(source.encode()) <= 8192, 'missing worker function')
    tree = ast.parse(source)
    require(len(tree.body)==1 and isinstance(tree.body[0],ast.FunctionDef), 'one row function required')
    fn = tree.body[0]
    args = fn.args
    require(fn.name=='encode_row' and not fn.decorator_list and not fn.returns
            and not (args.kwonlyargs or args.defaults or args.vararg or args.kwarg or args.posonlyargs)
            and [a.arg for a in args.args]==['row','cutoff'] and not any(a.annotation for a in args.args),
            'expected encode_row(row, cutoff)')
    for part in ast.walk(fn):
        require(not isinstance(part,(ast.Import,ast.ImportFrom,ast.Global,ast.Nonlocal,
                                     ast.Yield,ast.YieldFrom,ast.AsyncFunctionDef)), 'plain row function only')
        require(not isinstance(part,ast.Name) or part.id not in ('rows','encoded_rows','pixels','encode_rows'),
                'row must be independent of adapter variables')
    compile(tree,ROW,'exec')
    nested=indent(source,'    ')
    body=HEADER+nested+('' if nested.endswith('\n') else '\n')+TAIL
    outer=ast.parse(body).body[0]
    require(ast.dump(fn)==ast.dump(outer.body[0]),'embedding changed function')
    compile(body,'encode_rows.py','exec')
    return body


def expected():
    """Use the actual approved helpers on the two public rows only."""
    scope={}
    pinned=feedback85.baseline()
    for filename in ('ink_bits.py','pack_byte.py'):
        exec(pinned[filename],scope)
    calls=[scope['ink_bits'](row[:],CUTOFF) for row in PUBLIC]
    returns=[scope['pack_byte'](bits) for bits in calls]
    require(returns==label84.public_panel()[-1]['required'],'conflicting public example')
    return dict(calls=calls,returns=returns)


def validate_prediction(value):
    require(type(value) is dict and set(value)=={'calls','returns'} and
            type(value['calls']) is list and type(value['returns']) is list and
            all(type(g) is list and all(type(b) is int for b in g) for g in value['calls']) and
            all(type(b) is int for b in value['returns']) and value==expected(),
            'incorrect helper prediction')
    return value


def profile(slot):
    require(slot in LIMITS,'unknown slot')
    return dict(feedback85.profile(),max_tokens=LIMITS[slot])


def request(slot,prediction=None):
    settings=profile(slot)
    pinned=feedback85.baseline()
    helpers='\n'.join(pinned[k] for k in ('ink_bits.py','pack_byte.py'))
    if slot=='plan':
        require(prediction is None,'prediction must be independent')
        system='Predict Python helper calls and results. Return JSON only. Do not write code.'
        user=f"""Process these two short rows separately, in order: {label84.compact(PUBLIC)}. Cutoff = {CUTOFF}.
For each row call ink_bits(row, cutoff) and then pack_byte on that row's bits alone.
{helpers}
A pixel strictly less than the cutoff gives 1. A pixel equal to cutoff gives 0.
The first bit has weight 128 and the second has weight 64. Do not pad the input lists.
Return "calls" as the two bit lists passed to pack_byte, and "returns" as the two integer byte results in the same order."""
        bitlist=dict(type='array',items=dict(type='integer'))
        fields=dict(calls=dict(type='array',items=bitlist),returns=bitlist)
    else:
        validate_prediction(prediction)
        system='Return a JSON object with one key "encode_row.py" and its Python source as the value. No Markdown or imports.'
        user=f"""Write only def encode_row(row, cutoff): for ONE row of grayscale integers.
The two functions below are provided in globals. Call them directly. Do not redefine them.
{helpers}
Call ink_bits(row, cutoff) exactly once, even on an empty row.
For each consecutive nonempty slice of up to 8 bits, append the return value of pack_byte(slice) to a result list.
Pass the final short slice unchanged. Do not pad or do any bit shifting yourself.
Return the list of byte integers, or [] if empty. Keep the input unchanged. The caller handles all other rows.
Your verified prediction for rows {label84.compact(PUBLIC)} at cutoff {CUTOFF}: {label84.compact(prediction)}."""
        fields={ROW:dict(type='string')}
    schema=dict(type='object',properties=fields,required=list(fields),additionalProperties=False)
    return providers._chat_payload(settings,system,user,schema)


def token_bound(body):
    return 256+sum(len(m['content'].encode()) for m in providers._decode(body)['messages'])


def reserve(slot,rows,elapsed,body,prediction=None):
    require(type(elapsed) in (float,int) and isfinite(elapsed) and 0<=elapsed<420,'attempt deadline')
    require(type(rows) is list and type(body) is bytes and body==request(slot,prediction),
            'unapproved request')
    previous=0
    if slot=='plan':
        require(not rows,'prediction already attempted')
    else:
        require(len(rows)==1,'one preceding prediction required')
        row=rows[0]
        require(row['slot']=='plan' and row['decision']=='VERIFIED' and row['status']=='OK'
                and row['request_sha256']==sha256(request('plan')).hexdigest()
                and row['prediction_sha256']==digest(prediction),'unverified plan')
        require(all(type(row[k]) in (float,int) and isfinite(row[k]) for k in ('seconds','timeout'))
                and 0<row['seconds']<=row['timeout']<=300 and row['seconds']<=elapsed+0.001,
                'previous time invalid')
        p,g=row['prompt'],row['generated']
        require(type(p) is type(g) is int and 0<p<=token_bound(request('plan')) and 0<g<=128,
                'invalid prediction accounting')
        previous=p+g
    bound=token_bound(body)+LIMITS[slot]
    if slot=='plan':
        bound+=token_bound(request('code',expected()))+LIMITS['code']
    require(previous+bound<=4096,'token budget')
    return min(300,420-elapsed)
