"""An approved one-way handoff between two installed local Ollama models."""
import argparse
import hashlib
import json
from pathlib import Path
import time

from . import benchmark as b, knowledge, onboarding, profiles, providers, resource, routing
from . import transfer_checks as checks, workforce
from .dialogue import read, timestamp
from .engineering import digest, require

PROJECT, EMPLOYEE = 'lark', 'engineer'
SYSTEM = 'Use only the supplied project facts. Follow the requested JSON format exactly.'


def _spec(first,second,models):
    require(first['model']!=second['model'] and models[0]['digest']!=models[1]['digest'],
            'the transfer requires distinct local models')
    return dict(version=checks.VERSION,profiles=[first,second],models=models,project=PROJECT,
                employee=EMPLOYEE,requests=5,attempts=1,system=SYSTEM,
                phases=['original-induction','record','control','new-induction','apply'],
                administrative_fact=checks.ADMIN,source=checks.SOURCE,application=checks.APPLICATION,
                onboarding_instructions=onboarding._INSTRUCTIONS,
                verifier=hashlib.sha256(Path(checks.__file__).read_bytes()).hexdigest())


def plan(first,second):
    return _spec(first,second,[b._server(first),b._server(second)])


def _task(config,name,facts):
    prompt = checks.SOURCE if name=='record' else checks.APPLICATION
    message = 'Project facts\n'+'\n'.join(facts)+'\n\n'+prompt
    body = providers._decode(providers._chat_payload(config,SYSTEM,message,'json'))
    body['options'].update(seed=51,num_ctx=2048)
    return dict(task=name,body=body)


def _raw(row):
    if row['status']=='RETURNED' and row['reply']['done_reason']=='stop':
        return row['reply']['message']['content']
    return None


def _result(rows):
    steps = {row['task']:row for row in rows}
    ok = lambda n: steps.get(n,{}).get('status')=='PASS'
    result = dict(status='BLOCKED',requests=len(rows),source_induction=ok('original-induction'),
                  handoff='NOT_TESTED',control='NOT_TESTED',recall=ok('new-induction'),
                  application='NOT_TESTED',applied_points=None)
    if 'record' in steps:
        try:
            checks.handoff(_raw(steps['record']))
            result['handoff'] = 'PASS'
        except ValueError:
            result['handoff'] = 'UNVERIFIED' if _raw(steps['record']) is None else 'FAIL'
    for name,key in [('control','control'),('apply','application')]:
        if name in steps:
            row = steps[name]
            result[key] = checks.grade(_raw(row))['status'] if _raw(row) is not None else 'UNVERIFIED'
    if result['application'] in ('PASS','FAIL','MISSING'):
        result['applied_points'] = 10 if result['application']=='PASS' else 0
        result['status'] = 'INCONCLUSIVE' if result['control']!='MISSING' else (
            'PASS' if result['application']=='PASS' else 'FAIL')
    return result


def _published(db,owner,raw):
    text = checks.handoff(raw)
    proposal = knowledge.propose(db,PROJECT,'calibration','handoff',text,
              author=EMPLOYEE,employee_id=EMPLOYEE,epoch=owner['epoch'],source=digest(raw))
    knowledge.review(db,proposal['id'],'verifier')
    return proposal['id']


