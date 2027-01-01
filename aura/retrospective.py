"""Observe a locked design without expiring work. Keep operator lessons outside the queue."""
from contextlib import closing
import json
from math import isfinite
from pathlib import Path
import sqlite3
import time

from .dialogue import read, timestamp
from .engineering import digest, require, unique_object
from .intake import ensure_current
from .progress import progress
from .queue import identity
from .supervision import supervision


def _number(value):
    return type(value) in (int, float) and 0 <= value < 1e13 and isfinite(value)


def _text(value, maximum=1024):
    return (type(value) is str and value.isprintable() and bool(value.strip())
            and len(value) <= maximum and value == value.strip())


def _snapshot(root):
    # Queue.snapshot() also reconciles expired leases. A study must never do this.
    uri = (root / 'run.db').resolve().as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        row = db.execute('SELECT data FROM mission WHERE id=1').fetchone()
    require(row, 'missing mission')
    state = json.loads(row[0], object_pairs_hook=unique_object)
    scope = state['plan'].get('scope', {})
    require('recommendation' in scope and scope['status'] == 'ACCEPTED'
            and state['attempt_limit'] == 1 and scope['approval'] == 'explicit'
            and list(state['tasks']) == list(state['plan']['jobs'])
            and digest(state['plan']) == state['plan_id']
            and digest(identity(state)) == digest(read(root / 'run.identity.json'))
            and digest(scope) == digest(read(root / 'requirements.json')),
            'restore the original approved design and mission identity')
    from .peer_review import validate_history
    validate_history(state)
    events = state['events']
    require(events and events[0]['action'] == 'CREATED' and events[0]['plan'] == state['plan_id']
            and all(_number(e['at']) for e in events)
            and all(a['at'] <= b['at'] for a, b in zip(events, events[1:])),
            'invalid or reversed event clock')
    # A verified result alone does not establish when integration began.
    joins = [e for e in events if e['action'] in ('JOIN', 'JOINED', 'JOIN_EXPIRED')]
    record = state.get('integration')
    if joins or state['joins'] or record is not None or state['state'] in ('JOINING','READY_FOR_REVIEW'):
        close = ('JOINED' if record is not None else
                 {'JOINING':None, 'BLOCKED':'JOIN_EXPIRED', 'CANCELLED':'CANCEL'}.get(state['state']))
        suffix = ['JOIN', close] if close else ['JOIN']
        require(state['joins'] == 1 and (close or state['state'] == 'JOINING')
                and [e['action'] for e in joins] == [k for k in suffix if k!='CANCEL']
                and [e['action'] for e in events[-len(suffix):]] == suffix
                and joins[0].get('reviewer') == state['plan']['organisation']['integration_reviewer']
                and all(t['state']=='VERIFIED' for t in state['tasks'].values()),
                'missing or inconsistent JOIN evidence')
        if record is not None:
            require(joins[-1].get('status') == record['status']
                    and joins[-1].get('candidate') == record['candidate'],
                    'inconsistent JOINED evidence')
    return state


def _variance(seconds, bounds):
    low, high = bounds
    return 'EARLY' if seconds < low*60 else 'LATE' if seconds > high*60 else 'ON_TIME'


def _elapsed(start, end):
    if start is None or end is None:
        return None
    require(end >= start, 'inconsistent event timestamps')
    return round(end - start, 6)


