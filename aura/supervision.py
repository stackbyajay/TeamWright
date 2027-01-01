"""Read-only, public-safe handoffs and incident summaries for one approved design."""
from pathlib import Path

from .audit import _check, _counts, _subtests
from .dialogue import read
from .engineering import digest, inspect_proposal, require, same_inventory
from .worker import assigned, check_origin, handoffs as verified_inputs


_GAPS = (ValueError, OSError, KeyError, TypeError, AttributeError, IndexError,
         StopIteration, RecursionError, OverflowError)


def _failure_receipt(root, state, name, task, event):
    """Only a recorded provider failure needs this proof. A lost lease has no reply."""
    route = assigned(state, name)
    receipt = read(root / 'receipts' / (name + '-1.json'))
    recommendation = state['plan']['scope']['recommendation']
    if 'capacity' in recommendation:
        from .capacity import check_limits
        check_limits(recommendation, name, receipt)
    from .engineering import packet
    from .manager import encoded
    sent = packet(state['plan']['jobs'][name],event['ticket'],state['plan']['scope'])
    require(receipt['packet']==digest(sent)
            and (root/'outbox'/(name+'-1.json')).read_bytes()==encoded(sent),
            'failed delivery packet missing or changed')
    token = digest(receipt)
    pickup, = (e for e in state['events'] if e['action'] == 'PICKUP' and e['task'] == name)
    from .investigate83 import check_tool_receipt, tool_task
    tool=tool_task(recommendation.get('compute',{}),name)
    if tool:
        check_tool_receipt(receipt)
    require(token == task['receipt_id']
            and receipt['task'] == name and receipt['status'] == event['failure']
            and receipt['ticket'] == event['ticket'] == pickup['ticket']
            and receipt['worker'] == pickup['worker'] == 'provider-' + name
            and digest(receipt['route']) == digest(route) == pickup['route_id']
            and (tool or (receipt['provider'] == route['kind'] and receipt['requested_model'] == route['model']))
            and digest(receipt['handoffs']) == digest(verified_inputs(state, name)),
            'inconsistent failure receipt')
    return token


def _public_failures(row, baseline):
    # A subtest's arguments may contain runtime data. Return only public method IDs
    # present in the starter inventory, never exception strings or argument values.
    methods = set(baseline.get('ids', ()))
    affected = row.get('failed_ids', []) + row.get('error_ids', [])
    return sorted(methods.intersection(label.split(' ', 1)[0] for label in affected))


def _component(root, state, name, task, info, row):
    """Reconcile a submitted proposal, including a rejected one retained in history."""
    job = state['plan']['jobs'][name]
    if 'verified_source' in state.get('coaching', {}).get(name, {}):
        from .live_worker57 import verify_delivery
        pickup, = (e for e in state['events'] if e['action']=='PICKUP' and e['task']==name)
        verify_delivery(state, name, pickup, root)
    check = task['history'][-1] if task['history'] else {}
    if not check:
        require(not any(e['action']=='CHECKED' and e['task']==name for e in state['events']),
                'missing review record')
    proposal = check.get('returned') or task.get('proposal')
    if not proposal:
        require(not check and task['state'] not in ('SUBMITTED', 'CHECKING', 'VERIFIED'),
                'missing recorded proposal')
        if info.get('failure') and assigned(state, name) is not None:
            event, = (e for e in state['events'] if e['action'] == 'BUILD_FAILED' and e['task'] == name)
            row['receipt_id'] = _failure_receipt(root, state, name, task, event)
        return
    events = [e for e in state['events'] if e.get('task') == name]
    ticket = next(e['ticket'] for e in events if e['action'] == 'CLAIM')
    submitted = next(e for e in events if e['action'] == 'SUBMIT')
    source = inspect_proposal(job, ticket, proposal)
    require(source == submitted['candidate'] and
            (task['ticket'] == ticket or task['state'] == 'BLOCKED'), 'submission changed')
    # A failed review clears the task's worker. The original submission event remains.
    row['receipt_id'] = check_origin(root, state, name, submitted['worker'], proposal)
    if not check:
        require(task['state'] != 'VERIFIED', 'missing review')
        row['candidate'] = source
        return
    if assigned(state, name) is not None:
        checked, = (e for e in events if e['action'] == 'CHECKED')
        require(checked['status'] == check['status'] and checked['check_id'] == digest(check),
                'verification record changed')
    verifier = info['reviewer']
    if check['status'] == 'CHANGES_REQUESTED' and check['reviewer'] != verifier:
        from . import peer_review
        peer_review.validate_history(state)
        require(check['reviewer'] in peer_review.owners(state), 'unassigned rejection')
        verifier = check['reviewer']
    require(check['ticket'] == ticket and check['candidate'] == source
            and check['reviewer'] == verifier
            and check['builder'] == info['builder'], 'review changed')
    for stage, key in [('public', 'public'), ('private', 'hidden')]:
        if stage not in check:
            continue
        result = check[stage]
        before = check['baseline' if stage == 'public' else 'private_baseline']
        require(result['source'] == source and before['source'] == digest(job['files'])
                and result['suite'] == before['suite'] == digest(job[stage]),
                'test record changed')
        row[key] = result['status']
        if stage == 'public':
            row['failed_public_methods'] = _public_failures(result, before)
        if task['state'] == 'VERIFIED' or result['status'] == 'PASS':
            _counts(before)
            _check(result, job[stage], source, before['ids'])
            _subtests(result, before, False)
    if task['state'] == 'VERIFIED':
        require(check['status'] == row['public'] == row['hidden'] == 'PASS'
                and check['baseline']['status'] == 'FAIL', 'incomplete verification')
    row['candidate'] = source
    row['review'] = check['status']


