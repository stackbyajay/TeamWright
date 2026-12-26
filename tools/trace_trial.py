"""Fixed-budget, paired sensor repair trial. Generation never executes model code."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from aura import providers
from aura.dialogue import read, timestamp, exclusive
from aura.engineering import digest, require, run_suite, same_inventory
from aura.manager import dump
from aura.repair import observe, assess_trace, progress, choose
from aura.change import compare_sources
from tools.ollama_pair import EVIDENCE, PILOT, inventory, timed_call
from tools.repair_sensor import initial, note, upstream
from tools.score_pair import check_usage, elapsed, score

MODELS={'3b':'f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225',
        '7b':'dae161e27b0e90dd1856c8bb3209201fd6736d8eb66298e75ed87571486f4364'}
TASKS=('counter','gaps')
FIELDS=('observed','expected','cause','strategy','source')
SECONDS=720
TOKENS=1024
ORDER=[f'{size}-{name}' for size in MODELS for name in TASKS]


def examples():
    """Only original reviewed code is used to build the public reproducers."""
    plan,original,_=initial()
    previous=read(EVIDENCE/'run/scores/logs.json')['solo']
    rows={}
    for name,job in plan['jobs'].items():
        files={f:original[f] for f in job['files']}
        row=run_suite(files,job['public'])
        old=previous[name+'/public']
        require(same_inventory(row,old) and all(row[k]==old[k] for k in
                ('failed_ids','error_ids','suite','status')), 'original public failure drift')
        baseline=dict(files=files,public=row)
        rows[name]=dict(example=observe(job,baseline),
                        failing=sorted(row['failed_ids']+row['error_ids']))
    return plan,original,rows


def request(size,job,files,example):
    path,=job['files']
    profile=dict(kind='ollama',model='qwen2.5-coder:'+size,max_tokens=TOKENS)
    rules='\n'.join(x for x in upstream('tdd/SKILL.md').read_text().splitlines()
                    if x.startswith(('1. **','- Do not ')))
    system=('You are a Python engineer. The previous edit changed no executable logic and failed. '
            'Use a new approach. Implement independently from the contract. '
            'Use the old source only to explain the failure. Never copy an old function body.\n'
            +rules+'\nReturn one JSON object. For the named public call, observed is the exact old '
            'Python result or exception class name. expected is the required Python result. '
            'Use Python literal notation inside both strings. cause identifies the faulty operation '
            'and why it fails. strategy states the replacement algorithm. source is the complete '
            'new Python module, standard library only, no tests, prose or fences.')
    user=('Failing public call: '+example['example']['call']+
          '\nOther failing or erroneous public checks: '+', '.join(
              x.rsplit('.',1)[-1] for x in example['failing'] if x!=example['example']['case'])+
          '\nOld '+path+' (diagnosis only)\n'+files[path]+
          '\nPublic test file\n'+'\n'.join(job['public'].values())+
          '\nFull contract to implement from scratch\n'+job['brief']+
          '\nEnsure each condition in the contract is reflected in the new implementation.')
    schema=dict(type='object',properties={k:dict(type='string') for k in FIELDS},
                required=list(FIELDS),additionalProperties=False)
    body=json.loads(providers._chat_payload(profile,system,user,schema))
    body['options'].update(num_thread=1,num_ctx=8192)
    return profile,body


def preview():
    plan,original,rows=examples()
    prompts={size+'-'+name:digest(request(size,plan['jobs'][name],original,rows[name])[1])
             for size in MODELS for name in TASKS}
    scope=dict(goal='Compare fresh implementations of both failed solo sensor modules on 3B and 7B.',
               roles=dict(lead=1,engineer_profiles=2,verifier=1,parallel=1),
               profiles=MODELS,provider='local Ollama',runtime=read(PILOT/'preflight.json')['ollama'],
               tasks=list(TASKS),order=ORDER,seconds_per_call=SECONDS,output_tokens_per_call=TOKENS,
               attempts_per_module_per_profile=1,planning_minutes=[15,50],
               constraints=['No hidden feedback, manual patches, paid calls or deployment.',
                            'Download the 7B model locally. Record unavailable profiles as untested.'],
               acceptance=['37 frozen methods pass for a pair, no missing checks.',
                           'Check predictions, change, safety and defect resolution independently.'],
               questions=[],baseline=digest(original),plan=digest(plan),public=rows,prompts=prompts)
    return dict(scope=scope,scope_id=digest(scope))


def lock(folder,scope_id,reply):
    require(reply.strip().casefold() in ('yes',),'explicit yes required')
    shown=preview()
    require(shown['scope_id']==scope_id,'proposal changed, present it again')
    folder.mkdir(parents=True,exist_ok=False)
    dump(folder/'approval.json',dict(**shown,reply=reply,source='operator',at=timestamp()))
    shutil.copyfile(upstream('show-me-your-work/references/decision-log-template.tsv'),folder/'decisions.tsv')
    note(folder,'comparison','Lock','Approved by owner','approval.json','ACCEPTED')


def check_lock(folder):
    approval=read(folder/'approval.json')
    expected=preview()
    at=datetime.fromisoformat(approval['at'])
    require(at.utcoffset() is not None and at<=datetime.now(timezone.utc),'invalid approval time')
    require(approval['source']=='operator' and approval['reply'].strip().casefold()
            in ('yes',) and approval['scope_id']==expected['scope_id']
            and digest(approval['scope'])==expected['scope_id'],'approval or prompt changed')
    return approval


def prepared(approval,tag):
    require(tag in ORDER,'unknown trial assignment')
    size,name=tag.split('-')
    plan,files,_=initial()
    profile,body=request(size,plan['jobs'][name],files,approval['scope']['public'][name])
    require(digest(body)==approval['scope']['prompts'][tag],'request changed')
    return profile,body


def generate(folder,tag):
    approval=check_lock(folder)
    profile,body=prepared(approval,tag)
    size=tag.split('-')[0]
    with exclusive(folder):
        for prior in ORDER[:ORDER.index(tag)]:
            require((folder/(prior+'.json')).is_file() and (folder/(prior+'.seal.json')).is_file(),
                    'earlier assignment still pending')
            decode(folder,approval,prior)
        require(not (folder/(tag+'.json')).exists(),'attempt already spent')
        version=inventory('/api/version')
        require(version==approval['scope']['runtime'],'different local runtime')
        installed=[m['digest'] for m in inventory('/api/tags')['models'] if m['name']==profile['model']]
        require(not installed or installed==[MODELS[size]],'unexpected local model digest')
        (folder/(tag+'.started')).touch(exist_ok=False)
        if not installed:
            row=dict(name=tag,state='UNAVAILABLE',elapsed=0,started=timestamp(),request=body)
        else:
            row=timed_call(profile,body,tag,time.monotonic()+SECONDS)
        record=dict(call=row,scope_id=approval['scope_id'],installed=installed,runtime=version,
                    finished=timestamp())
        dump(folder/(tag+'.json'),record)
        dump(folder/(tag+'.seal.json'),{'digest':digest(record)})
        note(folder,tag,'Local request','Single reserved attempt',tag+'.json',row['state'])
        print(tag,row['state'],round(row['elapsed'],2),row.get('response',{}).get('eval_count'),flush=True)


def decode(folder,approval,tag):
    profile,body=prepared(approval,tag)
    size,name=tag.split('-')
    record=read(folder/(tag+'.json'))
    row=record['call']
    require(digest(record)==read(folder/(tag+'.seal.json'))['digest']
            and record['scope_id']==approval['scope_id'] and row['name']==tag
            and digest(row['request'])==digest(body) and record['runtime']==approval['scope']['runtime'],
            'different request or receipt')
    state=row['state']
    require(record['installed']==([] if state=='UNAVAILABLE' else [MODELS[size]]),'wrong model')
    start=datetime.fromisoformat(row['started'])
    finish=datetime.fromisoformat(record['finished'])
    seconds=elapsed(row['elapsed'])
    require(datetime.fromisoformat(approval['at'])<=start<=finish
            and finish<=datetime.now(timezone.utc)
            and seconds<=(finish-start).total_seconds()+.02,'unreliable request times')
    entry=dict(state=state,elapsed=seconds,started=row['started'],finished=record['finished'],
               receipt=digest(record))
    if state!='RECEIVED':
        require(state in ('TIMEOUT','REQUEST_FAILED','UNAVAILABLE') and
                (state=='TIMEOUT' or 'response' not in row),'invalid transport result')
        return entry,{}
    reply=row['response']
    require(0<seconds<=SECONDS,'request exceeded time budget')
    check_usage(reply,profile,seconds,SECONDS)
    require(isinstance(reply.get('created_at'),str),'missing response timestamp')
    when=datetime.fromisoformat(reply['created_at'])
    require(when.utcoffset() is not None and start.timestamp()-.02<=when.timestamp()<=finish.timestamp()+.02
            and when.timestamp()<=start.timestamp()+seconds+.02,'response outside request')
    entry.update(tokens=reply['eval_count'],prompt_tokens=reply['prompt_eval_count'])
    try:
        require(reply.get('done_reason')=='stop','incomplete output')
        answer=providers._decode(providers._content(reply,'ollama'))
        require(set(answer)==set(FIELDS) and all(isinstance(v,str) and v.strip()
                for v in answer.values()),'invalid answer fields')
        plan,original,_=initial()
        path,=plan['jobs'][name]['files']
        current={path:answer.pop('source')}
        entry.update(change=compare_sources({path:original[path]},current),diagnosis=answer,
                     trace=assess_trace(approval['scope']['public'][name]['example'],answer))
        require(entry['change']['kind']!='INVALID','invalid Python source')
    except (TypeError,ValueError) as error:
        return dict(entry,state='INVALID_PROPOSAL',reason=str(error)),{}
    return dict(entry,state='SUBMITTED',source=digest(current)),current


def collect(folder):
    approval=check_lock(folder)
    calls,files={},{k:{} for k in MODELS}
    prior=datetime.fromisoformat(approval['at'])
    for tag in ORDER:
        row,source=decode(folder,approval,tag)
        require(datetime.fromisoformat(row['started'])>=prior,'overlap or out of order')
        prior=datetime.fromisoformat(row['finished'])
        calls[tag]=row
        files[tag.split('-')[0]].update(source)
    return dict(scope_id=approval['scope_id'],calls=calls,files=files)


def measure(folder,reviewed,reviewer,save=False):
    """Reviewers explicitly bind to the exact four responses. No model approves itself."""
    require(reviewer=='quality','independent quality role required')
    data=collect(folder)
    require(digest(data)==reviewed,'inspected submissions changed')
    plan,original,_=initial()
    controls=read(EVIDENCE/'run/controls.json')['reference']['suites']
    baseline=read(EVIDENCE/'run/scores/logs.json')['solo']
    result=dict(handle=reviewed,reviewer=reviewer,profiles={})
    for size,files in data['files'].items():
        summary,logs=score(plan,files,controls)
        records={}
        for name,job in plan['jobs'].items():
            tag=size+'-'+name
            entry=data['calls'][tag]
            record=dict(entry)
            if entry['state']=='SUBMITTED':
                keys=job['files'].keys()
                old={p:original[p] for p in keys}
                new={p:files[p] for p in keys}
                public=name+'/public'
                actual=run_suite(new,job['public'])
                ref=logs[public]
                if (actual['status'] in ('PASS','FAIL','ERROR') and actual.get('runner_exit')==0
                        and not any(actual.get(k,1) for k in ('expected','unexpected','skipped'))
                        and same_inventory(actual,controls[public])
                        and all(actual.get(k)==ref.get(k) for k in
                                ('ids','failed_ids','error_ids','suite','status','subtests'))):
                    oldrow=run_suite(old,job['public'])
                    require(same_inventory(oldrow,baseline[public]) and
                            all(oldrow[k]==baseline[public][k] for k in ('status','failed_ids','error_ids')),
                            'original module changed')
                    try:
                        step=progress(dict(files=old,public=oldrow),dict(files=new,public=actual),
                                      control=controls[public])
                    except (KeyError,TypeError,ValueError):
                        record.update(next_action='ESCALATE',reason='incomplete progress evidence')
                    else:
                        record.update(progress=step,next_action=choose(step,remaining=0))
                else:
                    record.update(next_action='ESCALATE',reason='incomplete or inconsistent public checks')
            records[name]=record
        eligible=(summary['counts']==dict(PASS=37,FAIL=0,ERROR=0,NOT_TESTED=0) and
                  all(r.get('next_action')=='INDEPENDENT_REVIEW' and r['trace']['matches']
                      for r in records.values()))
        result['profiles'][size]=dict(**summary,tasks=records,source=digest(files),
            decision='NEEDS_INDEPENDENT_REVIEW' if eligible else 'BLOCKED')
        if save:
            dump(folder/(size+'.suites.json'),logs)
        else:
            prior=read(folder/(size+'.suites.json'))
            require(set(logs)==set(prior) and all(row.get(k)==prior[label].get(k)
                    for label,row in logs.items() for k in
                    ('suite','source','status','runner_exit','ids','failed_ids','error_ids','subtests')),
                    'rerun differs from saved cases')
    if save:
        dump(folder/'scores.json',result)
        note(folder,'evaluation','Diagnostic replay','All available inspected responses',
             'scores.json','NO AUTOMATIC APPROVAL')
    else:
        require(digest(read(folder/'scores.json'))==digest(result),'changed evaluation')
    return result


def history():
    """Observe the four historical attempts without contacting a model or executing proposals."""
    from tools.verify_repairs import collect as archived
    from tools.repair_sensor import PROOF
    folder=PROOF/'run'
    plan,stages=archived(folder)
    controls=read(EVIDENCE/'run/controls.json')['reference']['suites']
    out={}
    for name,job in plan['jobs'].items():
        rows=[read(folder/f'{name}-{i}.json') for i in range(3)]
        require(all(r['files']=={p:stages[i][p] for p in job['files']} for i,r in enumerate(rows)),
                'wrong source history')
        for i in (1,2):
            step=progress(rows[i-1],rows[i],control=controls[name+'/public'])
            out[f'{name}-{i}']=dict(**step,next_action=choose(step,remaining=2-i))
    return out


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='action',required=True)
    for command in ('preview','history','lock','generate','inspect','measure','replay'):
        action=sub.add_parser(command)
        if command not in ('history','preview'):
            action.add_argument('folder',type=Path)
        if command=='lock':
            action.add_argument('--scope-id',required=True)
            action.add_argument('--reply',required=True)
        if command=='generate':
            action.add_argument('task',choices=ORDER)
        if command in ('measure','replay'):
            action.add_argument('--trusted-code',action='store_true',required=True)
        if command=='measure':
            action.add_argument('--handle',required=True)
            action.add_argument('--reviewer',required=True)
    args=parser.parse_args()
    if args.action=='preview':
        print(json.dumps(preview(),indent=2))
    elif args.action=='history':
        print(json.dumps(history(),indent=2))
    elif args.action=='lock':
        lock(args.folder,args.scope_id,args.reply)
    elif args.action=='generate':
        generate(args.folder,args.task)
    elif args.action=='inspect':
        report=collect(args.folder)
        print(json.dumps(dict(handle=digest(report),**report),indent=2))
    else:
        if args.action=='measure':
            result=measure(args.folder,args.handle,args.reviewer,True)
        else:
            scores=read(args.folder/'scores.json')
            result=measure(args.folder,scores['handle'],scores['reviewer'])
        for size,row in result['profiles'].items():
            print(size,row['counts'],row['decision'])


if __name__=='__main__':
    main()