def _task(root, state, name, info, board, end):
    scope = state['plan']['scope']
    job = scope['work'][name]
    bounds = job['build_minutes']
    task = state['tasks'][name]
    events = [e for e in state['events'] if e.get('task') == name]
    stage = info['stage']
    route = scope['recommendation'].get('routing', {}).get('assignments', {}).get(name)
    kind = route.get('kind') if route else None
    simulated = scope['agreement']['source']=='demo_replay'
    mode = 'FIXTURE' if simulated or kind=='custom' else 'PROVIDER' if kind else 'MANUAL'
    from .investigate83 import tool_task
    deterministic=tool_task(scope['recommendation'].get('compute',{}),name)
    if deterministic:
        mode='TOOL'
    row = dict(module=scope['recommendation']['basis'][name]['module'], mode=mode,
               manager=job['manager'], estimate_minutes=bounds, stage=stage,
               waiting_for=info['waiting_for'], blocked_by=info.get('blocked_by', []),
               outcome='UNVERIFIED', actual_seconds=None)
    if name in board['evidence_gaps'] or not board['approval_current']:
        return row
    times = {e['action']:e['at'] for e in events}
    chain = ['CLAIM', 'PICKUP', 'SUBMIT', 'CHECK', 'CHECKED']
    sequence = [e['action'] for e in events if e['action'] in chain]
    require(sequence == [k for k in chain if k in times]
            and ('CLAIM' in times) == bool(task['attempt'])
            and ('CHECKED' not in times or 'CHECK' in times)
            and ('CHECK' not in times or 'SUBMIT' in times)
            and (task['state'] != 'VERIFIED' or 'CHECKED' in times),
            'missing, duplicate or misordered timing evidence')
    evidence = {e['action']:e for e in events}
    worker = evidence.get('PICKUP', {}).get('worker')
    require(('PICKUP' not in evidence or
             ('CLAIM' in evidence and _text(worker, 128)
              and evidence['PICKUP']['ticket'] == evidence['CLAIM']['ticket']
              and evidence['PICKUP']['builder'] == evidence['CLAIM']['builder'] == job['builder']))
            and ('SUBMIT' not in evidence or
                 ('worker' in evidence['SUBMIT'] and evidence['SUBMIT']['worker'] == worker))
            and (task['state'] in ('BLOCKED', 'CANCELLED') or task.get('worker') == worker),
            'missing PICKUP or inconsistent submission worker')
    reviewer = job['reviewer']
    if task['history'] and task['history'][0]['status'] == 'CHANGES_REQUESTED':
        from .peer_review import owners
        # _snapshot already replayed the rejection and the returned source.
        actor = task['history'][0]['reviewer']
        if actor in owners(state):
            reviewer = actor
    require(('CHECK' not in evidence or evidence['CHECK'].get('reviewer') == reviewer)
            and len(task['history']) == int('CHECKED' in evidence)
            and ('CHECKED' not in evidence or
                 (evidence['CHECKED'].get('status') == task['history'][0]['status']
                  and (evidence['CHECKED']['status']=='PASS') == (task['state']=='VERIFIED'))),
            'missing or contradictory CHECKED evidence')
    first = state['events'][0]['at']
    parents = [e['at'] for e in state['events'] if e['action'] == 'CHECKED'
               and e['task'] in job['needs'] and e['status'] == 'PASS']
    ready = max(parents, default=first) if len(parents) == len(job['needs']) else None
    claim, pickup, submit, check, checked = (times.get(k) for k in chain)
    # Build window follows the approved submit milestone. An operator inspecting a
    # proposal can delay submission. Do not attribute that wait to the provider.
    stopped = times.get('BUILD_FAILED', times.get('EXPIRED', end))
    start = pickup if pickup is not None else claim
    finish = submit if submit is not None else stopped
    elapsed = _elapsed(start, finish) if (submit is not None or pickup is not None) else None
    provider = None
    token = task.get('receipt_id')
    binding = None
    # Older unrouted submissions are checked against their packet and proposal
    # by supervision, but the queue never pinned the original receipt digest.
    if token or (not route and submit is not None and worker == 'provider-' + name):
        receipt = read(root / 'receipts' / (name + '-1.json'))
        require((not token or digest(receipt) == token) and _number(receipt['elapsed_seconds'])
                and receipt['task']==name and receipt['worker']==worker
                and receipt['ticket']==evidence['CLAIM']['ticket'], 'changed timing receipt')
        provider = receipt['elapsed_seconds']
        binding = 'BOUND' if token else 'UNBOUND'
        row['mode'] = 'TOOL' if deterministic else ('FIXTURE' if simulated or receipt['provider']=='custom' else 'PROVIDER')
    elif not route and not simulated and worker == 'provider-' + name:
        # An unconfirmed custom adapter may still be running.
        row['mode'] = 'UNKNOWN'
    row.update(dependency_seconds=_elapsed(first, end if ready is None else ready),
               dispatch_wait_seconds=_elapsed(ready, claim if claim is not None else end),
               pickup_wait_seconds=_elapsed(claim, pickup if pickup is not None else
                                            stopped if submit is None else None),
               provider_seconds=provider, receipt_binding=binding, actual_seconds=elapsed,
               review_wait_seconds=_elapsed(submit, check if check is not None else stopped),
               review_seconds=_elapsed(check, checked if checked is not None else stopped),
               receipt_id=token, event_id=digest(events),
               incident=next((a['reason'] for a in board['escalations'] if a['task'] == name), None))
    if task['state'] == 'CANCELLED':
        outcome = 'CANCELLED'
    elif task['state'] == 'BLOCKED':
        outcome = 'FAILED'
    elif row['blocked_by']:
        outcome = 'BLOCKED'
    elif task['state'] == 'VERIFIED':
        require(name in board['preserved'] and board['tasks'][name]['review'] == 'PASS',
                'unverified component')
        outcome = _variance(elapsed, bounds)
    elif task.get('until') is not None and end >= task['until']:
        outcome = 'STALLED'
        row['incident'] = 'LEASE_DUE_FOR_RECONCILIATION'
    elif submit is None and elapsed is not None and elapsed > bounds[1]*60:
        outcome = 'OVERRUN'
    else:
        target = 'submit' if submit is None else 'verified'
        if ((submit is not None or pickup is None)
                and end - first > scope['high']['schedule'][name][target]*60):
            outcome = 'STALLED'
        else:
            outcome = 'REVIEW_PENDING' if submit is not None else (
                'IN_PROGRESS' if pickup is not None else 'NOT_STARTED')
    # Scheduling slippage can coexist with fast execution after a late pickup.
    schedule = scope['high']['schedule'][name]
    submit_delay = max(0, round(finish-first-schedule['submit']*60, 6))
    review_delay = None
    if submit is not None:
        observed = checked if checked is not None else stopped
        review_delay = max(0, round(observed-first-schedule['verified']*60, 6))
    row.update(submit_delay_seconds=submit_delay, review_delay_seconds=review_delay,
               schedule_delay_seconds=max(submit_delay, review_delay or 0))
    row['outcome'] = outcome
    return row


