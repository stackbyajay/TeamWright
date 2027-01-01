"""Deliver approved source via the worker's existing receipt-bound supplement.

No extra provider calls or write targets. The persisted supplement can be
replayed without opening a queue or contacting a provider. A live pickup
also carries a transient queue reference for a final check before sending.
"""
import os

from . import manager, queue_handoff as hand, worker
from .engineering import digest, packet, require


def opted_in(state):
    plan = state['plan'].get('scope', {}).get('recommendation', {})
    return plan.get('management', {}).get('verified_source') is True


def enabled(state, name):
    return opted_in(state) and bool(state['plan']['jobs'][name]['needs'])


def _record(state, proof):
    from .diagnosis65 import check_delivery
    sources = hand._sources(state, proof)
    check_delivery(state['plan'], proof, sources)
    return dict(ref=proof['id'], task=proof['consumer'], sources=sources)


def reserve(queue, state, name):
    """Inside the pickup transaction, bind delivery to the active first claim."""
    root = queue.path.parent
    proof, _ = hand._ready(root, state, name)
    require(not state.get('coaching', {}).get(name), 'conflicting worker guidance')
    hand._store(root, proof, publish=True)
    require(queue.clock() < state['tasks'][name]['until'], 'consumer lease expired')
    record = _record(state, proof)
    state.setdefault('coaching', {})[name] = dict(verified_source=record)
    return dict(record, _queue=queue)


def render(base, record):
    """Rebuild the precise provider packet, preserving the original outbox."""
    queue = record.get('_queue')
    if queue is None:
        return hand._augment(base, record['sources'])
    root, name = queue.path.parent, record['task']
    with queue.transaction(check_inputs=True, admission=name) as (state, _):
        task = state['tasks'][name]
        require(state['state']=='OPEN' and task['state']=='BUILDING'
                and task.get('worker')=='provider-'+name and task['ticket']==base['ticket']
                and state['coaching'][name]['verified_source']['ref']==record['ref']
                and digest(manager.assignment(state, name))==digest(base),
                'stale source handoff')
        require(not any(os.path.lexists(root/folder/(name+'-1.json'))
                        for folder in ('proposals', 'receipts')), 'consumer output already exists')
        worker.recheck(root, state, state['plan']['jobs'][name]['needs'])
        sent = hand._augment(base, state['coaching'][name]['verified_source']['sources'])
        require(queue.clock() < task['until'], 'consumer lease expired')
        return sent


def validate(state, root=None):
    """Replay the approved delivery independently from claims and producer evidence."""
    rows = state.get('coaching', {})
    actual = {name for name, row in rows.items() if 'verified_source' in row}
    if not opted_in(state):
        require(not actual, 'unapproved verified source')
        return
    scope = state['plan']['scope']
    plan = scope['recommendation']
    require(scope.get('approval')=='explicit' and 'delegation' in plan
            and 'workforce' in plan['management'], 'unapproved source delegation')
    expected = set()
    for event in state['events']:
        if event['action']!='PICKUP' or not enabled(state, event['task']):
            continue
        name = event['task']
        require(name not in expected and name in actual, 'missing or duplicate source pickup')
        expected.add(name)
        verify_delivery(state, name, event, root)
    require(expected==actual, 'unclaimed source delivery')
    for name, task in state['tasks'].items():
        if enabled(state, name) and ('worker' in task or 'proposal' in task):
            require(name in expected, 'missing source delivery')


def verify_delivery(state, name, event, root):
    """Check one pickup against its current provenance, including the saved metadata."""
    rows = state['coaching']
    scope = state['plan']['scope']
    route = worker.assigned(state, name)
    claims = [e for e in state['events'] if e['action']=='CLAIM' and e['task']==name]
    require(len(claims)==1 and claims[0]['ticket']==event['ticket']
            and claims[0]['builder']==event['builder'] and event['attempt']==1
            and event['at'] < event['until'] <= claims[0]['until']
            and event['worker']=='provider-'+name and event['route_id']==digest(route)
            and route['kind'] in ('ollama','custom'), 'source claim changed')
    task = state['tasks'][name]
    if task['state']=='BUILDING':
        require(task['until']==event['until'] and task['ticket']==event['ticket']
                and task['builder']==event['builder'] and task.get('worker')==event['worker'],
                'source lease changed')
    base = packet(state['plan']['jobs'][name], event['ticket'], scope)
    proof = hand._proof(state, name, base, event['ticket'], event['builder'])
    require(event.get('guide_ref')==proof['id']
            and rows[name]==dict(verified_source=_record(state, proof)),
            'verified source history changed')
    if root is not None:
        path = root/'outbox'/(name+'-1.json')
        require(path.is_file() and not path.is_symlink()
                and path.read_bytes()==manager.encoded(base), 'consumer outbox changed')
        hand._store(root, proof, publish=False)
