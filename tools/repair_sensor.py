"""Run a public-feedback repair on one frozen AURA comparison. No candidate auto-execution."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from aura import dialogue, providers
from aura.dialogue import read
from aura.engineering import digest, inspect_proposal, require, run_suite, same_inventory
from aura.manager import dump, dispatch
from aura.queue import Queue
from tools.ollama_pair import MODEL, PILOT, EVIDENCE, PROJECT, inventory, timed_call
from tools.score_pair import inspect, check_usage

PROOF = ROOT/'evidence/repair'
UPSTREAM = ROOT/'vendor/pstack/skills'
PINS = {
    'tdd/SKILL.md':'eeb868e2dfebee528d730a67d7b17498fac4bb85dec2e38bc5c5176aca4d5d2f',
    'show-me-your-work/scripts/log.sh':'a65a4bc5fb7cdeadbdb7b7ff1ca4682f4d9c42420942b2977cd17b46c4ac338e',
    'show-me-your-work/references/decision-log-template.tsv':'6779378006a2f5225e8c06deb84f1d913fb532041ebbb6e50d94600bfe3f4b76',
}


def upstream(name):
    path = UPSTREAM/name
    require(hashlib.sha256(path.read_bytes()).hexdigest()==PINS[name], 'changed pstack dependency')
    return path


def note(folder, phase, decision, why, pointer, outcome):
    subprocess.run(['bash',str(upstream('show-me-your-work/scripts/log.sh')),
                    str(folder/'decisions.tsv'),phase,decision,why,pointer,outcome], check=True)


def initial():
    plan, arms = inspect(EVIDENCE/'run')
    for filename, expected in (
        ('agreement.json','ac09f4360329c3a35e52f7fad14b9729df220d81ff58017ef4140565258c907b'),
        ('baseline-inventory.json','6c5a78c63e9810f734871ee247ab7f9bdec92eed11212f72d3407cc6725c6523')):
        require(hashlib.sha256((PROOF/filename).read_bytes()).hexdigest()==expected,
                'approval or test inventory changed')
    contract = read(PROOF/'agreement.json')
    files = arms['solo'][1]
    require(digest(files)==contract['source_digest'] and contract['source']=='operator'
            and contract['model']==MODEL and contract['attempts_per_module']==2
            and contract['seconds_per_attempt']==600 and contract['max_tokens']==1024,
            'unapproved baseline or budget')
    return plan, files, contract


def prepare_project(project, contract):
    """Build the same scope and immutable controls for both intake and replay."""
    shutil.copytree(PROJECT,project,ignore=shutil.ignore_patterns('__pycache__'))
    # Keep the original assertion-failing stubs as the immutable queue controls.
    # The engineer's starting files always come from the sealed solo response.
    (project/'mission.json').write_text(json.dumps(dict(read(PROJECT/'mission.json'),goal=contract['goal'])))
    (project/'scope.json').write_text(json.dumps(dict(
        outcome=contract['goal'], constraints=contract['constraints']+[
            'One local Ollama engineer serves both module roles sequentially. One lead and one verifier.',
            'Up to two repairs each, 1024 output tokens and 600 seconds per attempt.'],
        acceptance=contract['acceptance'], questions={}, cap=1, approval='confirm',
        work_minutes=dict(counter=[3,20],gaps=[3,20]),review_minutes=[1,1], integration_minutes=[2,3])))


def start(folder, answer):
    require(answer.strip().casefold()=='yes', 'need an explicit yes')
    plan, files, contract = initial()
    folder.mkdir(parents=True,exist_ok=False)
    project=folder/'project'
    prepare_project(project,contract)
    shutil.copyfile(upstream('show-me-your-work/references/decision-log-template.tsv'),folder/'decisions.tsv')
    original=read(EVIDENCE/'run/scores/logs.json')['solo']
    for name,job in plan['jobs'].items():
        own={path:files[path] for path in job['files']}
        # These exact baseline bytes were independently inspected in the previous trial.
        result=run_suite(own,job['public'])
        prior=original[name+'/public']
        require(result['status'] in ('FAIL','ERROR') and same_inventory(result,prior)
                and all(result[k]==prior[k] for k in ('failed_ids','error_ids','suite')),
                'public failure changed')
        dump(folder/(name+'-0.json'),dict(files=own,public=result))
    dialogue.begin(folder,project)
    dialogue.respond(folder,answer,attempt_limit=2)
    note(folder,'baseline','Start repairs','Both public failures reproduced','requirements.json','ACCEPTED')


def feedback(public):
    # Return only the named public checks and the observed exceptions.
    if public['status'] in ('TIMEOUT','ERROR') and public.get('runner_exit')!=0:
        return dict(public_status=public['status'],failures=[],errors=[],observations=[])
    require('failed_ids' in public and 'error_ids' in public, 'incomplete public results')
    lines=public['log'].splitlines()
    useful=[line.strip() for line in lines if line.startswith(('FAIL: ','ERROR: ','AssertionError:',
             'IndexError:', 'TypeError:', 'ValueError:', 'KeyError:', 'AttributeError:'))]
    return dict(public_status=public['status'],failures=public['failed_ids'],errors=public['error_ids'],
                observations=useful[:12])


def payload(job, name, attempt, previous):
    path,=job['files']
    require(set(previous['files'])=={path}, 'wrong repair module')
    result=previous['public']
    require(result['suite']==digest(job['public']) and result['source']==digest(previous['files']),
            'public result does not match the prior source')
    lines=upstream('tdd/SKILL.md').read_text().splitlines()
    guidance='\n'.join(s for s in lines if s.startswith(('1. **','2. **','5. **','- Do not ')))
    system=('You are the original Python engineer repairing your own module. '
            'The host has already run the supplied public tests and will rerun them. '
            'Follow this pstack guidance within the assignment.\n'+guidance+
            '\nGive one short diagnosis of the observed defect, then the complete corrected source. '
            'Return JSON with diagnosis and source strings only. Use the Python standard library. '
            'The code must implement every requirement, preserve the API, and never change the tests.')
    user=('Contract\n'+job['brief']+'\nPrevious attempt in '+path+'\n'+previous['files'][path]+
          '\nPublic tests\n'+'\n'.join(job['public'].values())+
          '\nObserved public failures\n'+json.dumps(feedback(result))+
          '\nCheck every stated condition including exact input types and boundary cases before returning.')
    if attempt==2:
        user+='\nThis is the last repair attempt. Recheck your previous approach against the entire contract. Trace the supplied examples and consider a simpler implementation.'
    schema=dict(type='object', properties={s:dict(type='string') for s in ('diagnosis','source')},
                required=['diagnosis','source'],additionalProperties=False)
    profile=dict(kind='ollama',model=MODEL,max_tokens=1024)
    body=json.loads(providers._chat_payload(profile,system,user,schema))
    body['options'].update(num_ctx=8192,num_thread=1)
    return profile,body


def extract(entry, job, ticket):
    require(entry.get('state')=='RECEIVED' and isinstance(entry.get('response'),dict),
            'no complete response')
    r=entry['response']
    require(entry['state']=='RECEIVED' and type(entry['elapsed']) in (float,int)
            and 0<entry['elapsed']<=600 and entry['ticket']==ticket and
            entry['model_digest']==read(PILOT/'preflight.json')['loaded']['digest'] and
            r.get('done_reason')=='stop','incomplete or over-budget response')
    check_usage(r,dict(kind='ollama',model=MODEL,max_tokens=1024),entry['elapsed'],600)
    out=providers._decode(providers._content(r,'ollama'))
    require(set(out)=={'diagnosis','source'} and isinstance(out['diagnosis'],str)
            and out['diagnosis'].strip(), 'missing diagnosis')
    path,=job['files']
    proposal=dict(ticket=ticket,files={path:out['source']})
    inspect_proposal(job,ticket,proposal)
    return out['diagnosis'],proposal


def propose(folder,name,number):
    queue=Queue(folder/'run.db')
    state=queue.snapshot()
    task=state['tasks'][name]
    require(state['state']=='OPEN' and task['state']=='BUILDING' and task['attempt']==number
            and number in (1,2) and state['attempt_limit']==2, 'inactive repair')
    plan,files,_=initial()
    job=state['plan']['jobs'][name]
    require(digest(job)==digest(plan['jobs'][name]),'changed repair assignment')
    previous=read(folder/f'{name}-{number-1}.json')
    if number==1:
        require(previous['files']=={p:files[p] for p in job['files']},'wrong starting files')
        # Regenerate public observations from the already reviewed solo sources.
        fresh=run_suite(previous['files'],job['public'])
        require(feedback(fresh)==feedback(previous['public']) and same_inventory(fresh,previous['public']),
                'public feedback changed')
        previous=dict(previous,public=fresh)
    elif task['history'] and task['history'][-1]['status']!='CHANGES_REQUESTED':
        last=task['history'][-1]
        require('public' in last and last['returned']['files']==previous['files'] and
                digest(last['public'])==digest(previous['public']),'previous result changed')
    else:
        require(previous==read(folder/f'{name}-0.json') and
                previous['files']=={p:files[p] for p in job['files']},'no verified prior source')
        fresh=run_suite(previous['files'],job['public'])
        require(feedback(fresh)==feedback(previous['public']), 'public feedback changed')
        previous=dict(previous,public=fresh)
    profile,body=payload(job,name,number,previous)
    pre=read(PILOT/'preflight.json')
    require(inventory('/api/version')==pre['ollama'] and any(
        m['name']==MODEL and m['digest']==pre['loaded']['digest'] for m in inventory('/api/tags')['models']),
        'local runtime mismatch')
    prefix=f'{name}-{number}'
    (folder/(prefix+'.started')).touch(exist_ok=False)
    row=timed_call(profile,body,prefix,time.monotonic()+600)
    row.update(ticket=task['ticket'], prior=digest(previous['files']),model_digest=pre['loaded']['digest'])
    dump(folder/(prefix+'.receipt.json'),row)
    try:
        diagnosis,proposal=extract(row,job,task['ticket'])
    except (ValueError, KeyError, TypeError):
        reason=row['state'] if row['state'] in ('TIMEOUT','REQUEST_FAILED') else 'INVALID_PROPOSAL'
        queue.fail_build(name,task['builder'],task['ticket'],reason)
        dump(folder/(prefix+'.json'),read(folder/f'{name}-{number-1}.json'))
        note(folder,prefix,'No submission','Failed generation',prefix+'.receipt.json',reason)
        dispatch(folder)
        raise
    handle=queue.submit(name,proposal)
    dump(folder/(prefix+'.submitted.json'),dict(proposal=proposal,diagnosis=diagnosis,handle=handle))
    note(folder,prefix,'Inspect proposal','Received local repair',prefix+'.receipt.json','SUBMITTED')
    print(prefix,handle,round(row['elapsed'],2),row['response']['eval_count'],flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('start','propose'))
    parser.add_argument('folder',type=Path)
    parser.add_argument('name',nargs='?')
    parser.add_argument('number',type=int,nargs='?')
    parser.add_argument('--confirmation',default='')
    args=parser.parse_args()
    if args.action=='start':
        start(args.folder,args.confirmation)
    else:
        propose(args.folder,args.name,args.number)
