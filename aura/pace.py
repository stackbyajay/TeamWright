"""Estimate local work from verified, single-pass mission clocks. No queue writes."""
from math import ceil, floor, isfinite
from pathlib import Path
from statistics import median

from .engineering import digest, require
from .estimate import estimate
from .retrospective import _snapshot, report

MODES = ('FIXTURE', 'MANUAL')


def _seconds(value):
    require(type(value) in (int, float) and 0 <= value < 1e13 and isfinite(value),
            'missing or invalid elapsed seconds')
    return value


def observe(root):
    """Bind the timing report and the design to the same stable queue generation."""
    state = _snapshot(Path(root))
    clock = report(root)
    require(clock['mission'] == state['id'] and clock['plan_id'] == state['plan_id']
            and digest(state) == digest(_snapshot(Path(root))), 'queue changed during observation')
    return state, clock


def sample(root, mode):
    state, clock = observe(root)
    scope = state['plan']['scope']
    rec = scope['recommendation']
    require(mode in MODES and clock['mode'] == mode and clock['integration'] == 'PASS'
            and clock['overall']['stage'] == 'READY_FOR_REVIEW'
            and clock['overall']['outcome'] in ('EARLY', 'ON_TIME', 'LATE'),
            'use completed, verified local missions of the selected mode')
    require(not {'management', 'routing', 'application'} & rec.keys()
            and 'wav_prediction' not in rec['compute'],
            'select plain local design missions without routing or custom timings')
    # The scheduler already reserves the verifier. Exclude the portion of
    # each review wait spent checking a different task.
    last_end = 0
    contention = {}
    submissions = {}
    for event in state['events']:
        if event['action'] == 'SUBMIT':
            submissions[event['task']] = event['at']
        if event['action'] == 'CHECK':
            name = event['task']
            require(name in submissions and last_end <= event['at'], 'invalid review order')
            contention[name] = max(0, last_end - submissions[name])
        if event['action'] == 'CHECKED':
            last_end = event['at']
    units = []
    for name, row in clock['tasks'].items():
        require(row['stage'] == 'VERIFIED' and row['mode'] == mode
                and row['provider_seconds'] is None and state['tasks'][name]['attempt'] == 1,
                'use one verified local attempt per task')
        # Observed work includes startup and handoff after reservation. Dispatch
        # waiting can overlap occupied seats and is already modeled by the queue.
        active = _seconds(row['actual_seconds'])
        pickup = row['pickup_wait_seconds']
        if pickup is not None:
            active += _seconds(pickup)
        wait = _seconds(row['review_wait_seconds'])
        review = _seconds(row['review_seconds']) + max(0, wait - contention[name])
        require(active > 0 and review > 0, 'insufficient resolution for task timing')
        units.append(dict(task=name, weight=row['estimate_minutes'][0],
                          build_seconds=round(active, 6), review_seconds=round(review, 6)))
    events = state['events']
    last_review = max(e['at'] for e in events if e['action'] == 'CHECKED')
    tail = _seconds(events[-1]['at'] - last_review)
    require(tail > 0, 'insufficient resolution for integration timing')
    return dict(mission=state['id'], plan_id=state['plan_id'], events=digest(events),
                completed_at=events[-1]['at'], mode=mode, tasks=units,
                integration_seconds=round(tail, 6), total_seconds=_seconds(clock["overall"]["actual_seconds"]))


def fit(roots, mode):
    """Each mission contributes one median rate so large jobs do not dominate."""
    require(mode in MODES and 1 <= len(roots) <= 32, 'select 1..32 local history runs')
    rows = [sample(root, mode) for root in roots]
    require(len({row['mission'] for row in rows}) == len(rows)
            and len({row['events'] for row in rows}) == len(rows), 'duplicate timing history')
    rows.sort(key=lambda row: row['mission'])
    builds = [median(t['build_seconds'] / t['weight'] for t in r['tasks']) for r in rows]
    reviews = [median(t['review_seconds'] for t in r['tasks']) for r in rows]
    tails = [r['integration_seconds'] for r in rows]

    def band(values):
        # Planning scenarios only. Keep more uncertainty with little history.
        pad = 0.5 if len(rows) < 3 else 0.25
        return [min(values) * (1-pad), median(values), max(values) * (1+pad)]

    return dict(mode=mode, observations=rows, history_id=digest(rows),
                basis='LIMITED' if len(rows) < 3 else 'HISTORICAL',
                seconds_per_weight=band(builds), review_seconds=band(reviews),
                integration_seconds=band(tails))


def forecast(draft, profile):
    """Use the normal reservation and serial verifier model, in whole seconds."""
    rec = draft['recommendation']
    original = rec['selected']
    if profile is None:
        return dict(basis='UNMEASURED', low=60*original['low'], high=60*original['high'],
                    typical=None, unit='seconds')
    jobs = {t['id']: dict(needs=t['needs']) for t in draft['mission']['tasks']}
    weights = draft['scope']['work_minutes']

    def seconds(rates, weight=1):
        return [max(1, f(n*weight)) for f, n in zip((floor, round, ceil), rates, strict=True)]

    effort = {k: seconds(profile['seconds_per_weight'], v[0]) for k, v in weights.items()}
    review = seconds(profile['review_seconds'])
    integration = seconds(profile['integration_seconds'])

    def simulate(i, j):
        def pair(v):
            return [v[i], v[j]]
        # The scheduler uses integer time steps. Its result keys say minutes,
        # but supplying seconds consistently yields the same schedule in seconds.
        return estimate(jobs, original['cap'], {k: pair(v) for k, v in effort.items()},
                        pair(review), pair(integration))

    bounds = simulate(0, 2)
    typical = simulate(1, 1)['low']['elapsed_minutes']
    totals = [bounds[k]['elapsed_minutes'] for k in ('low', 'high')] + [typical]
    return dict(basis=profile['basis'], low=min(totals), typical=typical, high=max(totals),
                unit='seconds', build_seconds=effort, review_seconds=review,
                integration_seconds=integration)
