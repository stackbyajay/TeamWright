"""Keep reconciled delivery history independently of a worker's current model."""
from collections import Counter, defaultdict
import json
from pathlib import Path

from . import retrospective
from .engineering import digest, require, unique_object
from .routing import _label


_FINISHED = ('EARLY', 'ON_TIME', 'LATE')


def init(db):
    existing = db.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' "
                          "AND name IN ('accountability','accountability_head')").fetchone()[0]
    if existing:
        require(existing == 2, 'incomplete accountability store')
        return
    db.execute('''CREATE TABLE accountability (
        seq INTEGER PRIMARY KEY, mission TEXT NOT NULL UNIQUE,
        body TEXT NOT NULL, id TEXT NOT NULL UNIQUE)''')
    db.execute('CREATE TABLE accountability_head (singleton INTEGER PRIMARY KEY CHECK(singleton=1), '
               'id TEXT)')
    db.execute('INSERT INTO accountability_head VALUES (1,NULL)')


def _history(db):
    from .workforce import organisation
    owner = organisation(db)
    previous = None
    rows = db.execute('SELECT seq, mission, body, id FROM accountability ORDER BY seq')
    for index, (seq, mission, body, key) in enumerate(rows, 1):
        item = json.loads(body, object_pairs_hook=unique_object)
        require(index == seq and digest(item) == key and item['mission'] == mission
                and item['previous'] == previous and item['organisation'] == owner,
                'inconsistent accountability history')
        yield dict(item, id=key)
        previous = key
    head = db.execute('SELECT id FROM accountability_head WHERE singleton=1').fetchone()
    require(head and head[0] == previous, 'truncated accountability history')


def _reservations(state):
    """Occupied local slots include review. They do not measure server load."""
    cap = state['cap']
    pending, seen = set(), set()
    peak, used = 0, 0
    last = state['events'][0]['at']
    for event in state['events']:
        at, action, name = event['at'], event['action'], event.get('task')
        used += (at-last)*len(pending)
        last = at
        if action == 'CLAIM':
            require(name not in seen and name in state['tasks'] and len(pending)<cap,
                    'overlapping or invalid assignment')
            pending.add(name)
            seen.add(name)
            peak = max(peak, len(pending))
        elif action in ('CHECKED','BUILD_FAILED','EXPIRED'):
            require(name in pending, 'completion without an active assignment')
            pending.remove(name)
        elif action == 'CANCEL':
            require(state['state']=='CANCELLED', 'invalid cancellation')
            pending.clear()
    require(not pending, 'unfinished reservations on closed mission')
    available = (last-state['events'][0]['at'])*cap
    return dict(slots=cap, peak_reserved=peak, reserved_seconds=round(used,6),
                slot_seconds=round(available,6))


def _timing(row):
    low, high = row['estimate_minutes']
    actual = row['actual_seconds']
    error = None
    if row['outcome'] in _FINISHED:
        error = round(max(low*60-actual, 0, actual-high*60), 6)
    return dict(estimate_minutes=[low, high], actual_seconds=actual, outcome=row['outcome'],
                absolute_range_error_seconds=error)


def _record(db, run):
    from .workforce import organisation, binding
    root = Path(run)
    state = retrospective._snapshot(root)
    scope = state['plan']['scope']['recommendation']
    team = scope.get('management')
    require(team and 'routing' in scope, 'capture requires a named team and routed assignments')
    end = state['events'][-1]
    valid = {'BLOCKED':('STOPPED','JOINED','JOIN_EXPIRED'),
             'READY_FOR_REVIEW':('JOINED',), 'CANCELLED':('CANCEL',)}
    # _snapshot validates the terminal veto against the exact merged submission.
    veto = (state['state'] == 'BLOCKED' and end['action'] == 'PEER_REVIEW'
            and end['decision'] == 'REQUEST_CHANGES' and 'task' not in end
            and end['review_id'] == state.get('integration_rejection'))
    require(veto or end['action'] in valid.get(state['state'], ()), 'capture a closed team mission')
    if end['action']=='STOPPED':
        failed = [k for k,v in state['tasks'].items() if v['state']=='BLOCKED']
        require(failed and failed == end['blocked'], 'inconsistent final failure list')
    # Reuse the timing observer's verification of approval, packets, component
    # evidence, joined result and independent reviewer identities.
    observed = retrospective.report(root)
    final = observed['overall']
    require(state['id']==observed['mission'] and state['plan_id']==observed['plan_id']
            and digest(state['events'])==final['event_id'] and final['stage']==state['state']
            and final['outcome'] in (*_FINISHED, 'FAILED', 'CANCELLED'),
            'restore complete, consistent approval and delivery evidence')
    project, owner = team['project_id'], organisation(db)
    workforce = team.get('workforce')
    if workforce is not None:
        require(workforce['organisation']==owner, 'run belongs to another organisation')
    rows = []
    for key, task in observed['tasks'].items():
        route = scope['routing']['assignments'][key]
        name, fingerprint = route['profile'], route['fingerprint']
        require(team['assigned'][key] == name and task['outcome'] in
                (*_FINISHED,'FAILED','BLOCKED','CANCELLED'), 'unresolved or unassigned component')
        epoch = None
        if workforce is not None:
            employee = workforce['employees'][name]
            epoch = employee['epoch']
            original = binding(db, project, name, epoch)
            require(original and original.get('active') is True and employee['id']==original['id']
                    and original['kind']==route['kind'] and original['model']==route['model']
                    and employee['fingerprint']==original['fingerprint']==fingerprint,
                    'assignment differs from employee history')
        task_state = state['tasks'][key]
        # Supervision deliberately skips candidate evidence on cancelled work.
        review = (task_state['history'][-1]['status'] if task_state['history']
                  and task['outcome']!='CANCELLED' else 'NOT_TESTED')
        rows.append(dict(task=key, module=task['module'], manager=task['manager'],
                         employee=name, epoch=epoch, fingerprint=fingerprint,
                         model=None if task['mode']=='TOOL' else route['model'],
                         provider='tool' if task['mode']=='TOOL' else route['kind'], skills=route['skills'],
                         mode=task['mode'], route_mode=route['mode'], review=review,
                         blocked_by=task['blocked_by'], receipt=task['receipt_id'],
                         event_id=task['event_id'], **_timing(task)))
    return dict(project_id=project, organisation=owner, mission=state['id'], plan_id=state['plan_id'],
                attribution='PROVISIONAL' if workforce is None else 'BOUND',
                source=observed['source'], mode=observed['mode'], event_id=final['event_id'],
                stage=state['state'], closed_at=end['at'], integration=observed['integration'],
                capacity=_reservations(state), assignments=rows, **_timing(final))


