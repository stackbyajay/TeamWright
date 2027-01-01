"""Route local peer requests and replies. Only the queue owns decisions and attempts."""
from pathlib import Path
from time import sleep

from . import dialogue, manager, peer_review as peers
from .engineering import digest, require
from .progress import progress
from .queue import Queue, automatic_assignment


def _target(state, name, owner, key):
    task = name if name is not None else '@integration'
    request_id = digest(['peer-request-v1', state['id'], task, owner, key])
    return dict(request_id=request_id, task=task, reviewer=owner, handle=key)


def _subjects(state):
    if state['state'] != 'OPEN':
        return
    for name, task in state['tasks'].items():
        if task['state'] == 'SUBMITTED':
            yield name, peers.panel_status(state, name)
    if all(t['state'] == 'VERIFIED' for t in state['tasks'].values()):
        yield None, peers.panel_status(state, None)


def _pending(state):
    for name, status in _subjects(state):
        for owner in status['pending']:
            target = _target(state, name, owner, status['handle'])
            filename = target['request_id'] + '.json'
            yield dict(**target, request='reviews/requests/' + filename,
                       reply='reviews/replies/' + filename)


def _packet(state, row):
    """Whitelist public inputs. Never include the queue, reviewer votes or private tests."""
    plan = state['plan']
    scope = plan['scope']
    peer = next(r for r in scope['review_plan']['reviewers'] if r['owner'] == row['reviewer'])
    names = list(state['tasks']) if row['task'] == '@integration' else [row['task']]
    jobs = {name: plan['jobs'][name] for name in names}
    return dict(**row, role=peer['role'], focus=peer['focus'], goal=plan['goal'],
                contract={k: scope[k] for k in ('acceptance', 'constraints', 'answers')},
                briefs={n: j['brief'] for n, j in jobs.items()},
                public_tests={n: j['public'] for n, j in jobs.items()},
                original={k: v for j in jobs.values() for k, v in j['files'].items()},
                files={k: v for n in names for k, v in state['tasks'][n]['proposal']['files'].items()},
                instructions='Inspect independently without executing. Return only request_id, task, '
                             'reviewer, handle, decision (APPROVE or REQUEST_CHANGES) and a specific '
                             'note of 1 to 2048 characters as JSON. Give public feedback on a rejection.')


def _receipt_index(state):
    recorded = {}
    for event in state['events']:
        if event['action'] == 'PEER_REVIEW':
            target = _target(state, event.get('task'), event['reviewer'], event['handle'])
            recorded[target['request_id']] = dict(**target, decision=event['decision'], note=event['note'])
    return recorded


def _reply(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 32768,
            'expected a regular reply file up to 32 KiB')
    return validate_reply(dialogue.read(path))


def validate_reply(data):
    """Validate both file replies and responses from local reviewer processes."""
    require(isinstance(data, dict) and set(data) ==
            {'request_id', 'task', 'reviewer', 'handle', 'decision', 'note'}, 'incorrect reply fields')
    require(all(type(v) is str for v in data.values()), 'reply fields must be text')
    require(data['decision'] in ('APPROVE', 'REQUEST_CHANGES'), 'unknown decision')
    require(data['note'].strip() and len(data['note']) <= 2048, 'invalid review note')
    data['note'].encode('utf-8')
    data['note'] = data['note'].strip()
    return data


def _collect(root, q, state):
    """A receipt stays authoritative even after a veto, restart or integration."""
    issues, superseded = [], []
    replies = root/'reviews'/'replies'
    recorded = _receipt_index(state)
    for path in sorted(replies.glob('*.json')):
        data = None
        try:
            data = _reply(path)
            require(path.stem == data['request_id'], 'wrong reply filename')
            if path.stem in recorded:
                require(recorded[path.stem] == data, 'conflict with recorded review')
                continue
            row = next((r for r in _pending(state) if r['request_id'] == path.stem), None)
            require(row and all(row[k] == data[k] for k in ('task', 'reviewer', 'handle')),
                    'stale or mismatched request')
            request = root/row['request']
            require(manager.matches(request, manager.encoded(_packet(state, row))),
                    'missing or changed review packet')
            task = None if row['task'] == '@integration' else row['task']
            q.peer_review(task, row['reviewer'], row['handle'], data['decision'], data['note'])
            state = q.snapshot()
            recorded = _receipt_index(state)
        except (ValueError, OSError, RecursionError) as exc:
            # Another process can commit the same veto and immediately dispatch rework.
            state = q.snapshot()
            recorded = _receipt_index(state)
            if data and recorded.get(path.stem) == data:
                continue
            # A veto closes every sibling request for this handle, including a
            # response written simultaneously. Do not stop future watches on it.
            if data and path.stem not in recorded and _superseded(state, recorded, path, data):
                superseded.append(path.stem)
            else:
                issues.append(dict(file=str(path.relative_to(root)), reason=str(exc)))
    return issues, superseded


