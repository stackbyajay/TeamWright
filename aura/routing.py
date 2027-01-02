"""Match task skills to approved profiles. Planning never opens a prior run.

Records are trusted operator inputs on a cooperative host. Their digests detect
accidental drift, not forgery. Only qualify() can replay inspected code.
"""
from pathlib import Path
import re

from . import providers
from .engineering import digest, require


def _label(value):
    return isinstance(value, str) and re.fullmatch(r'[a-zA-Z][a-zA-Z0-9_.-]{0,63}', value)


def _hex(value, size=64):
    return isinstance(value, str) and len(value) == size and re.fullmatch('[0-9a-f]+', value)


def _skills(values, *, optional=False):
    require(isinstance(values, list) and (optional or values)
            and all(map(_label, values)) and len(values) == len(set(values)),
            'expected distinct skill names')
    return sorted(values)


def describe(config, trial_skills):
    """Freeze the original provider settings without copying private endpoints or key names."""
    providers.validate(config)
    return dict(kind=config['kind'], model=config['model'], fingerprint=digest(config),
                trial_skills=_skills(trial_skills, optional=True))


def _identity(profile):
    kind, model, fingerprint = profile['kind'], profile['model'], profile['fingerprint']
    require(kind in (*providers.ENDPOINTS, 'custom') and providers._model_name(model)
            and _hex(fingerprint), 'expected a model with a pinned profile')
    if kind == 'ollama':
        providers._ollama_name(model)
    return kind, model, fingerprint


def _attestation(record):
    fields = {'mission', 'plan_id', 'ticket', 'task', 'profile', 'kind', 'model',
              'fingerprint', 'skills', 'agreement_source', 'mode', 'status',
              'source', 'integrated', 'receipt', 'id'}
    require(isinstance(record, dict) and record.keys() == fields
            and record['id'] == digest({k: v for k, v in record.items() if k != 'id'})
            and _hex(record['mission'], 24) and _hex(record['ticket'], 32)
            and all(_hex(record[k]) for k in ('plan_id', 'source', 'integrated', 'receipt'))
            and _label(record['profile']) and record['task'] in tuple('abcdefghijkl')
            and record['status'] == 'PASS', 'invalid qualification record')
    _skills(record['skills'])
    kind, _, _ = _identity(record)
    source = record['agreement_source']
    require((kind == 'custom' and source in ('operator', 'demo_replay')
             and record['mode'] == 'FIXTURE')
            or (kind != 'custom' and source == 'operator' and record['mode'] == 'EVIDENCED'),
            'conflicting qualification source or mode')