def capture(db, run):
    """Caller owns the write transaction. No code or skill qualification is run here."""
    require(db.in_transaction, 'capture requires a write transaction')
    item = _record(db, run)
    previous = None
    existing = None
    for old in _history(db):
        previous = old['id']
        if old['mission']==item['mission']:
            existing = old
    if existing:
        require(existing['id']==digest(dict(item, previous=existing['previous'])),
                'mission already recorded with different evidence')
        return existing
    item.update(previous=previous)
    key = digest(item)
    db.execute('INSERT INTO accountability(mission,body,id) VALUES (?,?,?)',
               (item['mission'], json.dumps(item,allow_nan=False), key))
    db.execute('UPDATE accountability_head SET id=? WHERE singleton=1', (key,))
    return dict(item, id=key)


def _errors(rows):
    errors = [row['absolute_range_error_seconds'] for row in rows
              if row['absolute_range_error_seconds'] is not None]
    return dict(timed_completions=len(errors),
                mean_absolute_range_error_seconds=round(sum(errors)/len(errors),6) if errors else None)


def _performance(rows):
    counts = Counter(row['outcome'] for row in rows)
    reviews = Counter(row['review'] for row in rows)
    checked = len(rows)-reviews['NOT_TESTED']
    return dict(planned=len(rows), verified=sum(counts[k] for k in _FINISHED),
                failed=counts['FAILED'], blocked=counts['BLOCKED'], cancelled=counts['CANCELLED'],
                early=counts['EARLY'], on_time=counts['ON_TIME'], late=counts['LATE'],
                reviewed=checked, review_pass_fraction=reviews['PASS']/checked if checked else None,
                **_errors(rows))


def _delivery(group):
    used = sum(r['capacity']['reserved_seconds'] for r in group)
    available = sum(r['capacity']['slot_seconds'] for r in group)
    completed = sum(r['integration']=='PASS' for r in group)
    return dict(missions=len(group), integrated=completed,
                integration_status=dict(Counter(r['integration'] for r in group)),
                peak_reserved=max(r['capacity']['peak_reserved'] for r in group),
                reservation_fraction=round(used/available,6) if available else None,
                **_errors(group))


def summary(db, project_id):
    """Separate approvals, execution mode and historical versus registered workers."""
    require(_label(project_id), 'invalid project ID')
    records = [r for r in _history(db) if r['project_id']==project_id]
    projects, leads, people = defaultdict(list), defaultdict(list), defaultdict(list)
    for record in records:
        attribution = record['attribution']
        projects[record['mode'], attribution].append(record)
        for row in record['assignments']:
            mode = row['mode']
            leads[row['manager'], mode, attribution].append(row)
            people[row['employee'], mode, attribution, row['epoch'], row['fingerprint']].append(row)
    managers, members = {}, {}
    for (name, mode, attribution), group in leads.items():
        managers.setdefault(name, []).append(dict(mode=mode, attribution=attribution, **_performance(group)))
    for (name, mode, attribution, epoch, fingerprint), group in people.items():
        members.setdefault(name, []).append(dict(mode=mode, attribution=attribution,
            epoch=epoch, fingerprint=fingerprint, model=group[0]['model'], provider=group[0]['provider'],
            assigned_skills=sorted({skill for row in group for skill in row['skills']}), **_performance(group)))
    return dict(project_id=project_id, records=records, managers=managers, members=members,
                programme=[dict(mode=mode, attribution=attribution, **_delivery(group))
                           for (mode,attribution), group in projects.items()],
                basis='Descriptive observations by reporting role. No causal or skill claims. '
                      'Error measures distance outside the approved range on verified completions. '
                      'Slots include waiting for pickup and independent review.')


def _command(args):
    from .workforce import connection
    write = args.operation=='capture'
    with connection(args.db, write=write) as db:
        return capture(db,args.run) if write else summary(db,args.project_id)


def add_cli(sub):
    cmd = sub.add_parser('accountability', help='Record closed team outcomes and compare delivery history')
    ops = cmd.add_subparsers(required=True, dest='operation')
    for name in ('capture','show'):
        parser = ops.add_parser(name)
        parser.add_argument('db', type=Path)
        if name=='capture':
            parser.add_argument('run', type=Path)
        else:
            parser.add_argument('project_id')
        parser.set_defaults(handler=_command)
