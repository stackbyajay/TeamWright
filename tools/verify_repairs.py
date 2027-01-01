"""Independent review gate and repeatable scoring for the sensor repair exercise."""
import argparse
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from aura.dialogue import read, lock_plan
from aura.intake import prepare
from aura.engineering import digest, require, same_inventory
from aura.manager import dispatch, dump, export
from aura.queue import Queue, handle
from tools.repair_sensor import PROOF, EVIDENCE, initial, extract, note, payload, feedback, prepare_project
from tools.score_pair import score, elapsed


def validate_submission(folder, plan, name, number, ticket):
    prefix=f'{name}-{number}'
    previous=read(folder/f'{name}-{number-1}.json')
    job=plan['jobs'][name]
    submitted=read(folder/(prefix+'.submitted.json'))
    receipt=read(folder/(prefix+'.receipt.json'))
    if number==1:
        anchor=read(EVIDENCE/'run/scores/logs.json')['solo'][name+'/public']
        require(feedback(previous['public'])==feedback(anchor),'changed opening observation')
    _,body=payload(job,name,number,previous)
    require(receipt['ticket']==ticket==submitted['proposal']['ticket']
            and receipt['name']==prefix and receipt['prior']==digest(previous['files'])
            and receipt['model_digest']==read(EVIDENCE/'run/protocol.json')['model_digest']
            and digest(body)==digest(receipt['request']), 'input, ticket or model changed')
    diagnosis,proposal=extract(receipt,job,ticket)
    require(digest(proposal)==digest(submitted['proposal']) and diagnosis==submitted['diagnosis'],
            'response differs from local model source')
    return submitted


def verify(folder,name,number,expected,reviewer):
    queue=Queue(folder/'run.db')
    state=queue.snapshot()
    task=state['tasks'][name]
    plan,_,_=initial()
    require(task['state']=='SUBMITTED' and task['attempt']==number
            and digest(plan['jobs'])==digest(state['plan']['jobs'])
            and digest(plan['final'])==digest(state['plan']['final']), 'changed assignment')
    submission=validate_submission(folder,plan,name,number,task['ticket'])
    require(handle(state,name)==submission['handle']==expected and
            task['proposal']==submission['proposal'], 'different reviewed submission')
    result=queue.check(name,reviewer,expected)
    require('public' in result, 'missing public outcome')
    record=dict(files=task['proposal']['files'],public=result['public'])
    dump(folder/f'{name}-{number}.json',record)
    dump(folder/f'{name}-{number}.review.json',result)
    note(folder,f'{name}-{number}','Independent review','Inspected exact submitted bytes',
         f'{name}-{number}.review.json',result['status'])
    report=dispatch(folder)
    print(name,number,result['status'],'mission',report['state'],'join ready',report['join_ready'])
    print({k:(v['state'],v['attempt']) for k,v in report['tasks'].items()})


def finish(folder,reviewer):
    queue=Queue(folder/'run.db')
    state=queue.snapshot()
    require(reviewer==state['plan']['organisation']['integration_reviewer'],'wrong reviewer')
    if all(task['state']=='VERIFIED' for task in state['tasks'].values()):
        plan,_,_=initial()
        for name,task in state['tasks'].items():
            submitted=validate_submission(folder,plan,name,task['attempt'],task['ticket'])
            require(handle(state,name)==submitted['handle'] and submitted['proposal']==task['proposal'],
                    'unrecognised model submission')
        if state['state']=='OPEN':
            queue.join(reviewer)
        state=queue.snapshot()
    require(state['state'] in ('READY_FOR_REVIEW','BLOCKED'), 'repair still active')
    dump(folder/'snapshot.json',state)
    if state['state']=='READY_FOR_REVIEW':
        collect(folder)
        export(folder)
    note(folder,'queue','Close repair run','No further permitted attempts','snapshot.json',state['state'])
    print('Queue status',state['state'])


