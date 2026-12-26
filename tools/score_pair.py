"""Check the sealed local comparison and optionally execute independently reviewed code."""
import argparse
from collections import Counter
from datetime import datetime
import json
import hashlib
import math
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from aura import providers
from aura.dialogue import read
from aura.engineering import digest, inspect_proposal, integrate, require, run_suite, same_inventory
from aura.manager import dump
from tools.ollama_pair import ARM_SECONDS, ORDER, PILOT, EVIDENCE, load, make_packet, request


def elapsed(value):
    require(type(value) in (int,float) and math.isfinite(value) and value>=0,'invalid clock reading')
    return value


def check_usage(reply, profile, wall, seconds):
    """Validate reported Ollama usage against the local timer and assigned limits."""
    for k in ('prompt_eval_count','eval_count','total_duration','load_duration'):
        require(type(reply.get(k)) is int and reply[k]>=0,'missing or invalid usage')
    require(0 < reply['eval_count'] <= profile['max_tokens'] and reply['prompt_eval_count']>0,
            'inconsistent token use')
    require(reply['load_duration']<=reply['total_duration']<=seconds*10**9,
            'inconsistent server duration')
    cached=reply.get('prompt_eval_cached_count',0)
    require(type(cached) is int and cached>=0,'invalid prompt cache counter')
    # Server timestamps are rounded. Allow 10 ms for clock granularity.
    require(reply['total_duration']/1e9 <= elapsed(wall)+.01, 'server duration exceeds request')
    providers._reported_model(reply,profile,None)


def decode(plan, row):
    name = row['name']
    profile, body = request(plan,name)
    require(digest(row['request'])==digest(body),'different request')
    state = row['state']
    require(state in ('RECEIVED','TIMEOUT','NOT_STARTED','REQUEST_FAILED'),'invalid transport outcome')
    result = dict(name=name, elapsed=elapsed(row['elapsed']), state=state,
                  output_limit=profile['max_tokens'],prompt_tokens=None,generated_tokens=None)
    if state!='RECEIVED':
        require(state=='TIMEOUT' or 'response' not in row,'unexpected response')
        return result, {}
    reply = row['response']
    check_usage(reply,profile,result['elapsed'],ARM_SECONDS)
    result.update(prompt_tokens=reply['prompt_eval_count'], generated_tokens=reply['eval_count'],
                  cached_tokens=reply.get('prompt_eval_cached_count'),
                  load_seconds=reply['load_duration']/1e9, server_seconds=reply['total_duration']/1e9,
                  stop=reply.get('done_reason'))
    try:
        require(reply.get('done_reason')=='stop','no normal stop')
        files=providers._decode(providers._content(reply,'ollama'))
        public=make_packet(plan,name)
        ticket=public['ticket']
        proposal={'ticket':ticket,'files':files}
        result['source']=inspect_proposal(public,ticket,proposal)
    except (ValueError,TypeError) as error:
        result.update(state='INVALID_PROPOSAL',reason=str(error))
        return result, {}
    result['state']='COMPLETE'
    return result, files


def validate_arm(plan,protocol,arm,record):
    require(record['version']==read(PILOT/'preflight.json')['ollama']['version']
            and record['arm']==arm and record['protocol']==digest(protocol), 'different arm or runtime')
    rows=record['calls']
    require([row['name'] for row in rows]==ORDER[arm],'missing or extra request')
    used=elapsed(record['elapsed'])
    total=sum(elapsed(row['elapsed']) for row in rows)
    require(total<=used+1e-6,'inconsistent cumulative clock')
    calls, files=[],{}
    spent=0
    expired=False
    for row in rows:
        spent+=row['elapsed']
        state=row['state']
        if expired:
            require(state=='NOT_STARTED','request after deadline')
        if state=='NOT_STARTED':
            require(row['elapsed']==0 and (expired or used>=ARM_SECONDS), 'invalid unstarted request')
        if state in ('TIMEOUT','NOT_STARTED'):
            expired=True
        else:
            require(spent<=ARM_SECONDS,'late output cannot count')
        call, partial=decode(plan,row)
        require(not files.keys() & partial.keys(),'overlapping sources')
        calls.append(call)
        files.update(partial)
    require(used<=ARM_SECONDS+.05 or expired, 'arm exceeded its time budget')
    metrics=dict(wall_seconds=used,calls=calls,source=digest(files))
    for field in ('prompt_tokens','generated_tokens'):
        values=[r[field] for r in calls]
        metrics[field]=sum(values) if None not in values else None
    return metrics,files


