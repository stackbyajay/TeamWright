"""Drive a confirmed local repair mission with operator-selected, trusted adapters."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import fcntl
import json
import re

from . import adapter_runtime, dialogue, handoffs, manager, peer_review
from .engineering import digest, inspect_proposal, require, run_suite
from .queue import Queue, identity, worker_identity


def _roster(path, state):
    """Freeze the bytes actually run. Assign the most constrained tasks first."""
    cfg = dialogue.read(path)
    require(type(cfg) is dict and set(cfg) == {'developers', 'reviewers', 'timeout_seconds'},
            'expected developers, reviewers and timeout_seconds')
    devs, reviewers, timeout = cfg['developers'], cfg['reviewers'], cfg['timeout_seconds']
    require(type(timeout) is int and 1 <= timeout <= 300, 'use a 1..300 second agent deadline')
    require(type(devs) is list and 1 <= len(devs) <= 32, 'supply 1..32 developers')
    require(type(reviewers) is dict and set(reviewers) == set(peer_review.owners(state)),
            'configure exactly the confirmed reviewers')
    scripts, capacities = {}, {}
    forbidden = {s.casefold() for s in state['plan']['organisation']['people']} | {
        s.casefold() for s in reviewers}

    def read_script(filename):
        require(type(filename) is str and filename, 'supply a Python adapter path')
        file = path.parent / filename
        require(file.is_file() and file.suffix == '.py' and 0 < file.stat().st_size <= 262144,
                'expected a local Python adapter up to 256 KiB')
        source = file.read_bytes()
        try:
            compile(source, file.name, 'exec')
        except SyntaxError as e:
            raise ValueError('invalid adapter syntax') from e
        return source

    options = {task: [] for task in state['tasks']}
    for row in devs:
        require(type(row) is dict and set(row) == {'name', 'script', 'tasks'}, 'invalid developer')
        name, tasks = row['name'], row['tasks']
        require(type(name) is str and re.fullmatch(r'[A-Za-z][A-Za-z0-9_.-]{0,63}', name)
                and name.casefold() not in forbidden, 'use distinct developer and review identities')
        forbidden.add(name.casefold())
        require(type(tasks) is list and tasks and all(type(t) is str and t in options for t in tasks)
                and len(set(tasks)) == len(tasks), 'list unique eligible tasks for each developer')
        scripts[name] = read_script(row['script'])
        capacities[name] = 0
        for task in tasks:
            worker_identity(state, task, name)
            options[task].append(name)
    for name, file in reviewers.items():
        source = read_script(file)
        require(source not in scripts.values(), 'use independent reviewer implementations')
        scripts[name] = source
    owners = {}
    for task in sorted(options, key=lambda t: len(options[t])):
        require(options[task], 'no eligible developer for ' + task)
        name = min(options[task], key=lambda d: (capacities[d], d))
        owners[task] = name
        capacities[name] += 1
    plan = dict(mission=identity(state), assignments=owners, eligible=options,
                reviewers=peer_review.owners(state), timeout_seconds=timeout,
                scripts={name: sha256(src).hexdigest() for name, src in scripts.items()})
    return plan, scripts


@contextmanager
def _exclusive(root):
    require((root/'run.db').is_file(), 'confirm the mission before execution')
    with (root/'execute.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError('coordinator already active') from exc
        yield


def _preflight(state):
    """Use trusted public starters only. No candidate, references or private suites."""
    rows = {}
    for name, job in state['plan']['jobs'].items():
        results = [run_suite(job['files'], job['public']) for _ in range(2)]
        fields = ('source', 'suite', 'ids', 'failed_ids', 'subtests')
        require(all(r['status'] == 'FAIL' for r in results) and
                all(results[0][k] == results[1][k] for k in fields),
                f'{name} needs reproducible public assertion failures before execution')
        rows[name] = {k: results[0][k] for k in fields}
    return rows


def _hold(q, stage, task, reason):
    with q.transaction() as (state, _):
        if state['state'] == 'OPEN':
            state['execution'].setdefault('hold', dict(stage=stage, task=task, reason=reason))


def _bind(q, config, trusted_code):
    with q.transaction(check_inputs=True) as (state, _):
        scope = state['plan'].get('scope', {})
        require(scope.get('status') == 'ACCEPTED' and scope.get('approval') == 'explicit'
                and peer_review.owners(state) and 'recommendation' not in scope,
                'use a confirmed fixed mission with required peer review')
        plan, scripts = _roster(config, state)
        if 'execution' not in state:
            require(state['state'] == 'OPEN' and
                    all(e['action'] in ('CREATED', 'CLAIM') for e in state['events']),
                    'start automatic execution before any manual pickup or submission')
            state['execution'] = dict(plan=plan, responses={})
        require(state['execution']['plan'] == plan, 'agent assignment or script changed')
        require('hold' not in state['execution'], 'automatic execution on hold, inspect status')
    if trusted_code and 'preflight' not in state['execution'] and state['state'] == 'OPEN':
        try:
            result = _preflight(state)
        except ValueError as error:
            _hold(q, 'PREFLIGHT', None, str(error))
            raise
        with q.transaction(check_inputs=True) as (latest, _):
            require(latest['execution']['plan'] == plan, 'execution plan changed')
            latest['execution']['preflight'] = result
    return plan, scripts


def _key(state, role, task, agent, ref):
    return digest([state['id'], role, task, agent, ref])


def validate_results(state, *, complete=False):
    """Reconcile recorded adapter answers with submitted bytes and accepted votes."""
    run = state['execution']
    plan = run['plan']
    require(plan['mission'] == identity(state) and plan['reviewers'] == peer_review.owners(state),
            'different automatic mission')
    used = set()

    def reconcile(role, task, agent, ref, answer):
        key = _key(state, role, task, agent, ref)
        require(run['responses'].get(key) == digest(answer) and key not in used,
                'missing or inconsistent adapter answer')
        used.add(key)

    for name, task in state['tasks'].items():
        developer = plan['assignments'][name]
        require(developer in plan['eligible'][name], 'worker is ineligible')
        if task.get('worker'):
            require(task['worker'] == developer, 'unexpected worker')
        past = [entry.get('returned') for entry in task['history']]
        for proposal in past + [task.get('proposal')]:
            if proposal:
                reconcile('developer', name, developer, proposal['ticket'], proposal)
    for event in state['events']:
        if event['action'] == 'PICKUP':
            require(event['worker'] == plan['assignments'][event['task']], 'worker assignment changed')
        if event['action'] == 'PEER_REVIEW':
            target = handoffs._target(state, event.get('task'), event['reviewer'], event['handle'])
            reconcile('reviewer', target['task'], event['reviewer'], event['handle'],
                      dict(**target, decision=event['decision'], note=event['note']))
    if complete:
        require('hold' not in run and set(run['responses']) == used and 'preflight' in run,
                'unfinished automatic work')
        for task, obj in state['tasks'].items():
            old = obj['history'][-1]['baseline']
            require(run['preflight'][task] == {k: old[k] for k in
                    ('source', 'suite', 'ids', 'failed_ids', 'subtests')}, 'baseline changed after preflight')


def _call(q, plan, scripts, role, task, agent, ref, packet):
    key = digest([plan['mission']['id'], role, task, agent, ref])
    request = dict(role=role, task=task, agent=agent, packet=packet)
    answer = adapter_runtime.invoke(q.path, key, scripts[agent], request, plan['timeout_seconds'])
    if role == 'reviewer':
        answer = handoffs.validate_reply(answer)
        require(all(answer[k] == packet[k] for k in ('request_id', 'task', 'reviewer', 'handle')),
                'mismatched review reply')
    with q.transaction(check_inputs=True) as (state, _):
        require(state['state'] == 'OPEN' and state['execution']['plan'] == plan, 'mission changed')
        answers = state['execution']['responses']
        value = digest(answer)
        require(answers.setdefault(key, value) == value, 'conflicting adapter answer')
    return answer


def _develop(q, plan, scripts, name):
    agent = plan['assignments'][name]
    with q.transaction(check_inputs=True) as (state, _):
        task = state['tasks'][name]
        require(state['state'] == 'OPEN' and task['state'] == 'BUILDING'
                and task.get('worker', agent) == agent, 'developer reservation changed')
        packet = manager.assignment(state, name)
        path = q.path.parent/'outbox'/f"{name}-{task['attempt']}.json"
        require(manager.matches(path, manager.encoded(packet)), 'work packet changed')
    if 'worker' not in task:
        q.pickup(name, task['builder'], task['ticket'], agent)
    try:
        answer = _call(q, plan, scripts, 'developer', name, agent, task['ticket'], packet)
        source = inspect_proposal(state['plan']['jobs'][name], task['ticket'], answer)
        require(all(source != row.get('candidate') for row in task['history']),
                'unchanged rejected proposal, stop for the lead')
        q.submit(name, answer, worker=agent)
    except ValueError as exc:
        failure = 'INVALID_PROPOSAL'
        if str(exc).startswith('adapter stopped:'):
            failure = 'TIMEOUT' if str(exc).endswith('TIMEOUT') else 'REQUEST_FAILED'
        _hold(q, 'DEVELOPER', name, failure)
        live = q.snapshot()
        current = live['tasks'][name]
        if (live['state'] == 'OPEN' and current['state'] == 'BUILDING'
                and current['ticket'] == task['ticket'] and current.get('worker') == agent):
            q.fail_build(name, task['builder'], task['ticket'], failure, worker=agent)
        raise


def _review(q, plan, scripts, row):
    with q.transaction(check_inputs=True) as (state, _):
        require(row in list(handoffs._pending(state)), 'review no longer pending')
        packet = handoffs._packet(state, row)
        require(manager.matches(q.path.parent/row['request'], manager.encoded(packet)), 'review packet changed')
    name = row['task']
    answer = _call(q, plan, scripts, 'reviewer', name, row['reviewer'], row['handle'], packet)
    manager.dump(q.path.parent/row['reply'], answer)
    q.peer_review(None if name == '@integration' else name, row['reviewer'], row['handle'],
                  answer['decision'], answer['note'])


def _wave(state, plan):
    """Do not issue a second assignment to a busy developer."""
    selected = {}
    for occupied in (True, False):
        for name, task in state['tasks'].items():
            if task['state'] == 'BUILDING' and bool(task.get('worker')) == occupied:
                selected.setdefault(plan['assignments'][name], name)
    return list(selected.values())


def _report(state, q, stop):
    calls = adapter_runtime.records(q.path)
    orders = state['execution']['plan']['assignments']
    return dict(mission=state['id'], state=state['state'], stop=stop, assignments=orders,
                attempts={t: v['attempt'] for t, v in state['tasks'].items()},
                verified=[t for t, v in state['tasks'].items() if v['state'] == 'VERIFIED'],
                decisions=sum(e['action']=='PEER_REVIEW' for e in state['events']),
                changes_requested=sum(e.get('decision')=='REQUEST_CHANGES' for e in state['events']),
                agent_calls=len(calls), completed_calls=sum(c['status']=='DONE' for c in calls),
                integration=state.get('integration', {}).get('status', 'NOT_TESTED'),
                mode='LOCAL_PYTHON_ADAPTERS')


def execute(root, config, *, trusted_agents=False, trusted_code=False, steps=192):
    """One operator-selected roster, finite transitions and no implicit model calls."""
    require(trusted_agents is True and type(trusted_code) is bool, 'trusted local adapters required')
    require(type(steps) is int and 1 <= steps <= 192, 'choose 1..192 steps')
    root = Path(root).resolve()
    q = Queue(root/'run.db')
    with _exclusive(root):
        plan, scripts = _bind(q, Path(config), trusted_code)
        for step in range(steps + 1):
            state = q.snapshot()
            complete = state['state'] == 'READY_FOR_REVIEW'
            validate_results(state, complete=complete)
            responses = state['execution']['responses']
            try:
                for key, role, answer in adapter_runtime.saved_answers(q.path, responses):
                    if role == 'reviewer':
                        answer = handoffs.validate_reply(answer)
                    require(digest(answer) == responses[key], 'damaged durable adapter response')
            except ValueError as exc:
                _hold(q, 'JOURNAL', None, str(exc))
                raise
            if complete:
                require(len(adapter_runtime.records(q.path)) == len(responses), 'incomplete agent journal')
                manager.export(root)
                return _report(state, q, 'OWNER_REVIEW')
            if state['state'] != 'OPEN':
                return _report(state, q, state['state'])
            if step == steps:
                return _report(state, q, 'STEP_LIMIT')
            if any(t['state']=='CHECKING' for t in state['tasks'].values()):
                return _report(state, q, 'VERIFIER_BUSY')
            # File-based peer replies remain available to the manual workflow.
            # Here every decision must come from a bound, journaled adapter.
            board = handoffs.advance(root, collect=False)
            require(not board['issues'], 'handoff issue, inspect this mission before continuing')
            state = q.snapshot()
            validate_results(state)
            if state['state'] != 'OPEN':
                continue
            wave = _wave(state, plan)
            if wave:
                with ThreadPoolExecutor(max_workers=state['cap']) as pool:
                    futures = [pool.submit(_develop, q, plan, scripts, name) for name in wave]
                    for future in futures:
                        future.result()
            elif board['reviews']:
                # Refresh before each vote. A veto closes sibling requests immediately.
                row = board['reviews'][0]
                try:
                    _review(q, plan, scripts, row)
                except ValueError:
                    _hold(q, 'REVIEWER', row['task'], 'reviewer decision unavailable or invalid')
                    raise
            elif board['verification']:
                if not trusted_code:
                    return _report(state, q, 'TRUST_REQUIRED')
                check = board['verification'][0]
                task = check['task']
                if task == '@integration':
                    require(not state['joins'], 'interrupted integration requires inspection')
                    result = q.join(check['reviewer'])
                else:
                    require(not state['tasks'][task]['checks'], 'interrupted check requires inspection')
                    result = q.check(task, check['reviewer'], check['handle'])
                if result['status'] != 'PASS':
                    _hold(q, 'VERIFICATION', task, result['status'])
                    return _report(q.snapshot(), q, 'VERIFICATION_FAILED')
            else:
                return _report(state, q, 'NEEDS_ATTENTION')


def supervise(root, config, *, trusted_agents, trusted_code, steps):
    """Allow one coordinator replacement after SIGKILL during journaled work."""
    import signal
    import subprocess
    import sys
    require(trusted_agents is True and type(trusted_code) is bool, 'trusted local adapters required')
    cmd = [sys.executable, '-BS', '-m', 'aura', 'execute', Path(root).resolve(), '--agents',
           Path(config).resolve(), '--trusted-agents', '--steps', str(steps)]
    if trusted_code:
        cmd.append('--trusted-code')
    for restarts in range(2):
        proc = subprocess.run(cmd, cwd=Path(__file__).resolve().parents[1],
                              stdin=subprocess.DEVNULL, capture_output=True, text=True)
        if proc.returncode == -signal.SIGKILL and not restarts:
            q = Queue(Path(root)/'run.db')
            state = q.snapshot()
            require(state['state'] == 'OPEN' and 'execution' in state and not state['joins']
                    and not any(t['state'] == 'CHECKING' for t in state['tasks'].values())
                    and adapter_runtime.records(q.path), 'interrupted outside agent work, inspect the mission')
            continue
        require(proc.returncode in (0, 1) and proc.stdout.strip(),
                proc.stderr.strip()[:300] or 'coordinator interrupted, inspect the mission')
        result = json.loads(proc.stdout)
        return dict(result, coordinator_restarts=restarts)


def execution_status(q, state):
    """Report only operational metadata. Do not reveal prompts or script output."""
    import time
    now = time.time()
    items = []
    for call in adapter_runtime.records(q.path):
        age = max(0, now - call['heartbeat'])
        item = {k: call[k] for k in ('role', 'agent', 'task', 'status', 'timeout')}
        if call['status'] == 'RUNNING':
            item.update(seconds_elapsed=round(now - call['started'], 2), heartbeat_age=round(age, 2))
            if age > adapter_runtime.STALE:
                item['status'] = 'STALE'
        items.append(item)
    run = state['execution']
    return dict(assignments=run['plan']['assignments'], calls=items, hold=run.get('hold'),
                preflight='PASS' if 'preflight' in run else 'NOT_COMPLETED')