def collect(folder):
    """Reconstruct fully tested stages. Never fill in an unexecuted attempt with old code."""
    plan,original,contract=initial()
    state=read(folder/'snapshot.json')
    scope=read(folder/'requirements.json')
    with TemporaryDirectory() as tmp:
        project=Path(tmp)/'source'
        prepare_project(project,contract)
        # Reconstruct the consent format that was actually presented.
        proposal,report=prepare(project,review='review_plan' in scope)
        expected=lock_plan(proposal,report,scope['agreement'])
    require(type(state['attempt_limit']) is int and state['attempt_limit']==2
            and type(state['cap']) is int and state['cap']==1
            and set(state['tasks'])==set(plan['jobs']) and
            digest(state['plan'])==state['plan_id']==digest(expected)
            and digest(scope)==digest(expected['scope']) and scope['goal']==scope['restatement']
            and scope['agreement']['source']=='operator' and len(scope['agreement']['turns'])==1,
            'unrecognised queue or tests')
    events=state['events']
    times=[elapsed(e['at']) for e in events]
    require(times==sorted(times) and times[0]>=datetime.fromisoformat(contract['at']).timestamp()
            and events[0]['action']=='CREATED' and events[0]['plan']==state['plan_id'],
            'invalid run timeline')
    inputs=[dict(original),{},{}]
    offset=1
    tickets=set()
    for name,job in plan['jobs'].items():
        task=state['tasks'][name]
        history=task['history']
        require(len(history)==task['attempt'] and len(history) in (1,2) and
                (len(history)==2 or history[-1]['status']=='PASS'),
                'attempt missing or not executed, cannot score a complete repair')
        builder=plan['organisation']['assignments'][name]['builder']
        passed=history[-1]['status']=='PASS'
        require(task['state']==('VERIFIED' if passed else 'BLOCKED') and
                task['builder']==builder and task['contributors']==[builder]*len(history),
                'task state or ownership mismatch')
        for i,row in enumerate(history,1):
            prefix=f'{name}-{i}'
            trail=events[offset:offset+4]
            require([e['action'] for e in trail]==['CLAIM','SUBMIT','CHECK','CHECKED'] and
                    all(e['task']==name for e in trail),'unverified or missing attempt')
            claim,submit,check,decision=trail
            offset+=4
            ticket=row['ticket']
            require(ticket==claim['ticket'] and ticket not in tickets and claim['attempt']==i
                    and claim['builder']==row['builder']==builder and row['reviewer']==check['reviewer']=='quality'
                    and decision['status']==row['status'] and submit['candidate']==row['candidate'],
                    'inconsistent handoff')
            tickets.add(ticket)
            submission=validate_submission(folder,plan,name,i,ticket)
            receipt=read(folder/(prefix+'.receipt.json'))
            start=datetime.fromisoformat(receipt['started']).timestamp()
            stop=datetime.fromisoformat(receipt['response']['created_at']).timestamp()
            require(claim['at']<=start<=stop<=start+receipt['elapsed']+.01<=submit['at']+.02
                    and stop+.02>=start+receipt['response']['total_duration']/1e9,
                    'request outside attempt')
            previous=read(folder/f'{name}-{i-1}.json')
            actual=read(folder/(prefix+'.json'))
            proposal=submission['proposal']
            require(submission['handle']==digest([state['id'],name,i,proposal])
                    and digest(row)==digest(read(folder/(prefix+'.review.json')))
                    and row['candidate']==digest(proposal['files']) and actual['files']==proposal['files']
                    and digest(actual['public'])==digest(row['public'])
                    and previous['files']=={f:inputs[i-1][f] for f in job['files']},'inconsistent history')
            if row['status']=='PASS':
                require(i==len(history) and task['ticket']==ticket and task['proposal']==proposal
                        and row['public']['status']==row['private']['status']=='PASS','wrong approval')
            else:
                require(row['status'] in ('FAIL','ERROR','TIMEOUT') and row['returned']==proposal
                        and row['status']==row.get('private',row['public'])['status'],'invalid rejection')
            inputs[i].update(proposal['files'])
        if len(history)==1:
            inputs[2].update({f:inputs[1][f] for f in job['files']})
        if not passed:
            require(task['ticket'] is None and 'proposal' not in task,'rejected code retained')
    blocked=[n for n,t in state['tasks'].items() if t['state']=='BLOCKED']
    if blocked:
        require(state['state']=='BLOCKED' and state['joins']==0 and 'integration' not in state
                and len(events)==offset+1 and events[-1]['action']=='STOPPED'
                and events[-1]['blocked']==blocked,'wrong closure after failed checks')
    else:
        join=state['integration']
        require(state['joins']==1 and [e['action'] for e in events[offset:]]==['JOIN','JOINED']
                and join['reviewer']==events[-2]['reviewer']=='quality'
                and join['candidate']==events[-1]['candidate']==digest(inputs[2])
                and join['status']==events[-1]['status'] and
                state['state']==('READY_FOR_REVIEW' if join['status']=='PASS' else 'BLOCKED'),
                'integration decision mismatch')
    return plan,inputs