def run(folder,approval):
    lock = read(folder/'lock.json')
    spec = lock['plan']
    require(approval==lock['id']==digest(spec),'confirm this exact transfer')
    first,second = spec['profiles']
    require(spec==plan(first,second),'transfer inputs changed')
    b.write(folder/'approved.json',dict(lock=approval,at=timestamp()))
    store = folder/'team.sqlite'
    workforce.create(store)
    rows = []
    with workforce.connection(store,write=True) as db:
        original = workforce.enrol(db,PROJECT,EMPLOYEE,routing.describe(first,['calibration']))
        note = knowledge.propose(db,PROJECT,'admin','decision',checks.ADMIN,
                                 author='lead',source='LARK assignment')
        knowledge.review(db,note['id'],'verifier')
        onboarding.exam(db,PROJECT,checks.ADMIN_EXAM,author='lead',reviewer='verifier')

    def reserve(name,idx):
        require(spec['phases'][len(rows)]==name and b._server(spec['profiles'][idx])==spec['models'][idx],
                'unexpected request or model changed')
        b.write(folder/(name+'.start'),dict(task=name,lock=approval,model=spec['models'][idx],at=timestamp()))

    def record(row):
        b.write(folder/(row['task']+'.json'),row)
        rows.append(row)
        print(row['task'],row['status'],round(row['seconds'],2),flush=True)
        return row

    def examine(idx):
        name = ('original-induction','new-induction')[idx]
        reserve(name,idx)
        start = time.monotonic()
        proof = onboarding._attempt(store,PROJECT,EMPLOYEE,spec['profiles'][idx],
                                    approved=True,measure_recall=idx==1)
        record(dict(task=name,status=proof['status'],proof=proof,seconds=time.monotonic()-start))
        return proof

    def request(name,idx,binding,proof):
        config = spec['profiles'][idx]
        with resource.admission(dict(project_id=PROJECT,roster={EMPLOYEE:'core'}),EMPLOYEE):
            with workforce.connection(store) as db:
                current = workforce.snapshot(db,PROJECT,[EMPLOYEE])
                member = current['employees'][EMPLOYEE]
                require(member['id']==binding and member['fingerprint']==digest(config),
                        'employee changed')
                if name=='control':
                    # A pre-induction measurement only. Never dispatch work or award credit.
                    require(member['proof'] is None,'control must precede replacement induction')
                    facts = [checks.ADMIN]
                else:
                    facts = [n['text'] for n in current['public']]
                    expected = [checks.ADMIN]
                    if name=='apply':
                        # Only this frozen benchmark measures application separately.
                        # The preceding recall proof cannot be used for real work.
                        history = onboarding._events(db)
                        context = onboarding._context(db,history,PROJECT,EMPLOYEE)
                        require(member['proof'] is None and context and context[2]==checks.HANDOFF_EXAM
                                and proof['identity']==context[0] and proof['status']=='PASS'
                                and history[-1]['id']==proof['id'],
                                'expected the current benchmark recall measurement')
                        expected.append(checks.handoff(_raw(rows[1])))
                    else:
                        require(member['proof'] and member['proof']==proof['id'],'no current induction')
                    require(facts==expected,'unapproved knowledge in packet')
                task = _task(config,name,facts)
                reserve(name,idx)
                row = b._call(task,config)
                return record(dict(row,request=task['body']))

    proof = examine(0)
    if proof['status']=='PASS':
        reply = request('record',0,original['id'],proof)
        if _result(rows)['handoff']=='PASS':
            with workforce.connection(store,write=True) as db:
                require(onboarding.ready(db,PROJECT,EMPLOYEE)==proof['id'],
                        'source induction changed before handoff approval')
                uid = _published(db,original,_raw(reply))
                switch = workforce.switch(db,PROJECT,EMPLOYEE,second,previous=original['id'],
                                          handoff_id=uid,trial_skills=['calibration'])
                require(onboarding.ready(db,PROJECT,EMPLOYEE) is None,'prior induction leaked')
                member = workforce.current(db,PROJECT,EMPLOYEE)
                require(not workforce._credits(db,PROJECT,{EMPLOYEE:member}),'qualification leaked')
                onboarding.exam(db,PROJECT,checks.HANDOFF_EXAM,author='lead',reviewer='verifier')
            b.write(folder/'transition.json',switch)
            request('control',1,switch['id'],None)
            new = examine(1)
            if new['status']=='PASS':
                request('apply',1,switch['id'],new)
    summary = _result(rows)
    b.write(folder/'receipt.json',dict(lock=approval,rows=digest(rows),summary=summary))
    return summary


