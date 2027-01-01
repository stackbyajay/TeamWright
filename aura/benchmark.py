"""Frozen, one-shot local Ollama runs. Grading is a separate offline operation."""
import argparse
import hashlib
import http.client
import json
from pathlib import Path
import time

from . import bench_audio, knowledge, onboarding, profiles, providers, resource, routing, workforce
from .dialogue import read, timestamp
from .engineering import digest, require
from .worker import deadline

AUDIO = 'audio-1'
HUMAN = 'humaneval-0-9'
CODING = 'coding-25'
PROJECT = 'local-bench'
MEMBER = 'engineer'
QUESTION = 'Which numeral identifies the first slot? Use only the digit as a string.'
HUMAN_SYSTEM = ('Complete the Python function in the user message. Return ONLY the remaining '
                'function body, starting with four spaces of indentation. Your response will be '
                'appended directly to the supplied source. No markdown, imports, signature, '
                'docstring, examples or commentary.')
AUDIO_SYSTEM = 'You are an audio engineer. Follow the requested output format exactly. No markdown.'


def write(path, data):
    with path.open('x',encoding='utf-8') as f:
        json.dump(data,f,indent=2,ensure_ascii=True,allow_nan=False)
        f.write('\n')


def _server(profile):
    target = providers._settings(profile)
    require(set(profile)=={'kind','model','endpoint','num_thread','timeout','max_tokens'}
            and profile['kind']=='ollama' and target.scheme=='http' and target.hostname=='127.0.0.1'
            and target.path=='/api/chat' and profile['max_tokens']==256 and profile['timeout']==300,
            'use an unkeyed loopback Ollama profile with 256 tokens, 300 seconds and num_thread')
    def get(path):
        c = http.client.HTTPConnection(target.hostname,target.port,timeout=5)
        try:
            c.request('GET',path)
            res = c.getresponse()
            require(res.status==200,'Ollama discovery failed')
            return providers._decode(res.read(2000000))
        finally:
            c.close()
    matches = [m for m in get('/api/tags')['models'] if m['name']==profile['model']]
    require(len(matches)==1 and routing._hex(matches[0]['digest'])
            and not (matches[0].get('remote_model') or matches[0].get('remote_host')),
            'install the exact model locally first')
    m = matches[0]
    return dict(name=m['name'],digest=m['digest'],quantization=m['details']['quantization_level'],
                ollama=get('/api/version')['version'])


def _task(profile,suite,name,prompt):
    audio = suite==AUDIO
    prompt = bench_audio.CONTEXT+'\n'+prompt if audio else prompt
    system = AUDIO_SYSTEM if audio else HUMAN_SYSTEM
    body = providers._decode(providers._chat_payload(profile,system,prompt,'json'))
    if not audio or name=='teach':
        del body['format']
    body['options'].update(seed=50,num_ctx=2048)
    return dict(task=name,body=body)


def plan(profile,suite,dataset=None):
    if suite==CODING:
        from . import coding
        require(dataset is not None,'provide the directory containing benchmark datasets')
        return coding.plan(profile,_server(profile),dataset)
    require(suite in (AUDIO,HUMAN),'unsupported benchmark')
    if suite==AUDIO:
        prompts, grader = bench_audio.TASKS, bench_audio
    else:
        from . import human_eval
        prompts, grader = human_eval.tasks(dataset), human_eval
    return dict(suite=suite,model=_server(profile),profile=profile,attempts=1,
                verifier_sha256=hashlib.sha256(Path(grader.__file__).read_bytes()).hexdigest(),
                induction=dict(context=bench_audio.CONTEXT,question=QUESTION,
                               instructions=onboarding._INSTRUCTIONS,timeout=120),
                tasks=[_task(profile,suite,k,v) for k,v in prompts.items()])


def lock(folder,proposal):
    folder.mkdir(parents=True,exist_ok=False)
    key = digest(proposal)
    write(folder/'lock.json',dict(id=key,plan=proposal))
    return key


def _member(home,profile,model,*,allow_new):
    dbfile = home/'team.sqlite'
    if not dbfile.exists():
        require(allow_new,'HumanEval cannot start a new induction')
        workforce.create(dbfile)
        with workforce.connection(dbfile,write=True) as db:
            workforce.enrol(db,PROJECT,MEMBER,routing.describe(profile,['audio','python']))
            fact = knowledge.propose(db,PROJECT,'ring','decision',bench_audio.CONTEXT,
                                     author='lead',source='audio-1',visibility='public')
            knowledge.review(db,fact['id'],'quality')
            onboarding.exam(db,PROJECT,[dict(question=QUESTION,answer='0')],
                            author='lead',reviewer='quality')
        write(home/'induction-start.json',dict(model=model,started=timestamp()))
        start = time.monotonic()
        result = onboarding.check(dbfile,PROJECT,MEMBER,profile,approved=True)
        write(home/'induction.json',dict(result=result,seconds=time.monotonic()-start,model=model))
    proof = read(home/'induction.json')
    require(proof['model']==model,'model changed since induction')
    return dbfile, proof