_PROMPTS = {
    'UNVERIFIED': 'Restore the original evidence before interpreting performance.',
    'EARLY': 'What reduced the work? Confirm comparable scope and checks before reusing this finding.',
    'LATE': 'What delayed completion, why was it missed, and what should change?',
    'BLOCKED': 'Identify the blocking dependency and why it was not anticipated.',
    'FAILED': 'Separate the recorded failure from its suspected cause. What should change?',
    'OVERRUN': 'Report progress, the blocker and the revised outlook. Keep the approved limits.',
    'STALLED': 'Check the waiting stage, owner and lease. A missed milestone alone cannot prove a stall.'
}


def report(run, *, now=None, register=None):
    """Read one queue generation. Forecast variance alone cannot change a ticket."""
    root = Path(run)
    state = _snapshot(root)
    scope = state['plan']['scope']
    first, last = state['events'][0]['at'], state['events'][-1]['at']
    observed = time.time() if now is None else now
    require(_number(observed) and observed >= last, 'observation precedes latest event')
    end = observed if state['state'] in ('OPEN', 'JOINING') else last
    view = progress(root, state=state)
    board = view.get('supervision')
    if board is None:
        ensure_current(root, state)
        board = supervision(root, state, view)
    plan = scope['recommendation']
    management = plan.get('management', {})
    project_id = plan.get('project_id', management.get('project_id'))
    if management:
        require(project_id == management['project_id'], 'project identity differs from approved roster')
    if project_id is None:
        project_id = 'p' + digest([scope['goal'], read(root/'project.json')['project']])[:63]
    require(_text(project_id, 128), 'invalid project identity')
    tasks = {key:_task(root, state, key, info, board, end)
             for key, info in view['tasks'].items()}
    minutes = sorted(scope[k]['elapsed_minutes'] for k in ('low', 'high'))
    elapsed = _elapsed(first, end)
    if not board['approval_current'] or board['evidence_gaps'] or board['integration']['status'] == 'UNVERIFIED':
        verdict = 'UNVERIFIED'
    elif state['state'] == 'READY_FOR_REVIEW' and board['integration']['status'] == 'PASS':
        verdict = _variance(elapsed, minutes)
    elif state['state'] == 'BLOCKED':
        verdict = 'FAILED'
    elif state['state'] == 'CANCELLED':
        verdict = 'CANCELLED'
    else:
        verdict = 'OVERRUN' if elapsed > 60*minutes[1] else 'IN_PROGRESS'
    modes = {v['mode'] for v in tasks.values()}
    mode = next(iter(modes)) if len(modes)==1 else 'MIXED'
    whole = dict(outcome=verdict, estimate_minutes=minutes, actual_seconds=elapsed, mode=mode,
                 manager='programme', module=None, stage=state['state'], event_id=board['event_id'])
    alerts = []
    notes = lessons(register, project_id) if register is not None else []
    for key, row in dict(tasks, mission=whole).items():
        outcome = row['outcome']
        if outcome not in _PROMPTS:
            continue
        alert = dict(task=key, owner='programme' if outcome=='UNVERIFIED' else row['manager'],
                     outcome=outcome, question=_PROMPTS[outcome])
        if register is not None:
            alert['lesson_ids'] = [note['id'] for note in notes
                                   if note['task'] == key and note['mission'] == state['id']
                                   and note['plan_id'] == state['plan_id'] and note['outcome'] == outcome
                                   and note['observation']['event_id'] == row.get('event_id')]
        alerts.append(alert)
    return dict(mission=state['id'], project_id=project_id, plan_id=state['plan_id'],
                source=scope['agreement']['source'], mode=mode, observed_at=observed, overall=whole,
                tasks=tasks, alerts=alerts, integration=board['integration']['status'],
                basis='Work is pickup to submission including inspection, or claim to direct submission. '
                      'Provider time is separate. Overall covers queue creation through closure. '
                      'Only verified work earns a finish label. Causes require human evidence.')


