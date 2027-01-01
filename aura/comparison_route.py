"""Route a frozen benchmark contract without onboarding, dispatch or skill credit.

Each role is a prompt for the same local model. The two team arms share one
declaration. Only the dynamic arm asks the planner to use the trial skill tags.
No employee, verified skill, saved outcome or workforce credential is created.
"""
from . import allocate, design, routing
from .engineering import digest, require

MODEL = 'qwen2.5-coder:3b'
ENDPOINT = 'http://127.0.0.1:11555/api/chat'
ROLES = ('bounds', 'sequence', 'summary')
BRIEFS = {
    'generalist': 'Implement the contracts together. Check boundary values, ordering and combined results.',
    'bounds': 'Focus on boundary values, exact comparisons and valid ranges. Follow the full contract.',
    'sequence': 'Focus on order, state transitions and repeated values. Follow the full contract.',
    'summary': 'Focus on combining results, empty cases and exact output shape. Follow the full contract.',
}


def _contract(case):
    """Pass only public contracts to the existing interface and dependency checks."""
    parts = case.get('parts') if isinstance(case, dict) else None
    require(isinstance(parts, list) and len(parts) == 3 and all(
        isinstance(p, dict) and {'name', 'spec', 'skill', 'needs'} <= p.keys()
        and p['skill'] in ROLES for p in parts), 'expected three labelled benchmark functions')
    names = [p['name'] for p in parts]
    require({p['skill'] for p in parts} == set(ROLES) and
            [p['needs'] for p in parts] == [[], [], names[:2]],
            'expected one of each skill and two independent inputs to a final function')
    contracts = [dict(module=p['name'], reads=p['needs'], produces=p['name'],
                      check=p['spec'], risk='standard') for p in parts]
    _, basis, _ = design._contracts(dict(inputs=[], contracts=contracts))
    return names, basis, {p['name']: [p['skill']] for p in parts}


def route(case, arm):
    """Return a reproducible assignment by function name, preserving public order."""
    require(arm in ('solo', 'fixed', 'dynamic'), 'unknown comparison arm')
    names, basis, needs = _contract(case)
    identity = dict(kind='ollama', model=MODEL, endpoint=ENDPOINT)
    allocate.check_transport(identity)
    roster = ['generalist'] if arm == 'solo' else list(ROLES)
    declaration = dict(kind='BENCHMARK_ROLES', model=MODEL, identity=digest(identity),
                       roster={r: BRIEFS[r] for r in roster})
    report = dict(arm=arm, declaration=declaration, qualification=False, dispatch=False,
                  contract_id=digest([names, basis, needs]))

    if arm != 'dynamic':
        owners = roster * 3 if arm == 'solo' else roster
        report['assignments'] = dict(zip(names, owners, strict=True))
        report['policy'] = 'one_call' if arm == 'solo' else 'fixed_position'
        return report

    # Use the planning layer directly. Bind its ranking snapshot to this experiment
    # only. This is deliberately not an employee database or a valid induction.
    roles = dict(declaration, seal=digest(declaration))
    team = dict(roster=dict.fromkeys(roster, 'core'), workforce=roles)
    policy = dict(version=1, workforce=roles['seal'], settings={}, history=[], performance={})
    profiles = {role: routing.describe(identity, [role]) for role in roster}
    rule = dict(needs=needs, profiles=profiles, records=[])
    plan, blockers = routing.plan(rule, basis, team=team,
                                  delegation=dict(policy, seal=digest(policy)))
    require(not blockers and plan['assignments'].keys() == basis.keys(),
            'incomplete benchmark allocation')
    by_name = {row['module']: plan['assignments'][task]['profile']
               for task, row in basis.items()}
    require(set(by_name.values()) == set(ROLES), 'each team role must own one function')
    report.update(assignments={name: by_name[name] for name in names},
                  policy='declared_trial_skills', routing=plan)
    return report
