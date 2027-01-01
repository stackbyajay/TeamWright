"""Allocate independent reviewers. Only an explicit request requires their decisions."""
from .engineering import digest, require
from .organisation import assemble
from .routing import _label


RISKS = frozenset({'complex_subsystem', 'organisational_memory', 'model_migration',
                   'scoring', 'conflicting_evidence'})


def allocate(jobs, request, recommendation=None):
    """One mission-wide panel. Declared risks can only increase review depth."""
    require(isinstance(request, dict) and request.keys() <= {'risks', 'owners', 'required'}
            and type(request.get('required', False)) is bool,
            'review accepts risks, independent owners and a boolean required flag')
    declared = request.get('risks', [])
    require(isinstance(declared, list) and all(isinstance(k, str) and k in RISKS for k in declared)
            and len(set(declared)) == len(declared), 'use distinct known review risks')
    plan = recommendation or {}
    routes = plan.get('routing', {}).get('assignments', {})
    team = plan.get('management', {})
    employees = team.get('workforce', {}).get('employees', {})
    signals = set()
    if len(jobs) > 3:
        signals.add('multiple_subteams')
    if any(len(job['needs']) > 1 for job in jobs.values()):
        signals.add('multiple_predecessors')
    for row in plan.get('basis', {}).values():
        if row['risk'] == 'elevated':
            signals.add('elevated_contract')
        if row['internal_contracts'] >= 3:
            signals.add('multiple_contracts')
    if team.get('novel') or team.get('uncertainties'):
        signals.add('unfamiliar_work')
    if any(employees.get(row['profile'], {}).get('epoch', 1) > 1 and row['trial_skills']
           for row in routes.values()):
        signals.add('replacement_on_trial')

    count = 2 if signals or declared else 1
    roles = ['review-code', 'review-evidence'][:count]
    owners = request.get('owners', roles)
    require(isinstance(owners, list) and len(owners) == count and all(map(_label, owners)),
            f'plan requires exactly {count} independent review owners')
    org = assemble(jobs)
    verifier = org['integration_reviewer']
    engineering = {row['profile'].casefold() for row in routes.values()}
    reserved = {k.casefold() for k in org['people']} | {'coordinator', 'engineering'} | engineering
    reserved.update(p['role'].casefold() for p in org['people'].values())
    reserved.update(k.casefold() for k in team.get('roster', {}))
    require(verifier not in engineering and len({k.casefold() for k in owners}) == count
            and all(k.casefold() not in reserved for k in owners),
            'separate reviewers from one another, engineering, management and verification')
    focus = ['Challenge implementation, edge cases and regressions.',
             'Challenge assumptions, test coverage and conflicting evidence independently.']
    if request.get('required'):
        workers = {'provider-' + name.casefold() for name in jobs}
        require(not workers.intersection(k.casefold() for k in owners),
                'reviewer conflicts with provider worker')
    return dict(status='PLANNED', verifier=verifier, declared=sorted(declared),
                signals=sorted(signals), reviewers=[
                    dict(role=role, owner=owner, focus=focus[i])
                    for i, (role, owner) in enumerate(zip(roles, owners))],
                coverage=list(jobs), integration=True, named_owners='owners' in request,
                **({'required': True} if request.get('required') else {}))


def attach(report, panel):
    """The original schedule models a serial verifier. Panel time is separate."""
    report['review_plan'] = panel
    if panel.get('required'):
        report['assumptions'].append('All assigned peers must approve each submission before verification and the combined candidate before integration.')
    report['staffing'].update(verifiers=1, reviewers=len(panel['reviewers']))
    report['assumptions'].extend([
        'The scheduled reviewer is the quality verifier. Each additional reviewer covers the whole mission.',
        'The schedule excludes additional reviewer time. Confirm availability separately before release.'
    ])


def check(report):
    """Recompute designed mission staffing from the declared policy and contract graph."""
    plan = report['recommendation']
    if type(plan['version']) is int and plan['version'] == 1:
        require('review_plan' not in report and 'review_request' not in plan,
                'review plan differs from legacy design')
        return {'reviewers': 1}
    require(type(plan['version']) is int and plan['version'] == 2, 'unknown staffing version')
    expected = allocate(report['work'], plan['review_request'], plan)
    require(digest(report['review_plan']) == digest(expected), 'review assignments differ from design')
    return dict(reviewers=len(expected['reviewers']), verifiers=1)