def _integration(state, preserved):
    record = state.get('integration')
    if record is None:
        require(not any(e['action']=='JOINED' for e in state['events']), 'missing integration record')
        if state['state'] == 'JOINING':
            return dict(status='IN_PROGRESS')
        if state['state'] == 'BLOCKED' and state['events'][-1]['action'] == 'JOIN_EXPIRED':
            return dict(status='EXPIRED')
        return dict(status='UNVERIFIED' if state['state'] == 'READY_FOR_REVIEW' else 'NOT_TESTED')
    if len(preserved) != len(state['tasks']):
        return dict(status='UNVERIFIED')
    combined = {file: text for t in state['tasks'].values()
                for file, text in t['proposal']['files'].items()}
    if (record.get('candidate') != digest(combined)
            or record.get('reviewer') != state['plan']['organisation']['integration_reviewer']
            or (record.get('status') == 'PASS') != (state['state'] == 'READY_FOR_REVIEW')):
        return dict(status='UNVERIFIED')
    if 'routing' in state['plan']['scope']['recommendation']:
        joined, = (e for e in state['events'] if e['action'] == 'JOINED')
        require(joined['status'] == record['status'] and joined['candidate'] == record['candidate']
                and joined['integration_id'] == digest(record), 'integration record changed')
    if record.get('status') == 'PASS':
        from .mission57 import check_saved
        check_saved(record, state['plan']['final'], combined)
        suites = record.get('suites', {})
        expected = {name + '/' + key: job[key] for name, job in state['plan']['jobs'].items()
                    for key in ('public', 'private')}
        expected['integrated'] = state['plan']['final']
        require(suites.keys() == expected.keys(), 'missing combined suite')
        for label, tests in expected.items():
            result = suites[label]
            _check(result, tests, record['candidate'], result['baseline_ids'])
            _subtests(result, result, False, 'baseline_subtests')
            if label != 'integrated':
                task, stage = label.split('/')
                component = state['tasks'][task]['history'][-1][stage]
                require(same_inventory(result, component), 'component inventory changed')
    return dict(status=record['status'], candidate=record['candidate'])