def verify(folder):
    lock = read(folder/'lock.json')
    spec = lock['plan']
    require(lock['id']==digest(spec)==read(folder/'approved.json')['lock']
            and spec==_spec(*spec['profiles'],spec['models']),'transfer plan changed')
    count = len(list(folder.glob('*.start')))
    require(1<=count<=5,'unexpected transfer call count')
    rows = []
    with workforce.connection(folder/'team.sqlite') as db:
        history = onboarding._events(db)
        require(len(history)==(6 if count>=4 else 3),'unexpected induction history')
        for index,name in enumerate(spec['phases'][:count]):
            generation = 1 if index<2 else 2
            config = spec['profiles'][generation-1]
            member = workforce.binding(db,PROJECT,EMPLOYEE,generation)
            marker = read(folder/(name+'.start'))
            row = read(folder/(name+'.json'))
            require(marker['task']==name==row['task'] and marker['lock']==lock['id']
                    and member['fingerprint']==digest(config)
                    and marker['model']==spec['models'][generation-1],'unexpected model or task')
            if index in (0,3):
                exam,started,proof = history[index:index+3]
                require(exam['questions']==(checks.ADMIN_EXAM if index==0 else checks.HANDOFF_EXAM)
                        and proof['identity']['exam']==exam['id'] and started['id']==proof['attempt']
                        and proof['identity']['binding']==member['id'] and proof['status']==row['status']
                        and row['proof']=={k:v for k,v in proof.items() if k not in ('at','nonce')},'induction changed')
            else:
                facts = [checks.ADMIN]
                if name=='apply':
                    facts.append(checks.handoff(_raw(rows[1])))
                require(row['request']==_task(config,name,facts)['body'],'transfer prompt changed')
                if row['status']=='RETURNED':
                    raw = row['reply']
                    providers._reported_model(raw,config,None)
                    if raw['done_reason']=='stop':
                        providers._content(raw,'ollama')
                    require(raw['done'] is True and raw['message']['role']=='assistant'
                            and 0<row['seconds']<300 and 0<raw['eval_count']<=256,'invalid reply')
            rows.append(row)
        result = _result(rows)
        expected = 1 if not result['source_induction'] else (2 if result['handoff']!='PASS' else
                    (5 if result['recall'] else 4))
        require(count==expected,'missing or extra attempt')
        if count>=4:
            event = read(folder/'transition.json')
            first = workforce.binding(db,PROJECT,EMPLOYEE,1)
            last = workforce.current(db,PROJECT,EMPLOYEE)
            notes = knowledge.snapshot(db,PROJECT)
            require(event==workforce.switch_receipt(last)
                    and last['id']==event['id']==member['id'] and last['previous']==first['id']
                    and last['transition']['generation']==notes['generation']
                    and len(notes['public'])==2 and len(workforce._history(db))==2
                    and notes['public'][1]['employee_id']==EMPLOYEE
                    and notes['public'][1]['reviewer']=='verifier'
                    and notes['public'][1]['kind']=='handoff'
                    and event['previous']==first['id'] and last['transition']==event['transition']
                    and last['transition']['revision']==notes['revision'] and event['transferred_qualifications']==0
                    and notes['public'][1]['id']==last['transition']['handoff_id']
                    and [r['text'] for r in notes['public']]==[checks.ADMIN,checks.handoff(_raw(rows[1]))]
                    and not workforce._credits(db,PROJECT,{EMPLOYEE:last}),'handoff evidence changed')
    require(read(folder/'receipt.json')==dict(lock=lock['id'],rows=digest(rows),summary=result),
            'transfer record changed')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='mode',required=True)
    for name in ('plan','run','verify'):
        cmd = sub.add_parser(name)
        cmd.add_argument('folder',type=Path)
        if name=='plan':
            cmd.add_argument('--config',type=Path,required=True)
        if name=='run':
            cmd.add_argument('--approve',required=True)
    a = parser.parse_args()
    if a.mode=='plan':
        spec = plan(*(profiles.selected(a.config,name)[1] for name in ('original','replacement')))
        print(b.lock(a.folder,spec))
        return
    if a.mode=='run':
        run(a.folder,a.approve)
    print(json.dumps(verify(a.folder),indent=2))


if __name__=='__main__':
    main()
