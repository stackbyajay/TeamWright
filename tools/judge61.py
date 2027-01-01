"""Trusted verifier. Keep this file, private cases, and gate answers off the collector host."""
from pathlib import Path
import argparse
import json
import mmap
import os
import subprocess
import sys
import tempfile
HERE=Path(__file__).resolve()
sys.path[:0]=[str(HERE.parent),str(HERE.parents[1])]
import draft61 as draft
import match61 as match
from aura import human_eval, project59
from aura.engineering import require, digest

SIG={'fifo':['playout','arrivals','capacity','period'],'meter':['meter','deltas','modulus','limit'],
     'relay':['relay','readings','low','high'],
     'energy':['energy','samples','width'], 'pulses':['pulses','counts','ratio'],
     'slew':['slew','targets','step'],
     'tank':['tank','arrivals','capacity'], 'streak':['streak','bits','threshold'],
     'lockout':['lockout','requests','delay']}
SOURCE='c9fd4b378713dc9bdcec1ed7c988428ff539e1824449122d3efca964ad41f679'
CHALLENGE='4809f211a2c153208101c165f79dea097d590e48030e59a34815f1457393a53a'
DRAFT='4bd35451d1077f6c854032a9ed8dcd18eaa8f704e60f04a35a7951cd89ee524d'
# Reviewed independently against executed public traces before any comparative run.
CERT={
 'fifo':([14],'C',0,0,2),
 'relay':([12,13],'A',0,1,0),
 'meter':([2,13],'D',0,0,-1)}
OPTIONS={
 'fifo':['Extra iterations extend the output after the final input.',
         'The restart threshold is too low after an underrun.',
         'A past slice of event records is enqueued instead of the current frame count.',
         'Output is appended twice when the buffer is full.'],
 'relay':['The relay switches on at one qualifying reading without the required streak.',
          'A missing reading clears an off streak.',
          'The low comparison treats equality incorrectly.',
          'The cooldown is consumed by a missing reading.'],
 'meter':['Raw negative displacements are reduced to positive residues.',
          'A zero delta skips a required entry.',
          'The sign is updated from the raw change instead of the actual motion.',
          'An initial position is incorrectly included as an output before the first motion.']}

def _child(packet):
    human_eval._isolate()
    name,code,cases=packet
    try:
        fn=project59._unit(code,SIG[name])
    except (TypeError,ValueError,SyntaxError,RecursionError,OverflowError):
        fn=None
    if fn is None:
        return [{'status':'UNSUPPORTED'} for _ in cases]
    report=[]
    for args,expected in cases:
        original=repr(args)
        try:
            seen=fn(*args)
            if (repr(args)!=original or type(seen) is not list or seen is args[0] or
                    not all(type(n) is int for n in seen)):
                report.append(dict(status='FAIL',reason='shape or mutation'))
                continue
            row=dict(status='PASS' if seen==expected else 'FAIL')
            if len(seen)<=64 and all(abs(x)<2**80 for x in seen):
                row['actual']=seen
            report.append(row)
        except Exception as e:
            report.append(dict(status='ERROR',reason=type(e).__name__))
    return report

def measure(name,code,cases):
    require(name in SIG and human_eval._valid(code) and cases,'invalid suite')
    with tempfile.TemporaryDirectory() as cwd,tempfile.TemporaryFile(dir=cwd) as f:
        f.truncate(65536)
        fd=f.fileno()
        p=subprocess.run([sys.executable,'-IBS',str(HERE),'--child',str(fd)],
            input=match.encoded([name,code,cases]),env={},cwd=cwd,pass_fds=(fd,),
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=12)
        require(p.returncode==82,'unavailable test runner')
        report=match.decode(f.read(65536).rstrip(b'\0'))
    require(len(report)==len(cases) and all(r['status'] in
            ('PASS','FAIL','ERROR','UNSUPPORTED') for r in report),'case inventory changed')
    return report

def validate(name,source,examples):
    results=measure(name,source,examples)
    lines,cause,tick,observed,expected=CERT[name]
    first=next(i for i,r in enumerate(results) if 'actual' in r and any(
        x!=y for x,y in zip(r['actual'],examples[i][1])))
    seen,want=results[first]['actual'],examples[first][1]
    diff=next(i for i,(x,y) in enumerate(zip(seen,want)) if x!=y)
    require(first==0 and diff==tick and observed==seen[tick] and expected==want[tick]
            and all(0<j<=len(source.splitlines()) and source.splitlines()[j-1].strip() for j in lines),
            'wrong trace certificate')
    accepts=[digest(dict(line=line,cause=cause,tick=tick,observed=observed,expected=expected))
             for line in lines]
    return dict(source=source,probe=examples[first][0],causes=dict(zip('ABCD',OPTIONS[name])),
                spec=(draft.PUBLIC/(name+'.txt')).read_text().strip(),accepted=accepts)

