"""Independent offline cross-check for structured team plans.

Run from the repository root, or pass the repository directory as the argument.
All inputs are generated. No mission is created and no candidate code is run.
The effort assumptions are taken from the plan. The checks exercise graph
construction, resource accounting and scheduling given those assumptions.
"""
import collections
from copy import deepcopy
import json
from pathlib import Path
import random
import sys

SEED = 400719
FAMILIES = ('chain', 'parallel', 'fanout', 'fold', 'mixed', 'grouped')
# Coordinator and programme roles, plus the lead and subteams for larger jobs.
MANAGERS = {1: 2, 2: 3, 3: 3, 4: 5, 5: 6, 6: 6, 7: 6, 8: 6, 9: 6,
            10: 10, 11: 10, 12: 12}


def sample(n, kind, rng):
    """Generate a known DAG, then shuffle the interface declarations."""
    expected, contracts = {}, []
    for i in range(n):
        before = list(range(i))
        if kind == 'chain':
            parents = before[-1:]
        elif kind == 'parallel':
            parents = []
        elif kind == 'fanout':
            parents = before[:1]
        elif kind == 'fold':
            parents = before[-3:] if i % 3 == 0 else []
        else:
            parents = rng.sample(before, rng.randint(0, min(i, 3)))
        name = f'module_{i:02d}'
        expected[name] = {f'module_{p:02d}' for p in parents}
        sources = [f'output_{p}' for p in parents] or ['raw']
        contracts.append(dict(module=name, reads=sources, produces=f'output_{i}',
                              check=f'Check output {i} against the reference.',
                              risk=rng.choice(['standard', 'elevated'])))
        if kind == 'grouped' and i % 2 == 0:
            contracts.append(dict(module=name, reads=['raw'], produces=f'notes_{i}',
                                  check=f'Report conversion count {i}.', risk='elevated'))
    rng.shuffle(contracts)
    return dict(goal='Transform the input records.', outcome='Return mapped records.',
                inputs=['raw'], constraints=['Preserve the original records.'],
                questions={}, contracts=contracts,
                limits=dict(workers=4, tokens_per_call=512, total_output_tokens=n * 512,
                            seconds_per_call=300)), expected


def timeline(prereqs, length, check, join, cap):
    """One simulated minute per tick, one reviewer, a slot until verification."""
    done = set()
    remaining = dict(prereqs)
    builders, arrivals, reviews, approvals = {}, {}, {}, {}
    occupied = 0
    submitted = []
    active = None
    peak = 0
    serial = sum(length.values()) + len(length) * check
    for t in range(serial + 1):
        if active is not None and t == reviews[active] + check:
            approvals[active] = t
            done.add(active)
            occupied -= 1
            active = None
        if len(done) == len(prereqs):
            records = {k: dict(start=builders[k], submit=arrivals[k],
                               review=reviews[k], verified=approvals[k]) for k in prereqs}
            return dict(elapsed_minutes=t + join, effort_minutes=serial + join,
                        integration_start=t, peak_builders=peak, schedule=records)
        for task, start in builders.items():
            if start + length[task] == t:
                submitted.append(task)
                arrivals[task] = t
        if submitted and active is None:
            active = submitted.pop(0)
            reviews[active] = t
        for task in list(remaining):
            if occupied < cap and remaining[task] <= done:
                del remaining[task]
                builders[task] = t
                occupied += 1
        peak = max(peak, len(builders) - len(arrivals))
    raise AssertionError('Simulator could not finish within the serial duration.')


def graph(result, expected):
    tasks = result['mission']['tasks']
    assert len(tasks) == len(expected)
    ids = {t['id']: t['module'] for t in tasks}
    assert len(ids) == len(tasks) and set(ids.values()) == set(expected)
    prereqs = {}
    for task in tasks:
        needs = task['needs']
        assert len(needs) == len(set(needs)) and set(needs) <= prereqs.keys()
        assert {ids[p] for p in needs} == expected[task['module']]
        prereqs[task['id']] = set(needs)
    return prereqs


def runs(scope, prerequisites, cap, rng):
    effort = scope['work_minutes']
    review = scope['review_minutes']
    join = scope['integration_minutes']
    assert set(effort) == set(prerequisites)
    pairs = [*effort.values(), review, join]
    assert all(len(p) == 2 and 0 < p[0] <= p[1] for p in pairs)
    assert all(p[1] <= 55 for p in effort.values())
    for index in range(10):
        def select(pair):
            return pair[index] if index < 2 else rng.randint(*pair)
        yield timeline(prerequisites, {k: select(pair) for k, pair in effort.items()},
                       select(review), select(join), cap)


def main():
    if not __debug__:
        raise SystemExit('Use a regular interpreter with assertions enabled.')
    root = Path(sys.argv[1] if len(sys.argv) > 1 else '.').resolve()
    sys.path.insert(0, str(root))
    from aura.design import design
    rng = random.Random(SEED)
    counts = collections.Counter()
    for n in range(1, 13):
        for family in FAMILIES:
            spec, expected = sample(n, family, rng)
            try:
                exercise(spec, expected, design, rng, counts)
            except Exception:
                print(f'Failed synthetic case with {n} modules, shape {family}.', file=sys.stderr)
                raise
    failure_controls(design, counts)
    print(json.dumps(dict(seed=SEED, families=FAMILIES, counts=dict(counts),
                          result='PASS'), indent=2))


