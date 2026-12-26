"""Small, single-host, transactional scheduler. No network or persistent daemon."""
from __future__ import annotations

from contextlib import contextmanager
from graphlib import TopologicalSorter, CycleError
import json
from pathlib import Path
import os
import secrets
import tempfile
import sqlite3
import time
import sys

from .organisation import assemble, authorize
from .engineering import (check_sources, digest, inspect_proposal, integrate, packet,
                          require, same_inventory, verify)


def validate(manifest):
    jobs = manifest['jobs']
    require(0 < len(jobs) <= 12, 'expected 1..12 tasks')
    if 'organisation' in manifest:
        require(manifest['organisation'] == assemble(jobs), 'invalid reporting tree')
    scopes, edges = set(), {}
    check_sources(manifest['final'])
    checks = set(manifest['final'])
    for name, job in jobs.items():
        for field in ('files','public','private'):
            check_sources(job[field])
        checks.update(job['public'])
        checks.update(job['private'])
        needs = job['needs']
        require(isinstance(needs, list) and all(isinstance(n, str) for n in needs)
                and len(set(needs)) == len(needs) and set(needs) <= jobs.keys(),
                'unknown or duplicate dependency')
        require(not scopes.intersection(job['files']), 'duplicate module owner')
        scopes.update(job['files'])
        edges[name] = needs
    require(len(scopes) <= 32 and not scopes & checks, 'integration module collision')
    require(not {n[:-3] for n in scopes | checks} & sys.stdlib_module_names,
            'module collides with Python standard library')
    try:
        list(TopologicalSorter(edges).static_order())
    except CycleError as exc:
        raise ValueError('dependency cycle') from exc


def note(s, at, action, **fields):
    s['events'].append(dict(at=at, action=action, **fields))


def ready(s):
    tasks = s['tasks']
    if s['state'] != 'OPEN':
        return []
    return [key for key, t in tasks.items() if t['state'] == 'QUEUED'
            and all(tasks[d]['state'] == 'VERIFIED' for d in s['plan']['jobs'][key]['needs'])]


def check_location(path, plan):
    """A standalone fixture cannot replace an existing intake workspace."""
    if path.name == 'run.db' and 'agreement' not in plan.get('scope',{}):
        require(not any((path.parent/item).exists() for item in
                        ('project.json','turns','requirements.json','run.identity.json')),
                'restore the managed mission database')


def guard_start(root):
    """Distinguish interrupted approval from lost durable scheduling state."""
    for name in ('run.identity.json', 'outbox', 'proposals', 'evidence.json', 'candidate'):
        require(not (root/name).exists(), 'prior mission detected, restore the original run database')


def identity(s):
    return {k:s[k] for k in ('id','plan_id','cap','attempt_limit','protocol')}


def independent_worker(s, reviewer):
    """A named consumer cannot later review this mission's work."""
    require(all(e['worker'].casefold() != reviewer.strip().casefold()
                for e in s['events'] if e['action']=='PICKUP'), 'worker cannot review mission')


def worker_identity(s, name, worker):
    require(isinstance(worker,str) and worker and worker == worker.strip()
            and worker.isprintable() and len(worker) <= 128, 'invalid worker identifier')
    org = s['plan'].get('organisation')
    if org:
        reserved = (org['integration_reviewer'], org['assignments'][name]['reviewer'])
        require(worker.casefold() not in {role.strip().casefold() for role in reserved},
                'reviewer cannot pick up work')


def _new_attempt(task):
    task.pop('worker', None)
    task.update(ticket=secrets.token_hex(16), until=None)
    task['attempt'] += 1
    task['state'] = 'BUILDING'


def _retry(s, task, retryable):
    task['state'] = ('QUEUED' if retryable and task['attempt'] < s['attempt_limit']
                     else 'BLOCKED')
    task.pop('worker', None)
    task.update(until=None, ticket=None)
    previous = task.pop('proposal', None)
    if previous is not None:
        # Preserve the submitted bytes for audit. A retry packet still starts from
        # the original source and includes only public feedback.
        task['history'][-1]['returned'] = previous


def settle(s, at):
    if s['state'] != 'OPEN':
        return
    blocked = [k for k,t in s['tasks'].items() if t['state'] == 'BLOCKED']
    if blocked and not ready(s) and not any(t['state'] in ('BUILDING','SUBMITTED','CHECKING')
                                            for t in s['tasks'].values()):
        s['state'] = 'BLOCKED'
        note(s, at, 'STOPPED', blocked=blocked)


def handle(s, name):
    t = s['tasks'][name]
    return digest([s['id'], name, t['attempt'], t['proposal']])


