"""Read-only programme follow-up from one accepted design and queue snapshot."""
from math import isfinite
from time import time

from .engineering import require
from .hierarchy import hierarchy


def _timeline(state, report, now):
    """Compare current handoffs with the approved high scenario, without rescheduling."""
    scope = state['plan']['scope']
    budget = scope['budget_minutes']
    if budget is None:
        budget = scope.get('recommendation',{}).get('management',{}).get('target_minutes')
    high = scope['high']
    events = state['events']
    start = events[0]['at']
    end = max(event['at'] for event in events)
    status = state['state']
    if status in ('OPEN', 'JOINING'):
        observed = time() if now is None else now
        require(type(observed) in (int, float) and isfinite(observed), 'invalid observation time')
        end = max(end, observed)
    seconds = end - start
    elapsed = int(seconds // 60)
    # A positive fraction of a minute remaining still counts as one minute.
    remaining = None if budget is None else max(0, budget - elapsed)
    delayed = []
    for name, task in report['tasks'].items():
        if task['state'] in ('VERIFIED', 'BLOCKED', 'CANCELLED') or task.get('blocked_by'):
            continue
        target = 'verified' if task['state'] in ('SUBMITTED', 'CHECKING') else 'submit'
        due = high['schedule'][name][target]
        if seconds > 60 * due:
            delayed.append((name, due))
    if status == 'CANCELLED':
        signal = 'CANCELLED'
    elif budget is None:
        signal = 'NO_BUDGET'
    elif status == 'READY_FOR_REVIEW':
        signal = 'ON_TIME' if seconds <= budget * 60 else 'MISSED'
    elif seconds >= budget * 60:
        signal = 'MISSED'
    elif status == 'BLOCKED':
        signal = 'BLOCKED'
    else:
        spare = budget - high['elapsed_minutes']
        late = any(seconds > 60 * (due + spare) for _, due in delayed)
        join_target = 60 * (high['integration_start'] + spare)
        waiting = report['join_ready'] or bool(report.get('integration_review'))
        join_late = waiting and seconds > join_target
        if status == 'JOINING':
            # Compare the actual start to its milestone. A timely integration may
            # use its full allowance. Beginning late must preserve the warning.
            joined = next(e['at'] for e in reversed(events) if e['action'] == 'JOIN')
            join_late = joined - start > join_target
        signal = 'AT_RISK' if report['issues'] or late or join_late else 'TRACKING'
    return dict(status=signal, budget_minutes=budget, elapsed_minutes=elapsed,
                remaining_minutes=remaining, delayed_tasks=[k for k, _ in delayed],
                basis='From queue creation until closure. Round elapsed down and remaining up. '
                      'Risk reflects open issues or a high-scenario milestone beyond spare time. '
                      'This is advisory and does not change leases or the approved budget.')


def _escalations(state, report, assignments, timeline):
    status = state['state']
    if status == 'CANCELLED':
        return []
    rows = []
    for name, task in report['tasks'].items():
        if name not in report['issues'] and not task.get('blocked_by'):
            continue
        route = list(reversed(assignments[name]['chain']))
        reason = task.get('failure', task['stage'])
        if task.get('evidence_gap') or task['stage'] in ('PROFILE_UNAVAILABLE','RESOURCE_BUSY'):
            route = ['programme','chief']
            reason = 'EVIDENCE_GAP' if task.get('evidence_gap') else task['stage']
        elif task.get('blocked_by'):
            reason = 'PREREQUISITE_FAILED'
        elif reason == 'BLOCKED' and state['tasks'][name]['history']:
            rejected = state['tasks'][name]['history'][-1]['status'] == 'CHANGES_REQUESTED'
            reason = 'CHANGES_REQUESTED' if rejected else 'VERIFICATION_FAILED'
        rows.append(dict(task=name, owner=route[0], route=route, reason=reason,
                         blocked_by=list(task.get('blocked_by', [])), next_action=task['next_action']))
    if state.get('integration_rejection'):
        rows.append(dict(task=None, owner='chief', route=['chief'],
                         reason='CHANGES_REQUESTED', next_action='Resolve the integration review objection.'))
    elif status == 'BLOCKED' and state['joins']:
        expired = state['events'][-1]['action'] == 'JOIN_EXPIRED'
        rows.append(dict(task=None, owner='quality', route=['quality', 'chief'],
                         reason='INTEGRATION_EXPIRED' if expired else 'INTEGRATION_FAILED',
                         suite=report['integration_reason'],
                         next_action='Review integration evidence before proposing another plan.'))
    if status in ('OPEN', 'JOINING') and timeline['status'] in ('AT_RISK', 'MISSED'):
        rows.append(dict(task=None, owner='programme', route=['programme', 'chief'],
                         reason='DEADLINE_' + timeline['status'],
                         next_action='Review timing with the lead. Keep existing acceptance gates.'))
    return rows


def programme(state, report, *, now=None):
    """Roll up each task's actual owner, including external causes of blocked work."""
    scope = state['plan']['scope']
    require('recommendation' in scope and scope['status'] == 'ACCEPTED'
            and report['mission'] == state['id'] and report['state'] == state['state']
            and report['last_event'] == state['events'][-1], 'expected matching designed mission')
    tree = hierarchy(scope)
    timeline = _timeline(state, report, now)
    tasks = report['tasks']
    excluded = report.get('supervision', {}).get('evidence_gaps', ())
    teams = {}
    for manager, team in tree['teams'].items():
        names = team['tasks']
        blocked_by = {k: list(tasks[k]['blocked_by']) for k in names if tasks[k].get('blocked_by')}
        teams[manager] = dict(parent=team['parent'], tasks=names,
                              verified=sum(tasks[k]['state'] == 'VERIFIED' and k not in excluded for k in names),
                              owners={k: tasks[k]['owner'] for k in names},
                              blockers=[k for k in names if k in report['issues'] or k in blocked_by],
                              blocked_by=blocked_by)
    return dict(timeline=timeline, teams=teams, replan_allowed=state['state'] == 'BLOCKED',
                escalations=_escalations(state, report, tree['assignments'], timeline))
