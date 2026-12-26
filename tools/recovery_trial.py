"""Exercise the pinned, trusted, offline build-report fixtures on a real POSIX queue."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import time

SCRIPT = Path(__file__).resolve()
ROOT = SCRIPT.parents[1]
sys.path.insert(0,str(ROOT))
from aura.audit import audit
from aura.dialogue import begin, read, respond
from aura.engineering import digest, require
from aura.intake import prepare
from aura.lead import delegation
from aura.manager import dispatch, dump, export, overview
from aura.queue import Queue, handle

PROJECT = ROOT/'examples/recovery'
STUDY = ROOT/'evidence/recovery-study'
SCOPE = '0e5c9b555ae13c4bc7c951f144fb8be437b15e4e06d89a1086770a667276758a'
FIXTURE = '53367710a0480d043fa8a6a67fe2a7772df978cba4728f8565bb33f06f5a8248'
SCENARIOS = ('positive','negative')
LEASE = 8


def preflight():
    approval = read(STUDY/'fixture.json')
    require(approval['source']=='fixture' and digest(approval['scope'])==approval['scope_id']==SCOPE,
            'changed recovery fixture')
    files = {p.relative_to(PROJECT).as_posix():p.read_text() for p in PROJECT.rglob('*')
             if p.is_file() and p.suffix in ('.md','.py','.json')}
    require(digest(files)==FIXTURE,'different fixture bytes')
    plan, report = prepare(PROJECT)
    require(report['status']=='AWAITING_CONFIRMATION' and not report['questions']
            and delegation(report)['first_after_confirmation']==['a','c']
            and list(plan['jobs'])==['a','b','c'] and plan['jobs']['b']['needs']==['a'],
            'unexpected delegation')
    return report


def event(action, **fields):
    return dict(action=action, at=time.time(), **fields)


def command(root, role, *args):
    return [sys.executable,'-I','-B',str(SCRIPT),'--trusted-code',str(root),role,*map(str,args)]


def child(root, role, *args):
    proc = subprocess.run(command(root,role,*args),check=True,capture_output=True,
                          text=True,timeout=90,env={'PATH':os.defpath})
    return json.loads(proc.stdout)


def refused(call, why):
    try:
        call()
    except ValueError as exc:
        require(why in str(exc),f'unexpected rejection: {exc}')
        return str(exc)
    raise ValueError('expected refusal: ' + why)


def submission(root, task, attempt):
    packet = read(root/'outbox'/f'{task}-{attempt}.json')
    name, = packet['files']
    version = 'negative' if task=='c' and root.name=='negative' else 'reference'
    return dict(ticket=packet['ticket'], files={name:(PROJECT/version/name).read_text()})


def build(root, task, attempt):
    q = Queue(root/'run.db')
    worker = f'worker-{task}-{attempt}'
    answer = submission(root,task,attempt)
    receipt = q.pickup(task,'engineer-'+task,answer['ticket'],worker,
                       seconds=LEASE if (task,attempt)==('a',1) else None)
    print(json.dumps(event('WORKER_READY',pid=os.getpid(),task=task,attempt=attempt,
                           deadline=receipt['until'])),flush=True)
    require(sys.stdin.readline()=='submit\n','controller stopped')
    return dict(review_handle=q.submit(task,answer,worker=worker))


@contextmanager
def worker(root, steps, task, attempt):
    with subprocess.Popen(command(root,'worker',task,attempt),stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE,text=True,env={'PATH':os.defpath}) as proc:
        try:
            require(select.select([proc.stdout],[],[],15)[0],'worker pickup timed out')
            mark = json.loads(proc.stdout.readline())
            require(mark['pid']==proc.pid and mark['task']==task and mark['attempt']==attempt
                    and mark['action']=='WORKER_READY', 'missing worker acknowledgement')
            steps.append(mark)
            yield proc
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=10)


def finish(root, steps, proc, task, attempt):
    q = Queue(root/'run.db')
    stdout,_ = proc.communicate(input='submit\n',timeout=15)
    require(proc.returncode==0,'worker could not submit')
    key = json.loads(stdout)['review_handle']
    state = q.snapshot()
    require(key==handle(state,task) and state['tasks'][task]['state']=='SUBMITTED',
            'unbound submitted source')
    refused(lambda:q.check(task,'engineer-'+task,key),'only')
    if task=='a':
        refused(lambda:q.claim('b','engineer-b'),'task unavailable')
    steps.append(child(root,'verify',task,attempt,key))


def verify(root, task, attempt, key):
    q = Queue(root/'run.db')
    current = q.snapshot()['tasks'][task]
    require(current['proposal']==submission(root,task,attempt) and current['attempt']==attempt,
            'unreviewed source')
    result = q.check(task,'quality',key)
    require(result['status']=='PASS','component failed')
    return event('VERIFIED',task=task,attempt=attempt,pid=os.getpid())


def join(root):
    q = Queue(root/'run.db')
    saved = q.snapshot()
    for task,t in saved['tasks'].items():
        require(t['proposal']==submission(root,task,t['attempt']), 'unreviewed integration input')
    result = q.join('quality')
    expected = 'PASS' if root.name=='positive' else 'FAIL'
    require(result['status']==expected,'unexpected combined result')
    return event('JOINED',status=result['status'],pid=os.getpid())


def start(root):
    q = Queue(root/'run.db')
    shown = begin(root,PROJECT)
    steps = [event('PRESENTED',pid=os.getpid(),queue_exists=q.path.exists(),
                   outbox_exists=(root/'outbox').exists())]
    require(not q.path.exists() and not (root/'outbox').exists()
            and shown['status']=='AWAITING_CONFIRMATION', 'preapproval work')
    # This simulated reply applies only to the offline recovery fixture.
    initial = respond(root,'yes',fixture=True,attempt_limit=2)
    require(initial['tasks']['b']['waiting_for']==['a'] and initial['slots']['occupied']==2,
            'wrong initial assignments')
    steps.append(event('DISPATCHED',pid=os.getpid(),waiting_for={'b':['a']}))
    with worker(root,steps,'a',1) as parser, worker(root,steps,'c',1) as renderer:
        early = refused(lambda:q.claim('b','engineer-b'),'task unavailable')
        ticket = read(root/'outbox/a-1.json')['ticket']
        duplicate = refused(lambda:q.pickup('a','engineer-a',ticket,'spare'),'already picked up')
        parser.kill()
        require(parser.wait(timeout=5)==-signal.SIGKILL, 'disposable worker did not terminate')
        steps.append(event('WORKER_KILLED',task='a',attempt=1,pid=parser.pid,
                           returncode=parser.returncode,early=early,duplicate=duplicate))
        finish(root,steps,renderer,'c',1)
    s = q.snapshot()
    require(s['tasks']['a']['state']=='BUILDING' and s['tasks']['b']['attempt']==0
            and s['tasks']['c']['state']=='VERIFIED','missed recovery window')
    return dict(mission=s['id'],scenario=root.name,steps=steps,completed=digest(s['tasks']['c']))


def recover(root):
    q = Queue(root/'run.db')
    steps = [event('RESTARTED',pid=os.getpid())]
    s = q.snapshot()
    a = s['tasks']['a']
    require(a['state']=='BUILDING' and a['attempt']==1 and a['worker']=='worker-a-1',
            'restart missed live lease')
    survivor = digest(s['tasks']['c'])
    require(dispatch(root)['tasks']['a']['attempt']==1,'reassigned before expiry')
    time.sleep(max(0, a['until']-time.time())+.02)
    view = dispatch(root)
    require(view['tasks']['a']['attempt']==2 and view['progress']['expirations']==1
            and view['tasks']['b']['wait_reason']=='DEPENDENCY', 'incorrect recovery')
    steps.append(event('REASSIGNED',task='a',attempt=2,ticket=read(root/'outbox/a-2.json')['ticket']))
    reason = refused(lambda:q.submit('a',submission(root,'a',1),worker='worker-a-1'),
                     'stale or wrong assignment')
    refused(lambda:q.fail_build('a','engineer-a',a['ticket'],'TIMEOUT',worker='worker-a-1'),
            'stale build failure')
    steps.append(event('STALE_REJECTED',task='a',attempt=1,ticket=a['ticket'],reason=reason))
    with worker(root,steps,'a',2) as parser:
        finish(root,steps,parser,'a',2)
    require(dispatch(root)['tasks']['b']['state']=='BUILDING','B was not released')
    with worker(root,steps,'b',1) as status:
        finish(root,steps,status,'b',1)
    require(digest(q.snapshot()['tasks']['c'])==survivor,'replayed independent task')
    refused(lambda:q.join('engineer-b'),'only')
    steps.append(child(root,'join'))
    rejection = refused(lambda:q.join('quality'),'all tasks must be verified')
    steps.append(event('SECOND_JOIN_REJECTED',reason=rejection))
    final = q.snapshot()
    require(final['joins']==1,'unexpected number of integrations')
    if root.name=='positive':
        export(root)
        audit(PROJECT,root)
    else:
        require(final['state']=='BLOCKED' and final['integration']['reason']=='integrated'
                and final['integration']['suites']['integrated']['failures']==1,
                'negative control did not isolate the integration failure')
        refused(lambda:export(root),'no verified deliverable')
        dump(root/'evidence.json',final)
    return dict(steps=steps,mission=s['id'],completed=survivor,state=final['state'])


def run(target):
    target.mkdir(parents=True,exist_ok=False)
    states = {}
    for scenario in SCENARIOS:
        root = target/scenario
        first = child(root,'start')
        pid = first['steps'][0]['pid']
        first['steps'].append(event('COORDINATOR_STOPPED',pid=pid))
        second = child(root,'recover')
        require(first['mission']==second['mission'] and first['completed']==second['completed'],
                'replaced mission or changed survivor')
        first['steps'].extend(second['steps'])
        dump(root/'trace.json',first)
        states[scenario]=second['state']
    return states


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--trusted-code',action='store_true',required=True)
    cli.add_argument('root',type=Path)
    cli.add_argument('role',nargs='?',default='run',choices=['run','start','recover','worker','verify','join'])
    cli.add_argument('args',nargs='*')
    a = cli.parse_args()
    preflight()
    root = a.root.resolve()
    require(a.role=='run' or root.name in SCENARIOS,'unknown scenario')
    if a.role in ('worker','verify'):
        task, attempt, *rest = a.args
        require(task in ('a','b','c') and attempt in ('1','2'), 'invalid work')
        result = (build(root,task,int(attempt)) if a.role=='worker'
                  else verify(root,task,int(attempt),*rest))
    else:
        result = {'run':run,'start':start,'recover':recover,'join':join}[a.role](root)
    print(json.dumps(result))


if __name__=='__main__':
    try:
        main()
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.stderr or f'{exc.cmd} failed')