_FIELDS = ('reason', 'missed', 'change', 'evidence', 'author')


def _history(db):
    entries = []
    previous = None
    for seq, value, key in db.execute('SELECT seq, body, id FROM lessons ORDER BY seq'):
        entry = json.loads(value, object_pairs_hook=unique_object)
        require(seq == len(entries)+1 and entry['previous'] == previous and key == digest(entry)
                and entry['outcome'] == entry['observation']['outcome']
                and entry['mode'] == entry['observation']['mode']
                and entry['outcome'] in {*_PROMPTS, 'ON_TIME'} - {'UNVERIFIED'}
                and _text(entry['project_id'], 128)
                and all(_text(entry[k]) for k in _FIELDS), 'inconsistent lessons register')
        entries.append(dict(entry, id=key))
        previous = key
    return entries


def lessons(register, project_id):
    """Return only the chosen project's operator observations, never an approval or skill."""
    require(_text(project_id, 128), 'supply the approved project identity')
    uri = Path(register).resolve().as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        return [row for row in _history(db) if row['project_id'] == project_id]


def record(run, register, task, *, reason, missed, change, evidence, author):
    """Record a reviewer's explanation separately from the measured facts."""
    fields = dict(reason=reason, missed=missed, change=change, evidence=evidence, author=author)
    require(all(_text(v) for v in fields.values()), 'use nonempty single-line notes up to 1024 characters')
    data = report(run)
    require(task == 'mission' or task in data['tasks'], 'select a planned task or mission')
    row = data['overall'] if task == 'mission' else data['tasks'][task]
    require(data['overall']['outcome'] != 'UNVERIFIED'
            and row['outcome'] in {*_PROMPTS, 'ON_TIME'} - {'UNVERIFIED'},
            'review requires a verified finish or documented delay or failure')
    entry = {k:data[k] for k in ('mission', 'project_id', 'plan_id', 'source')}
    entry.update(task=task, module=row['module'], outcome=row['outcome'], mode=row['mode'],
                 observation=row, **fields)
    path = Path(register)
    require(not path.resolve().is_relative_to(Path(run).resolve()),
            'keep the project register outside the run')
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        # Refuse to add a table to an unrelated database.
        tables = list(db.execute("SELECT name FROM sqlite_master WHERE type='table'"))
        require(not tables or tables == [('lessons',)], 'choose a separate lessons database')
        db.execute('CREATE TABLE IF NOT EXISTS lessons (seq INTEGER PRIMARY KEY, body TEXT NOT NULL, id TEXT UNIQUE NOT NULL)')
        rows = _history(db)
        for existing in rows:
            # An observation clock advances without a new action. A repeated note
            # for that event and cause keeps its original measurement.
            if (all(existing[k] == v for k,v in entry.items() if k!='observation')
                    and all(existing['observation'].get(k)==row.get(k) for k in
                            ('event_id','stage','incident','blocked_by','waiting_for','receipt_id'))):
                return existing
        entry.update(recorded_at=timestamp(), previous=rows[-1]['id'] if rows else None)
        key = digest(entry)
        db.execute('INSERT INTO lessons(body,id) VALUES (?, ?)', (json.dumps(entry), key))
    return dict(entry, id=key)


def _watch(args):
    require(1 <= args.count <= 60 and 1 <= args.interval <= 60, 'use 1–60 observations and seconds')
    observations = []
    for index in range(args.count):
        if index:
            time.sleep(args.interval)
        value = report(args.run, register=args.register)
        require(not observations or value['mission'] == observations[0]['mission'],
                'run changed during observation')
        observations.append(value)
        if value['overall']['stage'] not in ('OPEN', 'JOINING'):
            break
    return observations[0] if args.count == 1 else dict(observations=observations)


def add_cli(sub):
    watch = sub.add_parser('timing', help='Observe approved estimates and review early or late outcomes')
    watch.add_argument('run', type=Path)
    watch.add_argument('--register', type=Path, help='match review notes in an existing register')
    watch.add_argument('--count', type=int, default=1)
    watch.add_argument('--interval', type=int, default=10, help='seconds between observations')
    watch.set_defaults(handler=_watch)
    note = sub.add_parser('lesson', help='Append a reviewed planning lesson to a local project register')
    note.add_argument('run', type=Path)
    note.add_argument('register', type=Path)
    note.add_argument('task', help='assignment ID or mission')
    for key in _FIELDS:
        note.add_argument('--' + key, required=True)
    note.set_defaults(handler=lambda a: record(a.run, a.register, a.task,
                                              **{k:getattr(a,k) for k in _FIELDS}))