def compare_checks(record, actual):
    keys=('ids','suite','failed_ids','error_ids','status','ran','errors','failures','subtests')
    require(all(record[k]==actual[k] for k in keys),'recorded checks disagree with replay')


def replay(folder,save=False):
    plan,stages=collect(folder)
    controls=read(EVIDENCE/'run/controls.json')['reference']['suites']
    frozen=read(PROOF/'baseline-inventory.json')
    report={}
    state=read(folder/'snapshot.json')
    for i,(stage,files) in enumerate(zip(('before','first','final'),stages,strict=True)):
        summary,logs=score(plan,files,controls)
        for k,row in logs.items():
            fixed=frozen['suites'][k]
            require(row['suite']==fixed['suite_digest'] and row['ids']==fixed['ids']
                    and same_inventory(row,controls[k]), 'test inventory changed')
        for name,task in state['tasks'].items():
            row=(task['history'][min(i,task['attempt'])-1] if i else read(folder/f'{name}-0.json'))
            compare_checks(row['public'],logs[name+'/public'])
            require(feedback(row['public'])==feedback(logs[name+'/public']),
                    'public observations differ from replay')
            if 'private' in row:
                compare_checks(row['private'],logs[name+'/private'])
        if i==2 and 'integration' in state:
            join=state['integration']
            require(set(join['suites'])==set(logs) and
                    (join['status']=='PASS')==all(r['status']=='PASS' for r in logs.values()),
                    'joined outcome disagrees with verification')
            for label,row in logs.items():
                compare_checks(join['suites'][label],row)
        if not save:
            saved=read(folder/(stage+'.suites.json'))
            require(set(logs)==set(saved),'missing saved suite')
            for label,row in logs.items():
                compare_checks(saved[label],row)
        if stage=='before':
            require(summary['cases']==frozen['baseline_cases'],'baseline did not reproduce')
        report[stage]=dict(source=digest(files),**summary)
        if save:
            dump(folder/(stage+'.suites.json'),logs)
        print(stage,summary['counts'])
    if save:
        dump(folder/'scores.json',report)
    else:
        require(digest(report)==digest(read(folder/'scores.json')),'replay changed a verdict')
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['verify','finish','replay'])
    parser.add_argument('folder',type=Path)
    parser.add_argument('--task',choices=['counter','gaps'])
    parser.add_argument('--attempt',type=int,choices=[1,2])
    parser.add_argument('--handle')
    parser.add_argument('--reviewer')
    parser.add_argument('--save',action='store_true')
    parser.add_argument('--trusted-code',action='store_true',required=True)
    args=parser.parse_args()
    if args.action=='verify':
        verify(args.folder,args.task,args.attempt,args.handle,args.reviewer)
    elif args.action=='finish':
        finish(args.folder,args.reviewer)
    else:
        replay(args.folder,args.save)