def exercise(spec, expected, design, rng, counts):
    from aura.intake import forecast

    n = len(expected)
    plan = design(deepcopy(spec))
    same = design(spec)
    assert same == plan
    prereqs = graph(plan, expected)
    reversed_spec = dict(spec, contracts=list(reversed(spec['contracts'])))
    reorder = design(reversed_spec)
    assert reorder['mission'] == plan['mission']
    assert reorder['scope']['work_minutes'] == plan['scope']['work_minutes']
    rec, scope = plan['recommendation'], plan['scope']
    options = rec['options']
    maximum = min(4, n)
    assert [o['cap'] for o in options] == list(range(1, maximum + 1))
    assert not rec['blockers']
    assert rec['verification_seats'] == 1
    assert len(rec['coordination_seats']) == MANAGERS[n] - (1 if n == 1 else 2)
    assigned = [role for group in rec['coordination_seats'].values() for role in group]
    assert len(set(assigned)) == len(assigned) == MANAGERS[n]
    assert {'chief', 'programme'} <= set(assigned) and 'quality' not in assigned
    assert ('engineering' in assigned) == (n > 1)
    compute = rec['compute']
    assert compute['calls'] == n and compute['attempts_per_task'] == 1
    assert compute['output_ceiling'] == n * spec['limits']['tokens_per_call']
    assert compute['serialized_seconds'] == n * spec['limits']['seconds_per_call']
    simulated = {}
    for row in options:
        k = row['cap']
        schedules = list(runs(scope, prereqs, k, rng))
        lo, hi = schedules[:2]
        simulated[k] = lo, hi
        assert (row['low'], row['high']) == (lo['elapsed_minutes'], hi['elapsed_minutes'])
        assert row['fits_deadline']
        assert max(item['elapsed_minutes'] for item in schedules) <= row['ceiling'] <= hi['effort_minutes']
        counts['options'] += 1
        counts['endpoint_simulations'] += 2
        counts['mixed_duration_simulations'] += len(schedules) - 2
    chosen = min(simulated, key=lambda k: (simulated[k][1]['elapsed_minutes'],
                                            simulated[k][0]['elapsed_minutes'], k))
    assert rec['selected'] == options[chosen - 1]
    assert scope['cap'] == chosen == rec['engineering_seats']
    jobs = {t['id']: dict(needs=t['needs'], files=[t['module']+'.py'])
            for t in plan['mission']['tasks']}
    report = forecast(spec['goal'], jobs, scope, chosen, {}, None)
    staff = report['staffing']
    assert report['status'] == 'AWAITING_CONFIRMATION'
    assert staff['engineers'] == n and staff['reviewers'] == 1
    assert staff['cap'] == chosen and staff['managers'] == MANAGERS[n]
    assert staff['peak_builders'] == max(v['peak_builders'] for v in simulated[chosen])
    for scenario, predicted in zip(('low', 'high'), simulated[chosen], strict=True):
        for key, value in predicted.items():
            assert report[scenario][key] == value, (scenario, key, value, report[scenario][key])
    for limit in range(1, 5):
        limited = design(spec, cap=limit)['recommendation']
        assert limited['options'] == options[:limit]
        assert limited['selected'] == min(options[:limit], key=lambda r:(r['high'], r['low'], r['cap']))
        counts['worker_limits'] += 1
    for deadline in sorted({1, *(o['ceiling'] for o in options)}):
        constrained = design(spec, budget=deadline)['recommendation']
        fit = [r['cap'] for r in options if r['ceiling'] <= deadline]
        assert bool(constrained['blockers']) == (not fit)
        if fit:
            assert constrained['selected']['cap'] == min(fit)
        counts['deadline_limits'] += 1
    tight = deepcopy(spec)
    tight['limits']['total_output_tokens'] -= 1
    assert design(tight)['recommendation']['blockers']
    counts['token_shortfalls'] += 1
    counts['projects'] += 1
    counts['assignments'] += n
    counts['extra_contracts_grouped'] += len(spec['contracts']) - n


def failure_controls(design, counts):
    rng = random.Random(SEED + 1)
    spec, _ = sample(3, 'chain', rng)
    spec['contracts'].sort(key=lambda row: row['module'])
    def reject(s, **kwargs):
        try:
            design(s, **kwargs)
        except ValueError:
            counts['invalid_designs_rejected'] += 1
        else:
            raise AssertionError((s, kwargs))
    reject(spec, budget=True)
    reject(spec, cap=0)
    reject(spec, cap=True)
    reject(sample(13, 'chain', rng)[0])
    reject(dict(spec, contracts=[]))
    reject(dict(spec, inputs=['raw', 'output_0']))
    reject(dict(spec, inputs=[]))
    for index, edits in (
            (0, dict(reads=['output_2'])),
            (0, dict(reads=['output_0'])),
            (2, dict(module='module_00')),  # Grouping would create a circular handoff.
            (2, dict(produces='output_0')),
            (0, dict(risk='unknown')),
            (0, dict(reads=['raw', 'raw'])),
            (2, dict(module='test_module_00')),
            (0, dict(module='integrated')),
            (0, dict(check=''))):
        altered = deepcopy(spec)
        altered['contracts'][index].update(edits)
        reject(altered)
    for field in spec['limits']:
        reject(dict(spec, limits=dict(spec['limits'], **{field: True})))


if __name__ == '__main__':
    main()