def supervision(root, state, report):
    """Summarise the current progress snapshot. Never claim, submit or retry work."""
    scope = state['plan']['scope']
    require(scope['status'] == 'ACCEPTED' and state['attempt_limit'] == 1
            and report['mission'] == state['id'] and report['state'] == state['state']
            and report['last_event'] == state['events'][-1] and report['scope'] == scope,
            'expected matching progress for an approved design')
    programme = report['programme']
    routes = scope['recommendation'].get('routing', {}).get('assignments', {})
    from .intake import ensure_current
    current = True
    if routes:
        try:
            ensure_current(Path(root), state)
        except _GAPS:
            current = False
    tasks, preserved, gaps = {}, {}, []
    for name, task in state['tasks'].items():
        info = report['tasks'][name]
        row = tasks[name] = dict(stage=info['stage'], owner=info['owner'],
                                 next_action=info['next_action'], attempt=task['attempt'],
                                 candidate=None, receipt_id=None, review='NOT_TESTED', public='NOT_TESTED',
                                 hidden='NOT_TESTED', failed_public_methods=[])
        if name in routes:
            row['assignment'] = {k: routes[name][k] for k in ('profile', 'mode', 'skills')}
        if task['state'] == 'CANCELLED':
            continue
        if 'lease_until' in info:
            row['lease_until'] = info['lease_until']
        if info['stage'] in ('ARTIFACT_CONFLICT','MISSING_PACKET', 'INCOMPLETE_ARTIFACTS', 'INVALID_ARTIFACTS'):
            gaps.append(name)
        try:
            require(current,'approval inputs are no longer consistent')
            # Designs use topological order. Never promote an orphaned downstream
            # submission when one of its input records has stopped reconciling.
            if task['attempt']:
                require(all(k in preserved for k in state['plan']['jobs'][name]['needs']),
                        'handoff evidence changed')
            _component(Path(root), state, name, task, info, row)
        except _GAPS:
            row.update(review='UNVERIFIED', public='UNVERIFIED', hidden='UNVERIFIED', receipt_id=None,
                       failed_public_methods=[], candidate=None)
            gaps.append(name)
        if task['state'] == 'VERIFIED' and row['candidate']:
            preserved[name] = row['candidate']

    handoffs = []
    for consumer, basis in scope['recommendation']['basis'].items():
        for output, producer in sorted(basis['handoffs'].items()):
            handoffs.append(dict(producer=producer, consumer=consumer, output=output,
                                 source=preserved.get(producer)))
    ready = [name for name, row in tasks.items()
             if name not in gaps and row['stage'] in ('AWAITING_PICKUP', 'DISPATCH')
             and all(p in preserved for p in state['plan']['jobs'][name]['needs'])]
    alerts, holds = [], []
    if state['state']=='OPEN' and 'workforce' in scope['recommendation'].get('management',{}):
        from .workforce import gate
        from sqlite3 import DatabaseError
        for name, task in tasks.items():
            if task['stage'] == 'WORKFORCE_HOLD':
                holds.append(name)
                continue
            # A missing packet can itself be the result of an employee
            # change. Show the admission hold alongside the evidence gap.
            if name not in ready and task['stage'] != 'MISSING_PACKET':
                continue
            try:
                with gate(scope,name):
                    pass
            except _GAPS + (DatabaseError,):
                if name in ready:
                    ready.remove(name)
                holds.append(name)
        for name in holds:
            action = 'Check this employee and the current knowledge and skill records before dispatch.'
            tasks[name].update(owner='programme',next_action=action)
            alerts.append(dict(task=name,owner='programme',route=['programme','chief'],
                               reason='WORKFORCE_HOLD',next_action=action))
    for alert in programme['escalations']:
        if alert.get('blocked_by'):
            continue  # Roll affected work up to each root cause.
        name = alert['task']
        item = {key: alert[key] for key in ('task', 'owner', 'route', 'reason', 'next_action')}
        if name is not None:
            item['blocked_descendants'] = [k for k, t in report['tasks'].items()
                                           if name in t.get('blocked_by', ())]
            item['evidence'] = {k: tasks[name][k] for k in
                                ('candidate', 'receipt_id', 'review', 'public', 'hidden', 'failed_public_methods')}
        alerts.append(item)
    try:
        integration = _integration(state, preserved)
    except _GAPS:
        integration = dict(status='UNVERIFIED')
    for name in sorted(set(gaps)):
        alert = next((item for item in alerts if item['task']==name), None)
        if alert is None:
            alert = dict(task=name)
            alerts.append(alert)
        alert.update(owner='programme', route=['programme','chief'], reason='EVIDENCE_GAP',
                     next_action='Reconcile the original evidence before resuming.')
    if not current:
        integration = dict(status='UNVERIFIED')
        alerts = [dict(task=None, owner='programme', route=['programme','chief'],
                       reason='APPROVAL_EVIDENCE_GAP',
                       next_action='Restore the original project and approval records before proceeding.')]
    elif integration['status'] == 'UNVERIFIED':
        alerts.append(dict(task=None, owner='quality', route=['quality','chief'],
                           reason='INTEGRATION_EVIDENCE_GAP',
                           next_action='Reconcile the combined checks before owner review.'))
    owner, action = report['next_owner'], report['next_action']
    if report.get('integration_reason') and not state.get('integration_rejection'):
        owner, action = 'quality', 'Investigate the combined checks before replanning.'
    if holds and not ready:
        owner, action = 'programme', tasks[holds[0]]['next_action']
    if integration['status'] == 'UNVERIFIED' or gaps:
        owner, action = 'programme', 'Reconcile incomplete evidence. Do not repeat a reserved call.'
    return dict(mission=state['id'], plan_id=state['plan_id'], state=state['state'],
                event_id=digest(state['events']), approval_current=current, admission_holds=holds,
                next_owner=owner, next_action=action, tasks=tasks, ready=ready,
                preserved=preserved, handoffs=handoffs, escalations=alerts, evidence_gaps=sorted(set(gaps)),
                integration=integration, replan_allowed=programme['replan_allowed'] and not gaps
                and integration['status'] != 'UNVERIFIED',
                new_approval_required=state['state'] in ('BLOCKED', 'CANCELLED')
                or any(t['state'] == 'BLOCKED' for t in state['tasks'].values()))
