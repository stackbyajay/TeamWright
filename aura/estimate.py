"""Forecast one pass through a mission from the lead's minute estimates."""
from collections import Counter
from collections.abc import Mapping
from graphlib import TopologicalSorter

from .engineering import require
from .organisation import assemble


def _scenario(edges, order, cap, build, review, integration, members):
    # Dependency bound with unlimited seats and no wait for a reviewer.
    finish, paths = {}, {}
    for name in order:
        parent = max(edges[name], key=finish.get, default=None)
        finish[name] = finish.get(parent, 0) + build[name] + review
        paths[name] = paths.get(parent, []) + [name]
    last = max(finish, key=finish.get)

    # A reservation only opens at verification completion. Jump to that
    # event each iteration instead of advancing the clock minute by minute.
    schedule, active, verified = {}, {}, set()
    now = peak = 0
    while len(verified) < len(edges):
        for name, needs in edges.items():
            if len(active) == cap:
                break
            if members.get(name) and any(members.get(k)==members[name] for k in active):
                continue
            if name not in schedule and verified.issuperset(needs):
                active[name] = now + build[name]
                schedule[name] = dict(start=now, submit=active[name])
        peak = max(peak, sum(submit > now for submit in active.values()))
        # dict insertion order breaks simultaneous submissions by dispatch order.
        name = min(active, key=active.get)
        start = max(now, active.pop(name))
        now = start + review
        schedule[name].update(review=start, verified=now)
        verified.add(name)
    return dict(elapsed_minutes=now + integration,
                effort_minutes=sum(build.values()) + len(edges) * review + integration,
                critical_path_minutes=finish[last] + integration, critical_path=paths[last],
                peak_builders=peak, schedule=schedule, integration_start=now)


def estimate(jobs, cap, effort, review, integration):
    """Forecast two input scenarios. Time offsets count from the first dispatch."""
    require(isinstance(jobs, Mapping) and 1 <= len(jobs) <= 12, 'expected 1..12 tasks')
    require(type(cap) is int and 1 <= cap <= 4, 'cap must be 1..4')
    require(isinstance(effort, Mapping) and jobs.keys() == effort.keys(),
            'provide build estimates for exactly the planned tasks')
    for pair in (*effort.values(), review, integration):
        require(isinstance(pair, (list, tuple)) and len(pair) == 2 and
                all(type(n) is int for n in pair) and 0 < pair[0] <= pair[1],
                'expected positive, ordered whole minutes [low, high]')
    edges = {}
    for name, job in jobs.items():
        require(isinstance(name, str) and name.strip() and isinstance(job, Mapping),
                'invalid task')
        needs = job.get('needs')
        require(isinstance(needs, list) and all(isinstance(n, str) and n in jobs for n in needs)
                and len(set(needs)) == len(needs), 'invalid dependencies')
        edges[name] = needs
    order = list(TopologicalSorter(edges).static_order())  # CycleError is a ValueError.
    low, high = (_scenario(edges, order, cap, {n: effort[n][i] for n in jobs},
                           review[i], integration[i],
                          {n:job.get("member") for n,job in jobs.items()}) for i in (0, 1))

    people = assemble(jobs)['people']
    counts = Counter(person['role'] for person in people.values())
    managers = {role: counts[role] for role in
                ('coordinator', 'programme-manager', 'engineering-lead', 'domain-lead')}
    staffing = dict(managers=sum(managers.values()), manager_roles=managers,
                    engineers=counts['engineer'], reviewers=counts['verification-lead'],
                    cap=cap, peak_builders=max(low['peak_builders'], high['peak_builders']))
    return dict(staffing=staffing, low=low, high=high, assumptions=[
        'Counts represent assigned roles. Peak builders count simultaneous builds.',
        'Use the first eligible tasks in mission order. Hold each slot through verification.',
        'One independent reviewer takes earliest submissions first. Dispatch order breaks ties.',
        'Elapsed and effort include final integration. The dependency bound ignores resource waits.',
        'Assume one successful pass within leases. Exclude staffing, coordination, retries and approval.',
        'Low and high describe input durations. Changes to review order can change elapsed time.'
    ])


def planning_ceiling(jobs, cap, effort, review, integration):
    """Bound elapsed minutes for validated inputs under estimate's one-pass model.

    Dispatch as soon as a slot opens and start the next review as soon as
    there is a submission and the reviewer is free. Any mix of durations in
    the supplied ranges is covered. This allows some impossible review orders
    and can overestimate time. It excludes retries, idle delays and approval.
    """
    # For each reachable pair of verified and outstanding task sets, keep
    # upper bounds on the clock and on each outstanding submission time.
    empty = frozenset()
    states = {(empty, empty): (0, {})}
    for _ in jobs:
        following = {}
        for (done, _active), (now, pending) in states.items():
            submits = pending.copy()
            for name, job in jobs.items():
                if len(submits) == cap:
                    break
                if job.get('member') and any(jobs[k].get('member')==job['member'] for k in submits):
                    continue
                if name not in done and name not in submits and done.issuperset(job['needs']):
                    submits[name] = now + effort[name][1]
            # The first submission is no later than the minimum upper bound,
            # but it need not be the task with that bound. Keep every choice.
            end = max(now, min(submits.values())) + review[1]
            for name in submits:
                remaining = submits.copy()
                del remaining[name]
                key = (done | {name}, frozenset(remaining))
                if key in following:
                    prior, times = following[key]
                    # Maximise each component separately to retain all paths.
                    for other in remaining:
                        remaining[other] = max(remaining[other], times[other])
                    following[key] = (max(prior, end), remaining)
                else:
                    following[key] = (end, remaining)
        states = following
    end, _ = states[(frozenset(jobs), empty)]
    serial = sum(pair[1] for pair in effort.values()) + len(jobs) * review[1]
    return min(end, serial) + integration[1]