def _superseded(state, recorded, path, data):
    if data['reviewer'] not in peers.owners(state) or path.stem != data['request_id']:
        return False
    target = _target(state, data['task'], data['reviewer'], data['handle'])
    return target['request_id'] == path.stem and any(
        r['decision'] == 'REQUEST_CHANGES' and r['task'] == data['task']
        and r['handle'] == data['handle'] and r['reviewer'] != data['reviewer']
        for r in recorded.values())


def advance(run, *, collect=True):
    """One finite pass. Publish work and accept explicit peer votes, never execute."""
    root = Path(run)
    q = Queue(root/'run.db')
    with q.transaction(check_inputs=True) as (state, _):
        require(peers.owners(state) and state['plan']['scope'].get('status') == 'ACCEPTED',
                'confirmed mission with required peer review needed')
    for folder in (root/'reviews', root/'reviews'/'requests', root/'reviews'/'replies'):
        require(not folder.is_symlink(), 'expected a local review directory')
        folder.mkdir(mode=0o700, exist_ok=True)
    issues, superseded = _collect(root, q, state) if collect else ([], [])
    manager.dispatch(root, require_feedback=True)
    developers, reviews, verification = [], [], []
    with q.transaction(check_inputs=True) as (state, _):
        if state['state'] == 'OPEN':
            for name, task in state['tasks'].items():
                if task['state'] == 'BUILDING':
                    packet = f"outbox/{name}-{task['attempt']}.json"
                    if not (root/packet).exists():
                        continue  # A concurrent dispatcher is still publishing.
                    require(manager.matches(root/packet, manager.encoded(manager.assignment(state, name))),
                            'developer packet changed')
                    developers.append(dict(task=name, builder=task['builder'], worker=task.get('worker'),
                                           attempt=task['attempt'], request=packet, until=task['until']))
                elif task['state'] == 'QUEUED' and not automatic_assignment(state, name):
                    issues.append(dict(task=name, reason='inspect previous failure or expiry before explicit dispatch'))
        for row in _pending(state):
            path = root/row['request']
            packet = _packet(state, row)
            if not path.exists() and not (root/row['reply']).exists():
                manager.dump(path, packet)
            if manager.matches(path, manager.encoded(packet)):
                reviews.append(row)
            else:
                issues.append(dict(file=row['request'], reason='missing or changed review packet'))
        busy = any(t['state'] == 'CHECKING' for t in state['tasks'].values())
        if not busy:
            for name, panel in _subjects(state):
                if not panel['pending'] and not panel['rejected_by']:
                    verification.append(dict(task=name or '@integration', handle=panel['handle'],
                                             reviewer=state['plan']['scope']['review_plan']['verifier']))
    board = progress(root, state=state) if 'recommendation' in state['plan']['scope'] else {}
    for name, info in board.get('tasks', {}).items():
        if name in board['issues'] or info['stage'] in ('ARTIFACT_CONFLICT', 'WORKFORCE_HOLD'):
            issues.append(dict(task=name, reason=info['stage']))
    return dict(state=state['state'], mission=state['id'], developers=developers, reviews=reviews,
                verification=verification, issues=issues, recorded_reviews=len(_receipt_index(state)),
                superseded=superseded, inspections=board.get('inspections', []),
                clarifications=board.get('clarifications', []))


def watch(run, rounds=1, interval=2):
    """Bounded polling. A verifier or operator takes over at a decision point."""
    require(type(rounds) is int and 1 <= rounds <= 3600 and type(interval) is int and 1 <= interval <= 60,
            'provide 1..3600 rounds at 1..60 second intervals')
    previous = None
    for index in range(rounds):
        report = advance(run)
        if report != previous:
            yield report
            previous = report
        if report['state'] != 'OPEN' or any(report[k] for k in
                                            ('issues', 'verification', 'inspections', 'clarifications')):
            break
        if index + 1 < rounds:
            sleep(interval)