def plan(rule, basis, *, capacity=None, limits=None, team=None, delegation=None):
    """Require complete coverage by one profile. Repeated examples add no extra weight."""
    require(isinstance(rule, dict) and {'needs', 'profiles', 'records'} <= rule.keys() <= {'needs', 'profiles', 'records', 'overrides'},
            'supply module needs, profiles and qualification records')
    needs, profiles, records = rule['needs'], rule['profiles'], rule['records']
    require(isinstance(needs, dict) and needs.keys() == {row['module'] for row in basis.values()},
            'specify skills for exactly the planned modules')
    require(isinstance(profiles, dict) and isinstance(records, list), 'invalid profile or evidence list')
    coverage, trials = {}, {}
    for name, profile in profiles.items():
        require(_label(name) and isinstance(profile, dict)
                and profile.keys() == {'kind', 'model', 'fingerprint', 'trial_skills'},
                'invalid named profile description')
        _identity(profile)
        trials[name] = set(_skills(profile['trial_skills'], optional=True))
        coverage[name] = {}
    from . import task_override
    overrides = task_override.validate(rule, basis, profiles, limits)
    seen, tickets, receipts, missions = set(), set(), set(), {}
    for record in records:
        _attestation(record)
        name = record['profile']
        require(name in profiles and _identity(record) == _identity(profiles[name]),
                'qualification does not match the named profile')
        origin = record['mission'], record['task']
        require(origin not in seen and record['ticket'] not in tickets,
                'duplicate qualification for one task or ticket')
        identity = (record['plan_id'], record['integrated'], record['agreement_source'])
        require(missions.setdefault(record['mission'], identity)==identity
                and record['receipt'] not in receipts, 'conflicting mission evidence or duplicate receipt')
        receipts.add(record['receipt'])
        seen.add(origin)
        tickets.add(record['ticket'])
        for skill in record['skills']:
            coverage[name].setdefault(skill, []).append(record['id'])

    assignments, blockers, assessments = {}, [], {}
    if capacity is not None:
        from . import capacity as sizing
        sizing.validate(capacity, profiles, basis)
    ranking = None
    if delegation is not None:
        from .allocate import Ranking
        ranking = Ranking(delegation, team, profiles, basis)
    winners = {}
    load = dict.fromkeys(profiles, 0)
    def options(item):
        _, row = item
        required = set(_skills(needs[row['module']]))
        return sum(team['roster'][name]!='unavailable'
                   and required <= trials[name] | coverage[name].keys() for name in profiles)
    # Reserve scarce skills first. Dispatch order is still the contract order.
    def candidates(task, row):
        module = row['module']
        skills = _skills(needs[module])
        choices = {}
        for name, profile in profiles.items():
            missing = set(skills) - coverage[name].keys()
            if missing <= trials[name]:
                # A simulated success cannot outrank a permitted live profile.
                if team is not None:
                    role = team['roster'][name]
                    if role != 'unavailable':
                        choices[name] = (profile['kind']=='custom', role=='specialist' and not team.get('brief'),
                                         len(missing), role=='specialist', load[name], name)
                else:
                    choices[name] = profile['kind'] == 'custom', len(missing), name
        choices = ranking.assess(task, choices) if ranking else choices
        if module in overrides:
            preferred = overrides[module]['profile']
            choices = {name: value for name, value in choices.items() if name == preferred}
        return choices

    if ranking:
        pools = {task:candidates(task,row) for task,row in basis.items()}
        order = sorted(basis.items(), key=lambda pair:len(pools[pair[0]]))
    else:
        order = sorted(basis.items(), key=options) if team else basis.items()
    for task, row in order:
        module = row['module']
        if ranking:
            choices = {p:(*v[:4], load[p], p) for p,v in pools[task].items()}
        else:
            choices = candidates(task, row)
        if capacity is not None:
            scoped_limits = task_override.limit(overrides[module], limits) if module in overrides else limits
            assessment = assessments[task] = sizing.select(capacity, scoped_limits, module, choices, adaptive=team is not None)
            if choices and assessment['profile'] is None:
                blockers.append(sizing.explain(module, assessment))
                continue
        if ranking:
            ranked = ranking.order(task, choices, assessments.get(task))
        if not choices:
            if module in overrides:
                blockers.append('Approved override profile is ineligible for ' + module + '; no fallback.')
                continue
            if ranking:
                reasons = ranking.rows[task]['candidates']
                why = ', '.join(p+'='+('/'.join(v['excluded'])) for p,v in reasons.items())
                blockers.append('No eligible local employee for '+module+' ('+why+').')
                continue
            skills = _skills(needs[module])
            blockers.append('No single approved profile covers ' + module + ' (' + ', '.join(skills) + ').')
            continue
        winners[task] = ranked[0] if ranking else min(choices, key=choices.get)
        load[assessments[task]['profile'] if capacity is not None else winners[task]] += 1
    if capacity is not None:
        assessments = {k:assessments[k] for k in basis}
        sizing.allocate(assessments, limits['total_output_tokens'])
        if ranking:
            # A different winner may lack the old winner's timing measurements.
            for task, row in assessments.items():
                if row['profile'] is not None:
                    keys = ('profile', 'comparisons', 'alternatives', 'over_budget')
                    selected = row['comparisons'][row['profile']]
                    assessments[task] = dict(selected, **{k:row[k] for k in keys})
    for task in basis:
        if task not in winners:
            continue
        preferred = winners[task]
        skills = _skills(needs[basis[task]['module']])
        chosen = assessments[task]['profile'] if capacity is not None else preferred
        profile = profiles[chosen]
        missing = sorted(set(skills) - coverage[chosen].keys())
        mode = 'TRIAL' if missing else ('FIXTURE' if profile['kind'] == 'custom' else 'EVIDENCED')
        evidence = sorted({rid for skill in skills for rid in coverage[chosen].get(skill, [])})
        assignments[task] = dict(profile=chosen, kind=profile['kind'], model=profile['model'],
                                 fingerprint=profile['fingerprint'], skills=skills, mode=mode,
                                 trial_skills=missing, evidence=evidence)
        if basis[task]['module'] in overrides:
            assignments[task]['override'] = dict(overrides[basis[task]['module']])
    result = dict(rule_id=digest(rule), assignments=assignments)
    if overrides:
        result['overrides'] = {name: dict(row) for name, row in overrides.items()}
    if capacity is not None:
        result['capacity'] = sizing.report(capacity, assessments)
    if ranking:
        result['delegation'] = ranking.report(assignments, assessments)
    return result, blockers


def qualify(project, run, *, trusted=False):
    """Issue one record per module of a routed, independently replayed successful export."""
    from .audit import audit
    from .dialogue import read

    require(trusted is True, 'explicit permission to replay inspected code is required')
    root = Path(run)
    saved = read(root/'evidence.json')
    scope = saved['plan'].get('scope', {})
    routes = scope.get('recommendation', {}).get('routing', {}).get('assignments', {})
    require(routes and routes.keys() == saved['tasks'].keys(), 'expected a fully routed export')
    receipts = {task: read(root/'receipts'/(task+'-1.json')) for task in routes}
    result = audit(project, root, rerun=True)
    require(result['consistency'] == result['rerun'] == result['baseline_replay'] == 'PASS'
            and digest(read(root/'evidence.json')) == digest(saved)
            and result['source'] == saved['integration']['candidate'],
            'expected a stable independently replayed export')
    records = []
    for task, route in routes.items():
        receipt = receipts[task]
        item = saved['tasks'][task]
        require(digest(read(root/'receipts'/(task+'-1.json'))) == digest(receipt)
                and digest(receipt.get('route')) == digest(route)
                and receipt['provider'] == route['kind'] and receipt['requested_model'] == route['model']
                and receipt['ticket'] == item['ticket'] and receipt['candidate'] == digest(item['proposal']['files']),
                'profile or candidate changed during qualification')
        kind = route['kind']
        if kind == 'ollama':
            providers._reported_model(dict(model=receipt.get('reported_model')), route, None)
        elif kind != 'custom':
            require(receipt.get('reported_model') == route['model'], 'cannot qualify an unconfirmed model')
        row = dict(mission=saved['id'], plan_id=saved['plan_id'], task=task, ticket=item['ticket'],
                   profile=route['profile'], kind=kind, model=route['model'], fingerprint=route['fingerprint'],
                   skills=route['skills'], agreement_source=result['agreement_source'],
                   mode='FIXTURE' if kind == 'custom' else 'EVIDENCED', status='PASS',
                   source=receipt['candidate'], integrated=result['source'], receipt=digest(receipt))
        row['id'] = digest(row)
        _attestation(row)
        records.append(row)
    return records