def public_pack(folder,job=match.JOB):
    proof,replies=draft.replay(folder,DRAFT)
    examples=match.decode((draft.PUBLIC/'public.json').read_bytes())
    sources={k:match.decode(r['text'])['source'] for k,r in replies.items()}
    # Match the independently inspected strings before generating prompts.
    serial=json.dumps(sources,sort_keys=True,allow_nan=False).encode()
    require(match.hashlib.sha256(serial).hexdigest()==SOURCE,'source mismatch')
    tasks={k:validate(k,src,examples[k]) for k,src in sources.items()}
    require(job==match.JOB or match.new_job(job),'invalid new job')
    collector=match.FROZEN_CODE if job==match.JOB else match.sha(Path(match.__file__))
    return dict(version='0.6.1',job=job,collector=collector,
                draft=proof,order=list(match.KEYS),tasks=tasks,private=draft.PRIVATE,
                challenge=CHALLENGE,limits=match.LIMITS)

def score(name,code,public,private):
    require(len(public)==6 and len(private)==18,'wrong inventory')
    out=measure(name,code,public+private)
    keys=[f'{group}/{i+1:02}' for group,n in [('public',6),('private',18)] for i in range(n)]
    return {key:row['status'] for key,row in zip(keys,out,strict=True)}

def summarize(before,after):
    require(set(before)==set(after) and len(before)==24,'missing case')
    old={k for k,v in before.items() if v=='PASS'}
    new={k for k,v in after.items() if v=='PASS'}
    return dict(before=len(old),after=len(new),gained=sorted(new-old),lost=sorted(old-new),
                missing=sorted(before.keys()-new))

def proposal(text):
    try:
        data=match.decode(text)
        if type(data) is dict and data.keys()=={'source'} and human_eval._valid(data['source']):
            return data['source']
    except (TypeError,ValueError,RecursionError):
        pass
    return None

def assess(name,source,trial,public,private):
    before=score(name,source,public,private)
    require(any(v!='PASS' for k,v in before.items() if k.startswith('public/')),'passing baseline')
    candidate=None
    raw=None
    state='DIAGNOSIS_REJECTED'
    stage='repair' if trial['passed'] else 'diagnosis'
    action=trial.get(stage+'_meter',{}).get('action')
    if not trial['passed']:
        require('repair' not in trial,'repair before verified diagnosis')
    if action in ('DISCARD','SKIP_PROVIDER','SKIP_STAGE'):
        require(trial.get(stage)=='','limited response was not discarded')
        state='LIMIT_BLOCKED'
    elif trial['passed']:
        candidate=proposal(trial['repair'])
        if candidate is None:
            state='INVALID_REPLY'
        else:
            raw=score(name,candidate,public,private)
            change=summarize(before,raw)
            if 'UNSUPPORTED' in raw.values():
                state='UNSUPPORTED'
            elif change['lost']:
                state='REGRESSION'
            elif change['missing']:
                state='INCOMPLETE'
            elif change['gained']:
                state='VERIFIED'
    chosen=raw if state=='VERIFIED' else before
    return dict(diagnosed=trial['passed'],status=state,baseline=digest(source),before=before,
        proposal=candidate,raw=raw,raw_delta=summarize(before,raw) if raw is not None else None,
        selected=digest(candidate if state=='VERIFIED' else source),selected_delta=summarize(before,chosen))

def grade(draft_dir,pack,mode,folder,closure,private):
    receipt,results=match.verify(pack,mode,folder,closure)
    original=public_pack(draft_dir,receipt.get('job',match.JOB))
    require(pack.read_bytes()==match.encoded(original),'public project mismatch')
    raw=private.read_bytes()
    require(match.hashlib.sha256(raw).hexdigest()==original['private'],'oracle mismatch')
    hidden=match.decode(raw)
    public=match.decode((draft.PUBLIC/'public.json').read_bytes())
    cases={}
    for name in original['order']:
        entry=results[name]
        require(entry['passed']==match.gate(original['tasks'][name],entry['diagnosis']),'wrong gate')
        cases[name]=assess(name,original['tasks'][name]['source'],entry,public[name],hidden[name])
    return dict(**receipt,mode=mode,projects=cases,total=len(cases),
                diagnoses=sum(r['diagnosed'] for r in cases.values()),
                recovered=sum(r['status']=='VERIFIED' for r in cases.values()),promoted=False)

def main():
    a=argparse.ArgumentParser()
    a.add_argument('action',choices=['prepare','grade'])
    a.add_argument('draft',type=Path)
    a.add_argument('pack',type=Path)
    a.add_argument('--mode',choices=match.MODELS)
    a.add_argument('--folder',type=Path)
    a.add_argument('--closure')
    a.add_argument('--private',type=Path)
    a.add_argument('--job',default=match.JOB,help='new unique tw-... identifier for post-study preparation')
    args=a.parse_args()
    if args.action=='prepare':
        packet=public_pack(args.draft,args.job)
        match.write(args.pack,packet)
        output=dict(pack=match.sha(args.pack),collector=packet['collector'])
    else:
        output=grade(args.draft,args.pack,args.mode,args.folder,args.closure,args.private)
    print(json.dumps(output,sort_keys=True,indent=2))

if __name__=='__main__':
    if sys.argv[1:2]==['--child']:
        fd=int(sys.argv[2])
        page=mmap.mmap(fd,65536)
        os.close(fd)
        page.write(match.encoded(_child(match.decode(sys.stdin.buffer.read()))))
        os._exit(82)
    main()
