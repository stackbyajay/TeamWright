"""Run one coordinator cycle on a confirmed workforce mission. Never execute a worker."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

from . import manager, workforce
from .engineering import require
from .progress import progress
from .queue import Queue
from .worker import recheck


def _restore_allowed(root, state, name):
    """Repair a missing packet only for the same current employee and checked inputs."""
    try:
        with workforce.gate(state['plan']['scope'], name):
            recheck(root, state, state['plan']['jobs'][name]['needs'])
    except (ValueError, OSError, KeyError, IndexError, TypeError, AttributeError, sqlite3.Error):
        return False
    return True


def _report(before, current):
    board = current['supervision']
    recommendation = current['scope']['recommendation']
    jobs = current['hierarchy']['assignments']
    observed, pickups, tasks = [], [], {}
    for name, info in current['tasks'].items():
        job = jobs[name]
        route = recommendation['routing']['assignments'][name]
        task = board['tasks'][name]
        if info['attempt'] > before['tasks'][name]['attempt']:
            observed.append(name)
        stage = 'WORKFORCE_HOLD' if name in board['admission_holds'] else task['stage']
        row = tasks[name] = dict(module=job['module'], needs=job['needs'], chain=job['chain'],
            manager=job['manager'], builder=job['builder'], reviewer=job['reviewer'],
            profile=route['profile'], model=route['model'], mode=route['mode'],
            owner=task['owner'], next_action=task['next_action'], stage=stage,
            attempt=info['attempt'], waiting_for=info['waiting_for'],
            blocked_by=info.get('blocked_by', []), review=task['review'])
        if 'delegation' in recommendation:
            study = recommendation['delegation']['tasks'][name]
            require(study['selected'] == route['profile'], 'allocation differs from assignment')
            row.update(complexity=study['complexity'], budget_adjusted=study['budget_adjusted'],
                       alternatives_for_review=study['alternatives'])
        if (stage == 'AWAITING_PICKUP' and name in board['ready']
                and board['approval_current'] and current['state'] == 'OPEN'):
            row['packet'] = f"outbox/{name}-{info['attempt']}.json"
            pickups.append(name)
    return dict(mission=board['mission'], plan_id=board['plan_id'], event_id=board['event_id'],
                state=board['state'], next_owner=board['next_owner'], next_action=board['next_action'],
                approval_current=board['approval_current'], slots=current['slots'],
                claims_observed=observed, awaiting_pickup=pickups, tasks=tasks,
                integration=board['integration']['status'], recovery=board['recovery'],
                admission_holds=board['admission_holds'], evidence_gaps=board['evidence_gaps'],
                escalations=board['escalations'], replan_allowed=board['replan_allowed'],
                provider_calls=0, authority_granted=False)


def step(run):
    """Advance the initial eligible window once. Workers, inspection and QA are separate."""
    root = Path(run)
    queue = Queue(root / 'run.db')
    state = queue.snapshot()
    scope = state['plan'].get('scope', {})
    plan = scope.get('recommendation', {})
    require(scope.get('status') == 'ACCEPTED' and scope.get('approval') == 'explicit'
            and 'workforce' in plan.get('management', {}) and 'routing' in plan,
            'expected a confirmed workforce design')
    before = progress(root, state=state)
    board = before['supervision']
    if state['state'] != 'OPEN' or not board['approval_current']:
        return _report(before, before)

    # Claims still pass through the queue's atomic capacity, team, agreement and
    # handoff gates. An available employee cannot inherit another employee's job.
    for name, info in before['tasks'].items():
        if info['stage'] == 'MISSING_PACKET':
            if not _restore_allowed(root, state, name):
                continue
        elif name not in before['dispatchable'] or name not in board['ready']:
            continue
        try:
            manager.dispatch(root, manager=info['manager'], only=name, detailed=True)
        except ValueError:
            # A changed employee may have lost admission since the first
            # snapshot. Continue other work only for a confirmed hold.
            refreshed = progress(root)['supervision']
            if not refreshed['approval_current'] or name not in refreshed['admission_holds']:
                raise
    return _report(before, progress(root))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    args = parser.parse_args(argv)
    try:
        result = step(args.run)
    except (ValueError, OSError, KeyError, IndexError, TypeError, AttributeError, sqlite3.Error):
        print('Cannot delegate. Check the confirmed mission, workforce and packet records.',
              file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, allow_nan=False))
    return int(bool(result['escalations']) or result['state'] in ('CANCELLED', 'BLOCKED'))


if __name__ == '__main__':
    sys.exit(main())
