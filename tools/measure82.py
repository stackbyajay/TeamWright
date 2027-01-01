"""Measure reviewed Python only, on a trusted host in an isolated child."""
import ast
import builtins
import json
from pathlib import Path
import sys
if __name__=='__main__':
    if not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and __debug__):
        raise SystemExit('use python3 -IBS')
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from aura import dialogue, pcm_trace80, predict81, trace82, wav_worker81
from aura.engineering import digest, require

A,B,D='channel_samples.py','rail_frames.py','scan_rails.py'


def inputs(home):
    read=dialogue.read
    sources={}
    for role,name in [('a',A),('b',B)]:
        proposal=read(home/'run/proposals'/f'{role}-1.json')
        receipt=read(home/'run/receipts'/f'{role}-1.json')
        admission=read(home/'inspection'/f'{role}.json')
        require(admission['allow_tests'] is True and admission['proposal']==digest(proposal)
                and set(proposal['files'])=={name},'uninspected source')
        wav_worker81.check_clearance(home,role,proposal,receipt,None)
        sources[name]=proposal['files'][name]
    sources[D]=(home/'project/base'/D).read_bytes().decode()
    require(sources[D]==wav_worker81.FAULTY,'unexpected consumer')
    return sources


def measure(sources,samples,channels):
    """Observe the channel signals, rail indices and scanner output in a single run."""
    wanted=pcm_trace80.rail_positions(samples,channels)
    signals,frames=[],[]
    def capture(fn,target):
        def record(*args):
            result=fn(*args)
            require(type(result) is list and all(type(x) is int for x in result),'bad intermediate')
            target.append(result.copy())
            return result
        return record
    names=('abs','enumerate','int','len','list','map','max','min','range','reversed',
           'sorted','sum','tuple','zip','filter','bool','all','any')
    scope={'__builtins__':{k:getattr(builtins,k) for k in names}}
    require(set(sources)=={A,B,D} and sources[D]==wav_worker81.FAULTY,'wrong inputs')
    for name in (A,B,D):
        code=ast.parse(sources[name])
        require(len(code.body)==1 and isinstance(code.body[0],ast.FunctionDef)
                and code.body[0].name==name[:-3],'unexpected definition')
        exec(compile(code,name,'exec'),scope)
    scope[A[:-3]]=capture(scope[A[:-3]],signals)
    scope[B[:-3]]=capture(scope[B[:-3]],frames)
    data=list(samples)
    actual=scope[D[:-3]](data,channels)
    require(data==samples and frames==wanted and signals==[samples[k::channels] for k in range(channels)],
            'observed helper disagrees with expected positions')
    return dict(version=2,source_sha256=trace82.hashes(sources),samples=samples,channels=channels,
                signals=signals,frames=frames,observed=actual,events=trace82.make_events(frames,actual,wanted))


if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[2]=='--distinguish':
        from aura.investigate83 import next_width
        width=next_width(dialogue.read(Path(sys.argv[1])/'trace.json'))
    else:
        require(len(sys.argv)==2,'unexpected measurement mode')
        width=2
    result=measure(inputs(Path(sys.argv[1])),predict81.SAMPLES,width)
    print(json.dumps(result,sort_keys=True,allow_nan=False))