def reconcile(s, at):
    if s['state'] == 'JOINING' and s['join_until'] <= at:
        s['state'] = 'OPEN' if s['joins'] < s['attempt_limit'] else 'BLOCKED'
        note(s, at, 'JOIN_EXPIRED', state=s['state'])
    if s['state'] != 'OPEN':
        return
    for key, task in s['tasks'].items():
        if task['state'] in ('BUILDING', 'CHECKING') and task['until'] <= at:
            note(s, at, 'EXPIRED', task=key, attempt=task['attempt'], stage=task['state'])
            if task['state'] == 'CHECKING':
                state = 'SUBMITTED' if task['checks'] < s['attempt_limit'] else 'BLOCKED'
                task.update(state=state, until=None, check_token=None)
            else:
                _retry(s, task, True)
    settle(s, at)


class Queue:
    def __init__(self, path, clock=time.time):
        self.path, self.clock = Path(path), clock

    def create(self, plan, *, cap=2, attempt_limit=3):
        validate(plan)
        require(type(cap) is int and 1 <= cap <= 4, 'cap must be 1..4')
        require(type(attempt_limit) is int and 1 <= attempt_limit <= 3, 'attempts must be 1..3')
        if 'organisation' in plan or 'scope' in plan:
            from .intake import rebuild
            from .dialogue import read
            scope = plan.get('scope',{})
            require(scope.get('approval')=='explicit' and 'agreement' in scope,
                    'present and confirm requirements before creating an organisational queue')
            require(scope['agreement'].get('attempt_limit',attempt_limit) == attempt_limit,
                    'attempt budget differs from approval')
            locked = read(self.path.parent/'requirements.json')
            require(digest(locked)==digest(scope), 'missing or changed requirements record')
            project = read(self.path.parent/'project.json')['project']
            expected = rebuild(project,dict(plan=plan,cap=cap))
            require(digest(expected)==digest(plan) and list(plan['jobs'])==list(expected['jobs']),
                    'approved project differs from queue inputs')
        check_location(self.path, plan)
        s = dict(id=secrets.token_hex(12), protocol=2, plan=plan, plan_id=digest(plan), state='OPEN',
                 tasks={k:dict(state='QUEUED', attempt=0, history=[], contributors=[]) for k in plan['jobs']},
                 cap=cap, attempt_limit=attempt_limit, joins=0, events=[])
        note(s, self.clock(), 'CREATED', plan=s['plan_id'])
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Publish only a fully initialised database, never a half-created run.
        with tempfile.TemporaryDirectory(dir=self.path.parent) as tmp:
            staging = Path(tmp)/'new.db'
            con = sqlite3.connect(staging)
            try:
                with con:
                    con.execute('CREATE TABLE mission (id INTEGER PRIMARY KEY, data TEXT NOT NULL)')
                    con.execute('INSERT INTO mission VALUES (1,?)', (json.dumps(s),))
            finally:
                con.close()
            managed = 'agreement' in plan.get('scope',{})
            if managed:
                guard_start(self.path.parent)
            os.link(staging,self.path)
            if managed:
                from .manager import dump
                dump(self.path.parent/'run.identity.json', identity(s))
        return s['id']

    @contextmanager
    def transaction(self):
        require(self.path.is_file(), 'missing run database')
        con = sqlite3.connect(self.path.resolve().as_uri()+'?mode=rw', timeout=10, uri=True)
        try:
            with con:
                con.execute('BEGIN IMMEDIATE')
                s = json.loads(con.execute('SELECT data FROM mission WHERE id=1').fetchone()[0])
                require(digest(s['plan']) == s['plan_id'], 'run manifest changed')
                check_location(self.path,s['plan'])
                if 'agreement' in s['plan'].get('scope',{}):
                    from .dialogue import read
                    locked = read(self.path.parent/'requirements.json')
                    require(digest(locked)==digest(s['plan']['scope']), 'requirements record changed')
                    marker = self.path.parent/'run.identity.json'
                    if s.get('protocol') == 2 or marker.exists() or 'attempt_limit' in locked['agreement']:
                        require(s.get('protocol') == 2 and s['cap']==locked['staffing']['cap']
                                and s['attempt_limit']==locked['agreement'].get('attempt_limit',s['attempt_limit']),
                                'wrong launch settings')
                        if not marker.exists() and s['state']=='OPEN' and s['joins']==0 and len(s['events'])==1:
                            # A crash between publication and the identity write is recoverable
                            # only while no ticket has ever been issued.
                            from .manager import dump
                            guard_start(self.path.parent)
                            require(s['events'][0]['action']=='CREATED' and s['events'][0]['plan']==s['plan_id']
                                    and list(s['tasks'])==list(s['plan']['jobs'])
                                    and all(t==dict(state='QUEUED',attempt=0,history=[],contributors=[])
                                            for t in s['tasks'].values()), 'not a pristine mission')
                            dump(marker,identity(s))
                        require(marker.is_file() and digest(read(marker)) == digest(identity(s)),
                                'wrong or missing mission identity, restore the original run')
                at = self.clock()
                reconcile(s, at)
                # Persist reconciliation even when the subsequent action is invalid.
                before = json.dumps(s)
                try:
                    yield s, at
                except (ValueError, KeyError):
                    con.execute('UPDATE mission SET data=? WHERE id=1', (before,))
                    con.commit()
                    raise
                settle(s, at)
                con.execute('UPDATE mission SET data=? WHERE id=1', (json.dumps(s),))
        finally:
            con.close()

    def snapshot(self):
        with self.transaction() as (s, _):
            return s

    def claim(self, name, builder, seconds=900):
        require(isinstance(builder, str) and builder.strip(), 'missing builder')
        require(type(seconds) is int and 1 <= seconds <= 3600, 'invalid lease')
        with self.transaction() as (s, at):
            require(s['state'] == 'OPEN' and name in ready(s), 'task unavailable')
            active = sum(t['state'] in ('BUILDING', 'CHECKING', 'SUBMITTED') for t in s['tasks'].values())
            require(active < s['cap'], 'concurrency cap')
            task = s['tasks'][name]
            authorize(s, name, 'builder', builder)
            _new_attempt(task)
            task.update(builder=builder, until=at+seconds)
            note(s, at, 'CLAIM', task=name, builder=builder, attempt=task['attempt'],
                 ticket=task['ticket'], until=task['until'])
            return packet(s['plan']['jobs'][name], task['ticket'], s['plan'].get('scope'))

    def pickup(self, name, builder, ticket, worker, *, seconds=None, generated=False):
        """Acknowledge one outstanding assignment before starting work.

        A worker may opt into a shorter lease. A delayed consumer cannot extend
        the original deadline or acknowledge a superseded outbox packet.
        """
        require(seconds is None or type(seconds) is int and 1 <= seconds <= 3600, 'invalid lease')
        with self.transaction() as (s, at):
            task = s['tasks'][name]
            require(s['state']=='OPEN' and task['state']=='BUILDING' and
                    task['ticket']==ticket and task['builder']==builder, 'stale or wrong assignment')
            authorize(s,name,'builder',builder)
            worker_identity(s,name,worker)
            if 'recommendation' in s['plan'].get('scope',{}):
                require((worker=='provider-'+name) == generated, 'reserved provider worker label')
            require('worker' not in task, 'assignment already picked up')
            require(not any(t['state']=='BUILDING' and t.get('worker','').casefold() == worker.casefold()
                            for t in s['tasks'].values()), 'worker already occupied')
            if seconds is not None:
                task['until'] = min(task['until'],at + seconds)
            task['worker'] = worker
            receipt = dict(worker=worker, ticket=ticket, task=name, builder=builder,
                           until=task['until'], attempt=task['attempt'])
            note(s,at,'PICKUP',**receipt)
            return receipt

    def fail_build(self, name, builder, ticket, failure, *, worker=None):
        """Consume a reservation with no submit-worthy output, retaining its failure."""
        require(failure in ('TIMEOUT','REQUEST_FAILED','INVALID_PROPOSAL'),'invalid build failure')
        with self.transaction() as (s, at):
            task=s['tasks'][name]
            require(s['state']=='OPEN' and task['state']=='BUILDING' and
                    ticket==task['ticket'] and builder==task['builder'] and
                    worker==task.get('worker'), 'stale build failure')
            note(s,at,'BUILD_FAILED',task=name,attempt=task['attempt'],ticket=ticket,
                 builder=builder,failure=failure)
            _retry(s,task,True)

    def submit(self, name, proposal, *, worker=None):
        with self.transaction() as (s, at):
            task = s['tasks'][name]
            require(s['state'] == 'OPEN' and task['state'] == 'BUILDING','inactive assignment')
            cid = inspect_proposal(s['plan']['jobs'][name], task['ticket'], proposal)
            require(worker == task.get('worker'), 'wrong worker for assignment')
            from .worker import check_origin
            check_origin(self.path.parent, s, name, worker, proposal)
            task.update(state='SUBMITTED', proposal=proposal, until=None, checks=0)
            task['contributors'].append(task['builder'].strip().casefold())
            note(s, at, 'SUBMIT', task=name, candidate=cid, worker=worker)
            return handle(s, name)

    def request_changes(self, name, reviewer, expected, reason):
        """A reviewed issue can require another attempt before running trusted tests."""
        require(isinstance(reason,str) and reason.strip() and len(reason)<=2048,'supply actionable feedback')
        with self.transaction() as (s, at):
            task = s['tasks'][name]
            require(s['state']=='OPEN' and task['state']=='SUBMITTED','nothing to review')
            authorize(s,name,'reviewer',reviewer)
            if 'organisation' in s['plan']:
                require(not any(t['state']=='CHECKING' for t in s['tasks'].values()),
                        'verifier already occupied')
            independent_worker(s,reviewer)
            require(reviewer.strip() and reviewer.strip().casefold() not in task['contributors'],
                    'distinct reviewer required')
            require(handle(s,name)==expected,'candidate changed')
            result = dict(status='CHANGES_REQUESTED',reason=reason.strip(),reviewer=reviewer,
                          ticket=task['ticket'],builder=task['builder'],execution='NOT_TESTED',
                          candidate=digest(task['proposal']['files']))
            task['history'].append(result)
            note(s,at,'CHECK',task=name,reviewer=reviewer)
            _retry(s,task,True)
            note(s,at,'CHECKED',task=name,status=result['status'])
            return result

    def check(self, name, reviewer, expected):
        with self.transaction() as (s, at):
            task = s['tasks'][name]
            require(s['state'] == 'OPEN' and task['state'] == 'SUBMITTED','nothing to verify')
            authorize(s, name, 'reviewer', reviewer)
            if 'organisation' in s['plan']:
                require(not any(t['state']=='CHECKING' for t in s['tasks'].values()),
                        'verifier already occupied')
            independent_worker(s,reviewer)
            require(handle(s, name) == expected, 'candidate changed')
            require(reviewer.strip() and reviewer.strip().casefold() not in task['contributors'],
                    'distinct reviewer required')
            active = sum(t['state'] in ('BUILDING','CHECKING') for t in s['tasks'].values())
            require(active < s['cap'], 'concurrency cap')
            token = secrets.token_hex(16)
            task['checks'] += 1
            task.update(state='CHECKING', check_token=token, until=at+180)
            note(s, at, 'CHECK', task=name, reviewer=reviewer)
        # Never hold a database write lock while Python tests execute.
        result = verify(s['plan']['jobs'][name], task['ticket'], task['proposal'],
                        builder=task['builder'], reviewer=reviewer)
        with self.transaction() as (current, at):
            t = current['tasks'][name]
            require(current['state'] == 'OPEN' and t['state'] == 'CHECKING'
                    and t['check_token'] == token, 'superseded check')
            t['history'].append(result)
            if result['status'] == 'PASS':
                t.update(state='VERIFIED', until=None)
            else:
                _retry(current, t, result['status'] in ('FAIL','ERROR','TIMEOUT'))
                if t['state']=='QUEUED' and len(t['history'])>=2:
                    from .repair import retry_advice
                    advice=retry_advice(current['plan']['jobs'][name],t,current['attempt_limit'])
                    if (advice and advice['outcome']=='NO_PROGRESS'
                            and advice['next_action']=='ESCALATE'):
                        t.update(state='BLOCKED',escalation='REPEATED_FAILED_IMPLEMENTATION')
            note(current, at, 'CHECKED', task=name, status=result['status'])
        return result

    def join(self, reviewer):
        with self.transaction() as (s, at):
            require(s['state'] == 'OPEN' and all(t['state'] == 'VERIFIED'
                    for t in s['tasks'].values()),'all tasks must be verified')
            authorize(s, None, 'join', reviewer)
            independent_worker(s,reviewer)
            require(reviewer.strip() and all(reviewer.strip().casefold() not in t['contributors']
                    for t in s['tasks'].values()), 'contributor cannot approve integration')
            token = secrets.token_hex(16)
            s['joins'] += 1
            s.update(state='JOINING', join_token=token, join_until=at+900)
            note(s, at, 'JOIN', reviewer=reviewer)
        changes = {k:v['proposal']['files'] for k,v in s['tasks'].items()}
        result = integrate(s['plan']['jobs'], changes, s['plan']['final'])
        for name, task in s['tasks'].items():
            for stage in ('public', 'private'):
                record = result.get('suites',{}).get(name + '/' + stage,{})
                if result['status']=='PASS' and not same_inventory(record, task['history'][-1][stage]):
                    result.update(status='BLOCKED', reason=name + '/' + stage + ' inventory mismatch')
        result['reviewer'] = reviewer
        with self.transaction() as (current, at):
            require(current['state'] == 'JOINING' and current['join_token'] == token,'join superseded')
            current.update(state='READY_FOR_REVIEW' if result['status']=='PASS' else 'BLOCKED',
                           integration=result)
            note(current, at, 'JOINED', status=result['status'], candidate=result['candidate'])
        return result

    def cancel(self):
        with self.transaction() as (s, at):
            require(s['state'] in ('OPEN','JOINING'), 'mission already closed')
            s['state'] = 'CANCELLED'
            for task in s['tasks'].values():
                if task['state'] != 'VERIFIED':
                    task.update(state='CANCELLED', until=None, ticket=None)
            note(s, at, 'CANCEL')
