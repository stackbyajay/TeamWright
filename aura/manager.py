"""Programme manager. Follow up on the queue, dispatch work and report exceptions."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from time import sleep

from .engineering import digest, packet, require
from .organisation import reports
from .queue import Queue, handle, ready
from .repair import retry_advice, GUIDANCE


def initialise(run, project, cap=None, *, answers=None, budget=None):
    from .dialogue import begin
    return begin(run, project, cap, answers=answers, budget=budget)


def dump(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(obj, indent=2) + '\n'
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as temp:
        staging = Path(temp.name)
        temp.write(data.encode())
    try:
        try:
            os.link(staging,path)
        except FileExistsError:
            require(path.read_bytes() == data.encode(), 'refuse to replace a different artifact')
    finally:
        staging.unlink(missing_ok=True)


def assignment(s, name):
    t = s['tasks'][name]
    require(t['state']=='BUILDING', 'no active assignment')
    body = packet(s['plan']['jobs'][name], t['ticket'], s['plan'].get('scope'))
    if t['history']:
        prev = t['history'][-1]
        feedback = prev.get('reason', prev['status'])
        advice=retry_advice(s['plan']['jobs'][name],t,s['attempt_limit'])
        if advice:
            action=advice['next_action']
            feedback+='\n'+action+' — '+GUIDANCE[action]
            if action in ('REBUILD_FROM_CONTRACT','TARGET_REMAINING','RESTORE_PASSING_CASES','RECHECK_CONTRACT'):
                body['files']=dict(prev['returned']['files'])
        if prev.get('public',{}).get('status') in ('FAIL','ERROR'):
            feedback += '\n' + prev['public']['log']
        body['brief'] += '\nPrior attempt: ' + feedback
    return body


def overview(s):
    org = s['plan']['organisation']
    tasks = {}
    occupied = sum(t['state'] in ('BUILDING','SUBMITTED','CHECKING') for t in s['tasks'].values())
    vacant = s['cap'] - occupied
    eligible = ready(s)
    for name, task in s['tasks'].items():
        a = org['assignments'][name]
        state = task['state']
        owner = a['builder']
        if state in ('SUBMITTED','CHECKING'):
            owner = a['reviewer']
        elif state in ('BLOCKED', 'QUEUED'):
            owner = a['manager']
        elif state in ('VERIFIED','CANCELLED'):
            owner = None
        task_info = dict(state=state, owner=owner, attempt=task['attempt'],
                         waiting_for=[n for n in s['plan']['jobs'][name]['needs']
                                      if s['tasks'][n]['state']!='VERIFIED'])
        task_info.update(builder=a['builder'], manager=a['manager'], reviewer=a['reviewer'],
                         attempts_left=s['attempt_limit']-task['attempt'])
        if state == 'QUEUED':
            if s['state'] != 'OPEN':
                task_info['wait_reason'] = 'MISSION_CLOSED'
            elif task_info['waiting_for']:
                task_info['wait_reason'] = 'DEPENDENCY'
            elif name not in eligible[:vacant]:
                task_info['wait_reason'] = 'CAPACITY'
            else:
                task_info['wait_reason'] = 'DISPATCH'
        elif state == 'BUILDING':
            task_info['worker'] = task.get('worker')
            task_info['wait_reason'] = 'WORKER' if task.get('worker') else 'PICKUP'
        elif state in ('SUBMITTED','CHECKING'):
            task_info['wait_reason'] = 'VERIFICATION'
        if task.get('escalation'):
            task_info['escalation'] = task['escalation']
        if task['history']:
            last = task['history'][-1]
            task_info['last_check'] = last.get('reason',last['status'])
            if state in ('QUEUED','BUILDING','BLOCKED'):
                advice=retry_advice(s['plan']['jobs'][name],task,s['attempt_limit'])
                if advice:
                    task_info['repair']=advice
        if task.get('until') is not None:
            task_info['lease_until'] = task['until']
        if state=='SUBMITTED':
            task_info['review_handle'] = handle(s,name)
        tasks[name] = task_info
    join_ready = s['state']=='OPEN' and all(t['state']=='VERIFIED' for t in tasks.values())
    decision = {'OPEN':('programme','Dispatch or follow assigned work'),
                'JOINING':('quality','Await integration evidence'),
                'BLOCKED':('chief','Resolve failed tasks or exhausted attempts'),
                'CANCELLED':(None,'No more work'),
                'READY_FOR_REVIEW':('human','Review the verified candidate')}[s['state']]
    reason = s.get('integration',{}).get('reason')
    if reason:
        decision = ('quality','Investigate failed integration suite ' + reason)
    elif join_ready:
        decision = ('quality','Run the combined checks')
    elif s['state']=='OPEN' and any(t['state']=='SUBMITTED' for t in tasks.values()):
        decision = ('quality','Inspect submitted changes')
    return dict(next_owner=decision[0], next_action=decision[1], integration_reason=reason,
                mission=s['id'], goal=s['plan']['goal'], state=s['state'],
                scope=s['plan'].get('scope'),
                tasks=tasks, groups=reports(s), eligible=eligible, join_ready=join_ready,
                dispatchable=eligible[:vacant], slots=dict(cap=s['cap'],occupied=occupied,free=vacant),
                progress=dict(verified=sum(t['state']=='VERIFIED' for t in tasks.values()),
                              total=len(tasks), expirations=sum(e['action']=='EXPIRED' for e in s['events'])),
                integration=s.get('integration',{}).get('status','NOT_TESTED'),
                last_event=s['events'][-1])


def dispatch(run):
    """Reserve eligible work up to capacity. Re-emit a lost packet on resume."""
    root = Path(run)
    q = Queue(root/'run.db')
    s = q.snapshot()
    if s['state']=='OPEN':
        for name in ready(s):
            assigned = s['plan']['organisation']['assignments'][name]
            try:
                scope = s['plan'].get('scope')
                minutes = scope['work'][name]['build_minutes'][1] if scope else 0
                q.claim(name,assigned['builder'],seconds=max(900, (minutes+5)*60))
            except ValueError as exc:
                if str(exc)=='task unavailable':
                    continue
                if str(exc)=='concurrency cap':
                    break
                raise
            s = q.snapshot()
        conflicts = []
        for name,t in s['tasks'].items():
            if t['state'] == 'BUILDING':
                body = assignment(s,name)
                try:
                    dump(root/'outbox'/f"{name}-{t['attempt']}.json",body)
                except (OSError,ValueError) as exc:
                    conflicts.append(f'{name}: {exc}')
        require(not conflicts, ', '.join(conflicts))
    return overview(q.snapshot())


def follow(run, rounds=1, interval=2):
    """Bounded follow-up loop. Never execute an inbound file automatically."""
    require(type(rounds) is int and 1 <= rounds <= 3600 and 1 <= interval <= 60,
            'provide 1..3600 rounds at 1..60 second intervals')
    previous = None
    for idx in range(rounds):
        status = dispatch(run)
        if status != previous:
            yield status
        previous = status
        if (status['state'] != 'OPEN' or status['join_ready']
                or any(t['state']=='SUBMITTED' for t in status['tasks'].values())):
            break
        if idx+1 < rounds:
            sleep(interval)


def export(run):
    root = Path(run)
    s = Queue(root/'run.db').snapshot()
    require(s['state']=='READY_FOR_REVIEW', 'no verified deliverable')
    combined = {name:text for t in s['tasks'].values() for name,text in t['proposal']['files'].items()}
    require(s['integration']['status']=='PASS' and s['integration']['candidate']==digest(combined),
            'integrated source mismatch')
    target = root/'candidate'
    target.mkdir(exist_ok=True)
    require({p.name for p in target.iterdir()} <= combined.keys(), 'unexpected candidate contents')
    for name,text in combined.items():
        path = target/name
        if not path.exists():
            with path.open('xb') as f:
                f.write(text.encode('utf-8'))
    require({p.name for p in target.iterdir()} == combined.keys() and
            all((target/n).read_bytes()==v.encode('utf-8') for n,v in combined.items()),
            'exported source differs')
    dump(root/'evidence.json', s)
    return overview(s)
