"""Independent, opt-in review of exact proposals before trusted verification.

Receipts live in the mission's existing SQLite event history. The local operator
controls identities and storage. A label is a workflow role, not authentication.
"""
from math import isfinite

from .engineering import digest, require


def owners(state):
    panel = state['plan'].get('scope', {}).get('review_plan', {})
    if not panel.get('required'):
        return []
    result = [r['owner'] for r in panel['reviewers']]
    require(result and len(result) == len(set(result)), 'invalid peer review panel')
    return result


def integration_handle(state):
    from .queue import handle
    require(all(t['state'] == 'VERIFIED' for t in state['tasks'].values()),
            'all tasks must be verified')
    parts = [(name, handle(state, name), digest(t['history'][-1]))
             for name, t in state['tasks'].items()]
    return digest(['integration', state['id'], state['plan_id'], parts])


def subject(state, name):
    from .queue import handle
    if name is None:
        return integration_handle(state)
    require(name in state['tasks'] and state['tasks'][name]['state'] == 'SUBMITTED',
            'no pending review')
    return handle(state, name)


def panel_status(state, name):
    key = subject(state, name)
    votes = [e for e in state['events'] if e['action'] == 'PEER_REVIEW'
             and e.get('task') == name and e['handle'] == key]
    accepted = [e['reviewer'] for e in votes if e['decision'] == 'APPROVE']
    rejected = next((e for e in votes if e['decision'] == 'REQUEST_CHANGES'), None)
    return dict(handle=key, approved=accepted, rejected_by=rejected and rejected['reviewer'],
                pending=[] if rejected else [p for p in owners(state) if p not in accepted])


def inspect_integration(state):
    require(owners(state) and state['state'] == 'OPEN', 'no pending integration review')
    return dict(**panel_status(state, None),
                files={k: v for t in state['tasks'].values() for k, v in t['proposal']['files'].items()},
                checks={name: {key: t['history'][-1][key]['status'] for key in ('public', 'private')}
                        for name, t in state['tasks'].items()})


def _receipt(name, at, reviewer, key, decision, note):
    require(type(note) is str and note.strip() and len(note) <= 2048, 'supply a review note')
    require(decision in ('APPROVE', 'REQUEST_CHANGES'), 'unknown peer review decision')
    require(type(at) in (float, int) and isfinite(at), 'invalid review time')
    event = dict(action='PEER_REVIEW', at=at, reviewer=reviewer, handle=key,
                 decision=decision, note=note.strip())
    if name is not None:
        event['task'] = name
    return dict(event, review_id=digest(event))


def record(state, at, name, reviewer, expected, decision, note):
    from .queue import independent_worker
    require(state['state'] == 'OPEN', 'mission closed')
    require(reviewer in owners(state), 'not an assigned peer reviewer')
    independent_worker(state, reviewer)
    require(subject(state, name) == expected, 'candidate changed')
    new = _receipt(name, at, reviewer, expected, decision, note)
    for event in state['events']:
        if (event['action'] == 'PEER_REVIEW' and event.get('task') == name
                and event['handle'] == expected and event['reviewer'] == reviewer):
            require(new['note'] == event['note'] and decision == event['decision'],
                    'review already recorded')
            return event
    state['events'].append(new)
    return new


def require_approved(state, name):
    if owners(state):
        status = panel_status(state, name)
        require(not status['pending'] and not status['rejected_by'], 'peer review incomplete')


def validate_history(state):
    """Replay peer decisions against actual returned bytes, tickets and check order."""
    panel = owners(state)
    if not panel:
        require('integration_rejection' not in state and not any(e['action'] == 'PEER_REVIEW' for e in state['events']),
                'unexpected peer review')
        return
    tasks = state['tasks']
    rows = {name: iter(t['history']) for name, t in tasks.items()}
    claims, submissions, checks, passed = {}, {}, {}, set()
    votes = {None: {}}
    joining = False
    for event in state['events']:
        action, name = event['action'], event.get('task')
        if action == 'CLAIM':
            claims[name] = event
        elif action == 'SUBMIT':
            claim = claims[name]
            row = next(rows[name], None)
            proposal = (row['returned'] if row and row['status'] != 'PASS' else tasks[name]['proposal'])
            require(proposal['ticket'] == claim['ticket'] and digest(proposal['files']) == event['candidate'],
                    'reviewed candidate changed')
            key = digest([state['id'], name, claim['attempt'], proposal])
            submissions[name] = (key, row)
            votes[name] = {}
        elif action == 'PEER_REVIEW':
            if name is None:
                require(not joining and passed == set(tasks), 'premature integration review')
                key = integration_handle(state)
            else:
                require(name in submissions and name not in checks, 'review outside submission')
                key = submissions[name][0]
            reviewer = event['reviewer']
            require(reviewer in panel and reviewer not in votes[name], 'invalid or duplicate peer')
            require(not any(v['decision'] == 'REQUEST_CHANGES' for v in votes[name].values()),
                    'review after rejection')
            require(event == _receipt(name, event['at'], reviewer, key, event['decision'], event['note']),
                    'peer review receipt changed')
            votes[name][reviewer] = event
        elif action in ('CHECK', 'JOIN'):
            require(name in votes and (name is None or name in submissions), 'missing peer review')
            rejection = next((v for v in votes[name].values() if v['decision'] == 'REQUEST_CHANGES'), None)
            if rejection:
                require(action == 'CHECK' and name is not None, 'integration rejected')
                row = submissions[name][1]
                require(row and row['status'] == 'CHANGES_REQUESTED' and row['execution'] == 'NOT_TESTED'
                        and event['reviewer'] == row['reviewer'] == rejection['reviewer']
                        and rejection['note'] == row['reason'], 'peer rejection differs from feedback')
            else:
                require(set(votes[name]) == set(panel), 'peer review incomplete')
                require(event['reviewer'] == state['plan']['organisation']['integration_reviewer'],
                        'independent verifier required')
            if action == 'JOIN':
                require(passed == set(tasks), 'incomplete integration')
                joining = True
            else:
                require(name not in checks, 'verification already started')
                checks[name] = event['reviewer']
        elif action == 'EXPIRED' and event['stage'] == 'CHECKING':
            require(name in checks, 'unknown verification expiry')
            del checks[name]
        elif action == 'CHECKED':
            require(name in checks and name in submissions, 'unknown verification')
            _, row = submissions.pop(name)
            require(row and row['reviewer'] == checks.pop(name)
                    and row['status'] == event['status'], 'missing review outcome')
            if row['status'] == 'PASS':
                passed.add(name)
    veto = next((e for e in votes[None].values() if e['decision'] == 'REQUEST_CHANGES'), None)
    if veto or 'integration_rejection' in state:
        require(veto and state['state'] == 'BLOCKED' and state['events'][-1] == veto
                and not state['joins'] and not joining
                and state.get('integration_rejection') == veto['review_id'],
                'invalid integration rejection')
    require(passed == {k for k, t in tasks.items() if t['state'] == 'VERIFIED'},
            'verified task lacks review history')
    if state['state'] in ('READY_FOR_REVIEW', 'JOINING'):
        require(joining, 'missing integrated review')
