"""Resume a trusted one-attempt repair from its queue and durable adapter journal."""
from . import adapter_runtime, debug_worker, manager
from .engineering import digest, packet, require
from .queue import Queue, handle


def advance(run, name, draft, tests, script, *, reviewer, trusted, after_submit=None):
    """Execute a single public diagnosis and verify the result through the queue.

    The caller serializes coordinators, selects trusted drafts and supplies a
    trusted adapter. The adapter never receives the queue's acceptance suites.
    An interrupted verifier or a lost adapter owner requires separate review.
    """
    require(trusted is True, 'explicit trust required')
    db = run / 'run.db'
    queue = Queue(db)
    state = queue.snapshot()
    task = state['tasks'][name]
    require(state['state'] in ('OPEN', 'READY_FOR_REVIEW')
            and task['state'] in ('BUILDING', 'SUBMITTED', 'VERIFIED')
            and task['attempt'] == 1, 'cannot resume this task automatically')
    job = state['plan']['jobs'][name]
    ticket = task['ticket']
    public = packet(job, ticket, state['plan']['scope'])
    path = run / 'outbox' / (name + '-1.json')
    require(manager.matches(path, manager.encoded(public)), 'assignment changed')
    require(draft.keys() == job['files'].keys(), 'wrong draft scope')
    worker = 'debug-' + name
    key = digest([state['id'], name, ticket, worker])
    request = dict(role='developer', agent=worker, task=name,
                   packet=dict(ticket=ticket, files=draft, public_tests=tests))

    # Attach only to the original claim. A missing record after submission must
    # never be interpreted as permission to execute that assignment again.
    calls = [c for c in adapter_runtime.records(db) if c['task'] == name]
    first_pickup = 'worker' not in task
    if first_pickup:
        require(task['state'] == 'BUILDING' and not calls, 'inconsistent pickup')
        queue.pickup(name, task['builder'], ticket, worker)
    else:
        require(task['worker'] == worker, 'different worker owns this ticket')
    receipt = run / 'debug' / (name + '.json')
    if not first_pickup or receipt.exists() or receipt.is_symlink():
        require(len(calls) == 1 and calls[0]['key'] == key, 'missing or conflicting reservation')
    result = adapter_runtime.invoke(db, key, script, request, 60)
    require(set(result) == {'proposal', 'evidence'}, 'invalid diagnostic result')
    require(digest(result) == digest(debug_worker.solve(request['packet'])),
            'diagnostic replay mismatch')
    proposal = result['proposal']
    if task['state'] != 'BUILDING':
        require(task['proposal'] == proposal and receipt.is_file(), 'missing or changed proposal')
    manager.dump(receipt, result)
    if task['state'] == 'BUILDING':
        expected = queue.submit(name, proposal, worker=worker)
        if after_submit:
            after_submit()
    else:
        expected = handle(state, name)
    if task['state'] != 'VERIFIED':
        review = queue.check(name, reviewer, expected)
        require(review['status'] == 'PASS', 'component verification failed')
    return result