def _admit(dbfile,proof,profile):
    with workforce.connection(dbfile) as db:
        current = workforce.snapshot(db,PROJECT,[MEMBER])
        member = current['employees'][MEMBER]
        history = onboarding._events(db)
        require([e['status'] for e in history]==['EXAM','STARTED','PASS']
                and history[0]['questions']==[dict(question=QUESTION,answer='0')]
                and history[0]['author']=='lead' and history[0]['reviewer']=='quality'
                and history[0]['id']==proof['result']['identity']['exam']
                and history[1]['id']==proof['result']['attempt']
                and all(history[2][k]==v for k,v in proof['result'].items()),
                'expected exactly one approved benchmark onboarding')
        require(proof['result']['status']=='PASS' and member['proof']==proof['result']['id']
                and member['fingerprint']==digest(profile)
                and [n['text'] for n in current['public']]==[bench_audio.CONTEXT],
                'engineer requires current onboarding')


def _call(task,profile):
    raw = None
    start = time.monotonic()
    try:
        with deadline(300):
            raw = providers._decode(providers._request(providers._settings(profile),profile,None,
                                    json.dumps(task['body']).encode()))
            providers._reported_model(raw,profile,None)
            if raw.get('done_reason')=='stop':
                providers._content(raw,'ollama')
            require(raw.get('done') is True and raw.get('done_reason') in ('stop','length')
                    and raw['message']['role']=='assistant' and raw['model']==profile['model']
                    and 'tool_calls' not in raw['message'] and 'tool_calls' not in raw
                    and isinstance(raw['message']['content'],str)
                    and type(raw['eval_count']) is int and 0 < raw['eval_count'] <= 256,
                    'invalid completion')
        state = 'RETURNED'
    except (TimeoutError,providers.ProviderTimeout):
        state = 'TIMEOUT'
    except (OSError,ValueError,TypeError,KeyError,RecursionError,http.client.HTTPException):
        state = 'ERROR'
    elapsed = time.monotonic()-start
    return dict(task=task['task'],status=state if elapsed<300 else 'TIMEOUT',seconds=elapsed,reply=raw)


def run(folder,home,approval,dataset=None):
    locked = read(folder/'lock.json')
    spec = locked['plan']
    require(approval==locked['id']==digest(spec),'confirmation does not match plan')
    profile = spec['profile']
    require(plan(profile,spec['suite'],dataset)==spec,'task, verifier or model changed')
    require(folder.resolve()!=home.resolve(),'separate the team directory and result directory')
    if spec['suite']==CODING:
        require({f.name for f in folder.iterdir()}=={'lock.json'} and
                (not home.exists() or not any(home.iterdir())),'expected unused result and team folders')
        require(folder.resolve() not in home.resolve().parents,'place the team outside results')
    home.mkdir(parents=True,exist_ok=True)
    signoff = dict(lock=approval,started=timestamp())
    require(not (folder/'approved.json').exists(),'this folder already consumed an approval')
    if spec['suite']==CODING:
        require(not (home/'team.sqlite').exists(),'start a fresh approved coding team')
    if spec['suite']==HUMAN:
        require((home/'used-audio-1.json').is_file() and (home/'team.sqlite').is_file()
                and (home/'induction.json').is_file(), 'reuse the inducted audio benchmark team')
    write(home/('used-'+spec['suite']+'.json'),signoff)
    write(folder/'approved.json',signoff)
    dbfile, proof = _member(home,profile,spec['model'],allow_new=spec['suite'] in (AUDIO,CODING))
    write(folder/'induction.json',proof)
    rows = []
    start = time.monotonic()
    for index,task in enumerate(spec['tasks']):
        stem = folder/f'{index:02}'
        row = dict(task=task['task'],status='BLOCKED',seconds=0,reply=None)
        try:
            with resource.admission(dict(project_id=PROJECT,roster={MEMBER:'core'}),MEMBER):
                _admit(dbfile,proof,profile)
                require(_server(profile)==spec['model'],'model changed')
                write(stem.with_suffix('.start'),dict(lock=approval,task=task['task'],at=timestamp()))
                row = _call(task,profile)
        except (OSError,ValueError,http.client.HTTPException) as e:
            row['reason'] = type(e).__name__
        write(stem.with_suffix('.json'),row)
        print(task['task'],row['status'],round(row['seconds'],2),flush=True)
        rows.append(row)
    calls = dict(lock=approval,rows=rows,seconds=time.monotonic()-start,ended=timestamp())
    write(folder/'calls.json',calls)
    receipt = dict(lock=approval,calls=digest(calls),induction=digest(proof))
    if spec['suite']==CODING:
        receipt['approval'] = digest(signoff)
        receipt['attempts'] = digest([read(p) for p in sorted(folder.glob('*.start'))])
    write(folder/'receipt.json',receipt)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='mode',required=True)
    new = modes.add_parser('plan')
    new.add_argument('suite',choices=(AUDIO,HUMAN,CODING))
    new.add_argument('--config',type=Path,required=True)
    new.add_argument('--profile',required=True)
    live = modes.add_parser('run')
    live.add_argument('--approve',required=True)
    live.add_argument('--team',type=Path,required=True)
    for cmd in (new,live):
        cmd.add_argument('folder',type=Path)
        cmd.add_argument('--dataset',type=Path)
    args = parser.parse_args()
    if args.mode=='plan':
        _, profile = profiles.selected(args.config,args.profile)
        print(lock(args.folder,plan(profile,args.suite,args.dataset)))
    else:
        run(args.folder,args.team,args.approve,args.dataset)


if __name__=='__main__':
    main()