def check_capture(folder,protocol):
    require('format' not in protocol or protocol['format']==2,'unsupported capture format')
    if protocol.get('format')==2:
        from tools.ollama_pair import committed
        for arm in ORDER:
            committed(folder,arm,protocol)
    else:
        # In the first trial a second process observed the exact files as written.
        proof=folder/'observed.jsonl'
        require(proof.is_file(),'missing independent observation')
        rows=[providers._decode(line) for line in proof.read_text().splitlines()]
        require([r['name'] for r in rows]==['controls','protocol','requirements','solo','team','sealed'],
                'incomplete capture record')
        for row in rows:
            data=(folder/(row['name']+'.json')).read_bytes()
            require(row['sha256']==hashlib.sha256(data).hexdigest(),'file changed after capture')


def inspect(folder):
    plan,protocol=load(folder)
    check_capture(folder,protocol)
    seals=read(folder/'sealed.json')
    require(set(seals)==set(ORDER),'missing seal')
    arms={}
    prior=None
    for arm in ORDER:
        record=read(folder/(arm+'.json'))
        require(digest(record)==seals[arm],'record changed after capture')
        for item in record['calls']:
            when=datetime.fromisoformat(item['started'])
            require(prior is None or when>=prior,'calls out of order')
            prior=when
        end=datetime.fromisoformat(record['finished'])
        require(end>=prior,'finish before last request')
        prior=end
        arms[arm]=validate_arm(plan,protocol,arm,record)
    return plan,arms


def score(plan,files,reference):
    """Use the same suite inventory even if an arm returns only one valid module."""
    jobs=plan['jobs']
    candidates={key:{f:files[f] for f in job['files']} for key,job in jobs.items()
                if set(job['files'])<=files.keys()}
    if candidates.keys()==jobs.keys():
        results=integrate(jobs,candidates,plan['final'])['suites']
    else:
        results={name+'/'+kind:run_suite(src,jobs[name][kind])
                 for name,src in candidates.items() for kind in ('public','private')}
    outcomes={}
    for label,expected in reference.items():
        row=results.get(label,{})
        valid=(row.get('runner_exit')==0 and same_inventory(row,expected)
               and not any(row[k] for k in ('skipped','unexpected','expected'))
               and len(row.get('failed_ids',[]))==row['failures']
               and len(row.get('error_ids',[]))==row['errors'])
        statuses={}
        for case in expected['ids']:
            status='NOT_TESTED'
            if valid:
                status=('ERROR' if case in row['error_ids'] else 'FAIL'
                        if case in row['failed_ids'] else 'PASS')
            statuses[case]=status
        if valid:
            require(len(statuses)==row['ran'] and
                    sum(s=='FAIL' for s in statuses.values())==row['failures'] and
                    sum(s=='ERROR' for s in statuses.values())==row['errors'], 'invalid case inventory')
        outcomes[label]=statuses
    counts=Counter(s for group in outcomes.values() for s in group.values())
    return dict(counts={k:counts[k] for k in ('PASS','FAIL','ERROR','NOT_TESTED')},
                cases=outcomes),results


def run(folder,arms,plan):
    controls=read(folder/'controls.json')
    jobs=plan['jobs']
    oracle={k:{f:(EVIDENCE/'reference'/f).read_text() for f in j['files']} for k,j in jobs.items()}
    for key,changes in [('baseline',{k:j['files'] for k,j in jobs.items()}),('reference',oracle)]:
        fresh=integrate(jobs,changes,plan['final'])
        saved=controls[key]
        require(saved['status']==fresh['status']==('PASS' if key=='reference' else 'FAIL')
                and set(saved['suites'])==set(fresh['suites']), 'control changed')
        for label,actual in fresh['suites'].items():
            old=saved['suites'][label]
            require(all(old[k]==actual[k] for k in ('ids','source','suite','failed_ids',
                        'error_ids','status','runner_exit','subtests')), 'control did not reproduce')
    summary,logs={},{}
    for arm,(metrics,files) in arms.items():
        stats,logs[arm]=score(plan,files,controls['reference']['suites'])
        summary[arm]={**metrics,**stats}
    return summary,logs


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--inspect',action='store_true')
    parser.add_argument('--rerun-trusted-code',action='store_true')
    parser.add_argument('--save-to',type=Path)
    args=parser.parse_args()
    plan,arms=inspect(args.folder)
    for arm,(metrics,files) in arms.items():
        print(arm,json.dumps(metrics,indent=2))
        if args.inspect:
            for name,source in files.items():
                print(name,source,sep='\n')
    if args.rerun_trusted_code:
        summary,logs=run(args.folder,arms,plan)
        if args.save_to:
            args.save_to.mkdir(exist_ok=False,parents=True)
            dump(args.save_to/'summary.json',summary)
            dump(args.save_to/'logs.json',logs)
        elif (args.folder/'scores/summary.json').exists():
            require(digest(summary)==digest(read(args.folder/'scores/summary.json')),
                    'replay differs from saved scores')
            print('All per-case outcomes reproduced.')
        for arm,entry in summary.items():
            print(arm,entry['counts'])
    else:
        print('No source executed.')


if __name__=='__main__':
    main()
