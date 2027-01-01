"""Public corrections only. Execute previously inspected candidates in a child."""
import json
import sys
import copy
from pathlib import Path

def run(role,code,public):
    env={}
    for source in code.values():exec(source,env)
    allowed={'whole':None,'a':'ink_bits','b':'pack_byte','d':'encode_rows'}[role]
    errors=[]
    for row in public:
        if allowed is not None and row['fn']!=allowed:continue
        args=copy.deepcopy(row['args'])
        actual=env[row['fn']](*args)
        def same(x,y):
            return type(x) is type(y) and (len(x)==len(y) and all(same(i,j) for i,j in zip(x,y))
                                          if type(x) is list else x==y)
        if not same(actual,row['required']) or not same(args,row['args']):
            errors.append(dict(fn=row['fn'],args=row['args'],expected=row['required'],
                               got=repr(actual)[:80],changed_input=not same(args,row['args'])))
    return errors

if __name__=='__main__':
    assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
    print(json.dumps(dict(errors=run(**json.loads(sys.stdin.buffer.read()))),allow_nan=False))
