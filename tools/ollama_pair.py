"""One-shot Ollama comparison for the sensor experiment. Generation never runs candidate code."""
import argparse
import http.client
import json
from pathlib import Path
import signal
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from aura import providers
from aura.dialogue import lock_plan, presentation, read, timestamp
from aura.engineering import digest, integrate, packet, require
from aura.intake import prepare
from aura.manager import dump

PROJECT = ROOT/'examples/sensor'
EVIDENCE = ROOT/'evidence/sensor'
PILOT = ROOT/'evidence/ollama_preflight'
MODEL = 'qwen2.5-coder:3b'
ARM_SECONDS = 600
ORDER = {'solo': ['combined'], 'team': ['counter', 'gaps']}


def plan_inputs():
    draft = read(PILOT/'comparison-draft.json')
    approval = read(EVIDENCE/'confirmation.json')
    plan, report = prepare(PROJECT)
    preview = {k:v for k,v in report.items() if k != 'scope_id'}
    require(approval['draft_id'] == digest(draft)
            and digest(approval['scope']) == digest(draft['preview']) == digest(preview)
            and approval.get('source') == 'operator' and approval['reply'].casefold() == 'yes', 'scope differs from approval')
    return plan, report


def freeze(folder, answer):
    require(answer.strip().casefold()=='yes', 'explicit agreement required')
    plan, report = plan_inputs()
    shown = presentation(report, None)
    turn = dict(turn=1, at=timestamp(), action='present', text='', presentation=shown,
                options=dict(cap=1, budget=None, answers={}))
    agreement = dict(turns=[turn], turn=1, reply=answer, at=timestamp(),
                     presentation_id=digest(shown), source='operator')
    locked = lock_plan(plan, report, agreement)
    jobs = plan['jobs']
    base = {k:j['files'] for k,j in jobs.items()}
    reference = {k:{f:(EVIDENCE/'reference'/f).read_text() for f in j['files']}
                 for k,j in jobs.items()}
    before = integrate(jobs, base, plan['final'])
    correct = integrate(jobs, reference, plan['final'])
    require(correct['status']=='PASS' and all(r['status']=='FAIL' for r in before['suites'].values()),
            'check baseline or independent reference')
    folder.mkdir(parents=True,exist_ok=False)
    dump(folder/'requirements.json', locked['scope'])
    dump(folder/'controls.json', dict(baseline=before,reference=correct))
    dump(folder/'protocol.json', dict(format=2, plan_id=digest(locked), order=ORDER, model=MODEL,
         model_digest=read(PILOT/'preflight.json')['loaded']['digest'], seconds=ARM_SECONDS,
         tokens_per_arm=2048, num_thread=1, num_ctx=8192, temperature=0,
         controls=digest(read(folder/'controls.json')), started=timestamp()))
    print('Scope locked. Control methods:',sum(x['ran'] for x in correct['suites'].values()))


def load(folder):
    plan, report = plan_inputs()
    scope = read(folder/'requirements.json')
    plan = lock_plan(plan,report,scope['agreement'])
    protocol = read(folder/'protocol.json')
    reference={f:(EVIDENCE/'reference'/f).read_text() for j in plan['jobs'].values() for f in j['files']}
    require(scope['agreement']['source']=='operator' and
            read(folder/'controls.json')['reference']['candidate']==digest(reference),
            'expected operator scope and unchanged independent control')
    require(digest(plan['scope'])==digest(scope) and digest(plan)==protocol['plan_id']
            and digest(read(folder/'controls.json'))==protocol['controls']
            and protocol['model']==MODEL and protocol['order']==ORDER
            and protocol['model_digest']==read(PILOT/'preflight.json')['loaded']['digest']
            and [protocol[k] for k in ('seconds','tokens_per_arm','num_thread','num_ctx','temperature')]
            ==[ARM_SECONDS,2048,1,8192,0], 'experiment inputs changed')
    return plan, protocol


def make_packet(plan, name):
    jobs = plan['jobs']
    if name=='combined':
        job = {kind:{k:v for j in jobs.values() for k,v in j[kind].items()}
               for kind in ('files','public')}
        job['brief'] = '\n'.join(j['brief'] for j in jobs.values())
        job['instructions'] = jobs['counter']['instructions']
    else:
        job = jobs[name]
    return packet(job, digest([plan['scope']['scope_id'],name]), plan['scope'])


