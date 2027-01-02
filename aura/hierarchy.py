"""Project an existing design into bounded engineering teams. No dispatch or inference."""
from collections import Counter
from copy import deepcopy

from .engineering import digest, require
from .organisation import assemble


def _checked(report):
    """Rebuild file owners and input edges from contracts before trusting role labels."""
    from .design import _contracts, QUALITY_GATE

    work, plan = report['work'], report['recommendation']
    basis = plan['basis']
    units = [unit for module in basis.values() for unit in module['contracts']]
    adaptive = 'management' in plan
    tasks, expected, minutes = _contracts(dict(inputs=plan['inputs'], contracts=units), adaptive=adaptive)
    if adaptive:
        from .team import assess
        team = plan['management']
        policy = {k:v for k,v in team.items() if k in ('project_id','roster','brief','novel','resource',
                                                        'lessons','target_minutes','uncertainties')}
        computed = assess(policy, expected, plan['routing'], {r['module']:[] for r in expected.values()},
                          plan.get('capacity'), minutes, [])
        require(digest(team)==plan['management_id']
                and all(team['roster'][p] in ('core','specialist') for p in computed['active_members'])
                and team['active_members']==computed['active_members']
                and plan['selected']['cap'] <= min(max(1,len(computed['active_members'])),
                                                   team.get('resource',{}).get('slots',4))
                and digest(team['analysis'])==digest(computed['analysis'])
                and team['assigned']==computed['assigned'] and team['project_id']==plan['project_id'],
                'management study or roster changed')
    if 'capacity' in plan:
        from .capacity import apply_forecast
        if not adaptive:
            apply_forecast(plan['capacity'], minutes)
        require(plan['selected']['cap'] <= plan['capacity']['max_parallel_calls'],
                'staffing exceeds capacity')
    require(list(work) == list(expected) and digest(expected) == digest(basis),
            'contract ownership or order differs from design')
    if 'deliverables' in plan or 'coverage' in plan:
        from .design import coverage, coverage_blockers
        trace = coverage(plan['deliverables'], expected)
        require(digest(trace) == digest(plan['coverage']), 'deliverable coverage differs from design')
        problems = coverage_blockers(trace)
        require(not problems or (report['status'] == 'NEEDS_REVISION'
                and all(reason in plan['blockers'] for reason in problems)),
                'unresolved deliverables require a revised plan')
    require(report['acceptance'][-1] == QUALITY_GATE
            and Counter(u['check'] for u in units) == Counter(report['acceptance'][:-1]),
            'module checks differ from acceptance criteria')
    org = assemble(work)
    for task in tasks:
        name = task['id']
        job = dict(**org['assignments'][name], files=[task['module'] + '.py'],
                   needs=task['needs'], build_minutes=minutes[name])
        require(digest(work[name]) == digest(job), 'assignment differs from design for ' + name)

    # Programme and quality are independent of the engineering dispatch tree.
    people = org['people']
    groups = {'coordinator': []}
    counts = Counter(p['role'] for p in people.values())
    for name, person in people.items():
        if person['role'] == 'domain-lead':
            groups[name] = [name]
        elif person['role'] in ('coordinator', 'programme-manager', 'engineering-lead'):
            groups['coordinator'].append(name)
    staff = report['staffing']
    roles = {key: counts[key] for key in
             ('coordinator', 'programme-manager', 'engineering-lead', 'domain-lead')}
    cap = plan['selected']['cap']
    peak = staff['peak_builders']
    from .review_plan import check
    expected_staff = dict(manager_roles=roles, managers=sum(roles.values()), engineers=len(work),
                          cap=cap, peak_builders=peak, **check(report))
    require(type(cap) is int and 1 <= cap <= min(4, len(work), plan['compute']['workers'])
            and type(peak) is int and 1 <= peak <= cap and digest(staff) == digest(expected_staff)
            and peak == max(report['low']['peak_builders'], report['high']['peak_builders'])
            and plan['coordination_seats'] == groups
            and digest([plan['engineering_seats'], plan['verification_seats']]) == digest([cap, 1]),
            'staffing differs from design')
    return people, dict(deepcopy(staff), coordination_seats=len(groups), engineering_seats=cap,
                        verification_seats=1)


def hierarchy(report):
    """Describe direct work and all descendants in mission order, before or after consent.

    This view cannot grant approval. Queue claims still require an accepted run,
    available capacity and verified prerequisites.
    """
    try:
        people, staffing = _checked(report)
    except (KeyError, TypeError, AttributeError, IndexError) as error:
        raise ValueError('expected a complete designed work plan') from error

    teams = {}
    for name, person in people.items():
        if person['role'] in ('coordinator', 'engineering-lead', 'domain-lead'):
            parent = person['manager']
            teams[name] = dict(parent=parent, role=person['role'], children=[], direct=[],
                               tasks=[], incoming=[], outgoing=[])
            if parent:
                teams[parent]['children'].append(name)

    assignments, handoffs = {}, []
    for task, work in report['work'].items():
        manager = work['manager']
        teams[manager]['direct'].append(task)
        chain = []
        while manager:
            teams[manager]['tasks'].append(task)
            chain.append(manager)
            manager = teams[manager]['parent']
        chain.reverse()
        basis = report['recommendation']['basis'][task]
        assignments[task] = dict(deepcopy(work), chain=chain, **deepcopy(basis))

        # Record each named output exactly where it crosses a team boundary.
        # A common ancestor owns both ends, so it has no external handoff.
        for output, producer in sorted(basis['handoffs'].items()):
            source = assignments[producer]
            if source['manager'] == work['manager']:
                continue
            edge = dict(producer=producer, consumer=task, output=output,
                        from_manager=source['manager'], to_manager=work['manager'])
            handoffs.append(edge)
            for lead in source['chain']:
                if lead not in chain:
                    teams[lead]['outgoing'].append(edge)
            for lead in chain:
                if lead not in source['chain']:
                    teams[lead]['incoming'].append(edge)

    plan = report['recommendation']
    if 'coverage' in plan:
        from .design import delivery_contracts
        for name, contract in delivery_contracts(plan['basis'], plan['coverage']).items():
            assignments[name]['delivery'] = deepcopy(contract)
    return dict(teams=teams, assignments=assignments, staffing=staffing, handoffs=handoffs)


def managed_tasks(report, manager):
    """Return the selected manager's subtree only, with no implicit fallback."""
    teams = hierarchy(report)['teams']
    require(isinstance(manager, str) and manager in teams, 'unknown engineering manager')
    return teams[manager]['tasks']


def route(report, task, manager):
    """A parent may coordinate its descendants. The direct lead always retains ownership."""
    job = hierarchy(report)['assignments'][task]
    require(manager in job['chain'], 'assignment outside this manager’s team')
    return dict(requested_by=manager, manager=job['manager'], chain=job['chain'])
