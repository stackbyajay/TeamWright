"""Compare edit size statically. Evaluate QuietCut in isolated Linux children."""
import ast
import json
import mmap
import os
from pathlib import Path
import subprocess
import sys
import tempfile

if __name__=='__main__':
    if not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode):
        raise SystemExit('Use measure() from a trusted parent')
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from aura import change, human_eval, project59
from aura.engineering import check_sources, require, unique_object

SIGNATURES = dict(runs=['quiet_runs','samples','threshold','gap','minimum'],
                  blocks=['mute_blocks','runs','length','keep','block'])
_PAGE=65536

def _shape(source):
    tree=ast.parse(source)
    fn,=tree.body
    require(type(fn) is ast.FunctionDef,'one function required')
    lines=source.split('\n')
    body=[line.rstrip() for line in lines[fn.lineno:] if line.strip()
          and not line.lstrip().startswith('#')]
    return tree,lines[fn.lineno-1].strip(),body

def _packed_or_dead(tree):
    for node in ast.walk(tree):
        for key in ('body','orelse'):
            group=getattr(node,key,None)
            if not isinstance(group,list) or not group or not isinstance(group[0],ast.stmt):
                continue
            if (not isinstance(node,ast.Module) and group[0].lineno==node.lineno
                    or any(a.end_lineno==b.lineno or isinstance(a,(ast.Return,ast.Raise,
                    ast.Break,ast.Continue)) for a,b in zip(group,group[1:]))):
                return True
    return False

def _preserved(before,after):
    # Longest common subsequence. Each original line can match once, in order.
    lengths=[0]*(len(after)+1)
    for line in before:
        previous=lengths.copy()
        for n,item in enumerate(after,1):
            lengths[n]=previous[n-1]+1 if line==item else max(previous[n],lengths[n-1])
    return lengths[-1]

def edit(old,new):
    """Bound both sides of a change. Similarity does not establish intent."""
    try:
        a,sa,la=_shape(old)
        b,sb,lb=_shape(new)
    except (TypeError,ValueError,SyntaxError,RecursionError,OverflowError):
        return dict(changed=False,targeted=False,removed=None,added=None,reason='INVALID_SOURCE')
    kept=_preserved(la,lb)
    changed=change.compare_sources({'f.py':old},{'f.py':new})['kind']=='CHANGED'
    added=len(lb)-kept
    removed=len(la)-kept
    bounded=(sa==sb and len(la)>0 and 2*removed<=len(la) and
             added<=(len(la)+1)//2 and not _packed_or_dead(b))
    return dict(changed=changed,targeted=changed and bounded,body=len(la),
                removed=removed,added=added,retained=kept)

def _pairs(seq):
    return (type(seq) is list and all(type(t) is tuple and len(t)==2 and
            all(type(x) is int for x in t) for t in seq))

def _invoke(fn,args):
    old=args[0].copy()
    result=fn(*args)
    if result is args[0]:
        return None,'INPUT_ALIAS'
    if (len(args[0])!=len(old) or any(type(a)!=type(b) or a!=b or
            (type(b) is tuple and not _pairs([a])) for a,b in zip(args[0],old))):
        return None,'INPUT_CHANGED'
    if not _pairs(result):
        return None,'EXPECTED_LIST_OF_INT_PAIRS'
    return result,None

def _observe(fns,name,row):
    args,expected=row
    if name=='blocks':
        args[0]=[tuple(t) for t in args[0]]
    try:
        if name=='integrated':
            length=len(args[0])
            runs,reason=_invoke(fns['runs'],args[:4])
            if reason:
                return dict(status='FAIL',reason=reason)
            actual,reason=_invoke(fns['blocks'],[runs,length,*args[4:]])
        else:
            actual,reason=_invoke(fns[name],args)
        if reason:
            return dict(status='FAIL',reason=reason)
        if actual==[tuple(t) for t in expected]:
            return dict(status='PASS')
        if len(actual)<=8 and all(abs(v)<2**80 for t in actual for v in t):
            return dict(status='FAIL',actual=actual)
        return dict(status='FAIL',reason='WRONG_OUTPUT',length=len(actual))
    except Exception as exc:
        return dict(status='ERROR',reason=type(exc).__name__)

def _child(packet):
    human_eval._isolate()
    functions={}
    for key,source in packet['sources'].items():
        try:
            fn=project59._unit(source,SIGNATURES[key])
        except (ValueError,TypeError,SyntaxError,RecursionError,OverflowError):
            fn=None
        if fn is None:
            return [dict(status='UNSUPPORTED') for r in packet['cases']]
        functions[key]=fn
    return [_observe(functions,packet['name'],row) for row in packet['cases']]

def _suite(packet):
    with tempfile.TemporaryDirectory() as cwd, tempfile.TemporaryFile(dir=cwd) as f:
        f.truncate(_PAGE)
        fd=f.fileno()
        result=subprocess.run([sys.executable,'-IBS',str(Path(__file__).resolve()),str(fd)],
            input=json.dumps(packet).encode(),cwd=cwd,env={},timeout=8,
            pass_fds=(fd,),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        require(result.returncode==82,'isolated execution incomplete')
        return json.loads(f.read(_PAGE).rstrip(b'\0'),object_pairs_hook=unique_object)

def measure(files,tests,group):
    """Run the full inventory for each requested suite, even on public failure."""
    check_sources(files)
    require(group in ('public','private') and tests,'missing test group')
    results={}
    for key,rows in tests.items():
        require(key in (*SIGNATURES,'integrated') and rows,'bad case list')
        names=SIGNATURES if key=='integrated' else [key]
        required={s:files[s+'.py'] for s in names}
        answers=_suite(dict(sources=required,name=key,cases=rows))
        require(len(answers)==len(rows),'missing result')
        for i,value in enumerate(answers,1):
            require(value['status'] in ('PASS','FAIL','ERROR','UNSUPPORTED'),'bad status')
            results[f'{group}/{key}/{i:02d}']=value
    return results

if __name__=='__main__':
    page=mmap.mmap(int(sys.argv[1]),_PAGE)
    os.close(int(sys.argv[1]))
    page.write(json.dumps(_child(json.loads(sys.stdin.buffer.read()))).encode())
    os._exit(82)