def request(plan, name):
    profile = dict(kind='ollama', model=MODEL, max_tokens=2048 if name=='combined' else 1024)
    public = providers._packet(make_packet(plan,name))
    data = json.loads(providers._payload(public,profile))
    data['options'].update(num_thread=1,num_ctx=8192)
    return profile,data


def inventory(path):
    conn = http.client.HTTPConnection('127.0.0.1',11434,timeout=10)
    try:
        conn.request('GET',path)
        response=conn.getresponse()
        require(response.status==200, 'local model inventory unavailable')
        return providers._decode(response.read())
    finally:
        conn.close()


class Deadline(Exception):
    pass


def expire(*_):
    raise Deadline


def call(plan, name, deadline):
    profile, body = request(plan,name)
    return timed_call(profile, body, name, deadline)


def timed_call(profile, body, name, deadline):
    """One local POST under a monotonic deadline, never execute returned text."""
    profile = profile.copy()
    entry = dict(name=name,request=body,started=timestamp())
    start=time.monotonic()
    remaining=deadline-start
    if remaining<=0:
        return dict(entry,state='NOT_STARTED',elapsed=0)
    profile['timeout']=remaining
    prior=signal.signal(signal.SIGALRM,expire)
    try:
        signal.setitimer(signal.ITIMER_REAL,remaining)
        raw=providers._request(providers._settings(profile),profile,None,json.dumps(body).encode())
        entry.update(response=providers._decode(raw),state='RECEIVED')
    except Deadline:
        entry.update(state='TIMEOUT')
    except ValueError as error:
        entry.update(state='REQUEST_FAILED',error=str(error))
    finally:
        signal.setitimer(signal.ITIMER_REAL,0)
        signal.signal(signal.SIGALRM,prior)
    now=time.monotonic()
    if now>deadline:
        entry['state']='TIMEOUT'
    return dict(entry,elapsed=now-start)


def committed(folder, arm, protocol):
    record=read(folder/(arm+'.json'))
    stamp=read(folder/(arm+'.commit.json'))
    require(stamp=={'record':digest(record),'protocol':digest(protocol)}
            and record.get('protocol')==digest(protocol) and record.get('arm')==arm
            and [row['name'] for row in record.get('calls',[])]==ORDER[arm],
            'arm changed before sealing')
    return stamp['record']


def generate(folder, arm):
    plan, protocol=load(folder)
    require(protocol.get('format')==2,'lock a fresh comparison before generation')
    if arm=='team':
        committed(folder,'solo',protocol)
    version=inventory('/api/version')['version']
    models=inventory('/api/tags')['models']
    require(version==read(PILOT/'preflight.json')['ollama']['version']
            and not inventory('/api/ps')['models'] and any(
                m['name']==MODEL and m['digest']==protocol['model_digest'] for m in models),
            'need the verified unloaded model and same Ollama version')
    # Exclusively reserve this arm before the first inference. No automatic retry.
    (folder/(arm+'.started')).touch(exist_ok=False)
    print('Starting',arm,'on',MODEL,flush=True)
    start=time.monotonic()
    rows=[]
    for name in ORDER[arm]:
        row=call(plan,name,start+ARM_SECONDS)
        rows.append(row)
        print('Recorded',name,round(row['elapsed'],2),'seconds',flush=True)
    elapsed=time.monotonic()-start
    result=dict(arm=arm,protocol=digest(protocol),version=version,calls=rows,
                elapsed=elapsed,finished=timestamp())
    dump(folder/(arm+'.json'),result)
    dump(folder/(arm+'.commit.json'),dict(record=digest(result),protocol=digest(protocol)))
    if arm=='team':
        dump(folder/'sealed.json',{a:committed(folder,a,protocol) for a in ORDER})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation',choices=['lock','solo','team'])
    parser.add_argument('folder',type=Path)
    parser.add_argument('--confirmation')
    args=parser.parse_args()
    if args.operation=='lock':
        freeze(args.folder,args.confirmation or '')
    else:
        generate(args.folder,args.operation)
