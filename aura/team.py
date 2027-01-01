"""Plan a project team. Only the accepted copy can supply worker context."""
import json
from pathlib import Path

from .engineering import digest, require
from .intake import text
from .routing import _label, _hex


def validate(spec, basis):
    team = spec['management']
    required = {'project_id', 'roster'}
    require(isinstance(team, dict) and required <= team.keys() <= required | {
        'brief', 'resource', 'novel', 'lessons', 'target_minutes', 'uncertainties', 'workforce',
        'verified_source'},
        'provide a project ID and roster with optional planning inputs')
    require(_label(team['project_id']), 'invalid project ID')
    profiles = spec.get('routing', {}).get('profiles')
    roster = team['roster']
    require(isinstance(profiles, dict) and isinstance(roster, dict)
            and roster.keys() == profiles.keys()
            and all(v in ('core','specialist','unavailable') for v in roster.values()),
            'mark every routing profile core, specialist or unavailable')
    from .organisation import assemble
    reserved = set(assemble(basis)['people']) | {'chief','quality','programme','engineering','coordinator'}
    require(all(_label(k) and k.casefold() not in reserved for k in roster)
            and len({k.casefold() for k in roster}) == len(roster),
            'use distinct member names separate from management and quality roles')
    require(all(isinstance(v, dict) and isinstance(v.get('fingerprint'), str) for v in profiles.values())
            and len({v['fingerprint'] for v in profiles.values()}) == len(profiles),
            'do not duplicate one employee under different names')
    public = team.get('brief', [])
    require(isinstance(public, list) and len(public) <= 12
            and all(text(x) and len(x) <= 512 for x in public),
            'provide at most 12 short, public project decisions')
    if 'workforce' in team:
        from .workforce import validate as validate_workforce
        validate_workforce(team,spec['routing'])
    if 'verified_source' in team:
        # Only delegated routes check the real transport before reserving a call.
        require(team['verified_source'] is True and 'workforce' in team and 'delegation' in spec
                and all(p.get('kind') in ('ollama','custom') for p in profiles.values()),
                'verified_source requires explicit local workforce delegation')
    if 'resource' in team:
        from .resource import validate as check_resource
        check_resource(team['resource'])
    if 'target_minutes' in team:
        require(type(team['target_minutes']) is int and team['target_minutes'] > 0,
                'target_minutes must be a positive whole number')
    modules = {r['module'] for r in basis.values()}
    novel = team.get('novel', [])
    risks = team.get('uncertainties', {})
    require(isinstance(novel, list) and all(isinstance(m,str) and m in modules for m in novel)
            and len(novel)==len(set(novel)) and isinstance(risks,dict) and risks.keys() <= modules
            and all(text(v) for v in risks.values()), 'identify novel work and uncertainties by module')
    notes = team.get('lessons', [])
    require(isinstance(notes,list) and len(notes)<=48, 'expected up to 48 planning lessons')
    seen = set()
    for entry in notes:
        require(isinstance(entry, dict) and entry.keys()=={
            'project_id','module','outcome','reason','missed','change','source','mode','record','snapshot'}
            and all(isinstance(x,str) and x.strip() for x in entry.values())
            and entry['project_id']==team['project_id'] and entry['module'] in modules | {'*'}
            and entry['source'] in ('operator','demo_replay') and entry['record'] not in seen
            and _hex(entry['record']) and entry['mode'] in ('FIXTURE','PROVIDER','MANUAL','MIXED','UNKNOWN')
            and (entry['source']!='demo_replay' or entry['mode']=='FIXTURE')
            and entry['outcome'] in ('BLOCKED','OVERRUN','STALLED','FAILED','LATE','EARLY','ON_TIME')
            and entry['snapshot']==digest({k:v for k,v in entry.items() if k!='snapshot'}),
            'stale, duplicate or unrelated planning lesson')
        seen.add(entry['record'])
    return team


def assess(team, basis, routes, needs, capacity, effort, blocks):
    """Extend the contract baseline with visible uncertainty, never an inference deadline."""
    members = {k:v['profile'] for k,v in routes['assignments'].items()}
    roster = team['roster']
    studies, shortages, warnings = {}, [], []
    for name, row in basis.items():
        module = row['module']
        route = routes['assignments'].get(name)
        person = members.get(name)
        if person is None:
            shortages.append(dict(task=name, module=module, required_skills=sorted(needs[module]),
                                  request='Propose an available profile covering the full assignment.'))
        hired = roster.get(person)=='specialist'
        if hired and not team.get('brief'):
            blocks.append('Supply a public onboarding brief before assigning '+module+' to a specialist.')
        trial = bool(route and route['trial_skills'])
        novel = module in team.get('novel', [])
        uncertainty = team.get('uncertainties', {}).get(module)
        # The unit of work is a verified interface, not the number of generated tokens.
        low, high = effort[name]
        reading = len({v for c in row['contracts'] for v in c['reads']})
        additions = dict(inputs=max(0,reading-1), onboarding=2 if hired else 0)
        spread = dict(novel=low if novel else 0, trial=3 if trial else 0,
                      uncertainty=4 if uncertainty else 0)
        extra = sum(additions.values())
        effort[name] = [low + extra, high + extra + sum(spread.values())]
        if effort[name][1] >= 60:
            warnings.append(dict(task=name, signal='LEASE_RISK', lease_seconds=3600,
                action='The estimate reaches the separate ticket lease. Split long work before dispatch.'))
        studies[name] = dict(module=module, member=person, risk=row['risk'],
            contract_count=row['internal_contracts'], unique_inputs=reading,
            predecessors=sorted(set(row['handoffs'].values())), acceptance=row['checks'],
            base_minutes=[low,high], added_minutes=additions, uncertainty_minutes=spread,
            uncertainty=uncertainty, work_minutes=effort[name],
            review_notes=[v['record'] for v in team.get('lessons',[]) if v['module']==module])
        if capacity and route:
            comparison = capacity['tasks'][name]
            if comparison['status']=='CAUTION':
                warnings.append(dict(task=name, profile=person, signal=comparison['signal'],
                    action='Review demand and explicit request limits before approval. No limit will be raised.'))
    selected = set(members.values())
    return dict(**team, assigned=members, analysis=studies, shortages=shortages,
        mission_notes=[v['record'] for v in team.get('lessons',[]) if v['module']=='*'],
        release_after_mission=sorted(p for p in selected if roster[p]=='specialist'),
        active_members=sorted(selected),
        temporary_assignments=sorted(p for p in selected if roster[p]=='specialist'),
        standby=sorted(p for p in roster if p not in selected and roster[p]=='core'),
        unavailable=sorted(p for p in roster if roster[p]=='unavailable'),
        warnings=warnings, interval_policy='Planning ranges are advisory. Request, output and lease limits remain binding.')


def window(recommendation, eligible, occupied=()):
    """Use one slot per named employee through component review."""
    if 'management' not in recommendation:
        return list(eligible)
    assignments = recommendation['management']['assigned']
    busy = {assignments[k] for k in occupied}
    free = []
    for k in eligible:
        if k in assignments and assignments[k] not in busy:
            free.append(k)
            busy.add(assignments[k])
    return free


def attach(jobs, management):
    # Keep membership out of persisted source and test contracts.
    if not management:
        return jobs
    return {k:dict(v, member=management['assigned'].get(k)) for k,v in jobs.items()}


def staff(args):
    """Freeze a roster and project-specific planning excerpts for a new offer."""
    from .dialogue import read
    from .design import preview
    spec = read(args.file)
    policy = read(args.roster)
    require(isinstance(spec,dict) and isinstance(policy,dict), 'expected a design and a team object')
    if 'management' in spec:
        require('workforce' not in spec['management'] or
                spec['management']['workforce']==policy.get('workforce'),
                'use workforce prepare to change a registered roster')
        require(policy.get('project_id')==spec['management']['project_id'],
                'do not transfer project memory between projects')
    if args.register:
        from .retrospective import lessons
        modules = {row['module'] for row in spec['contracts']}
        history = lessons(args.register,policy['project_id'])
        relevant = []
        for lesson in history:
            if lesson['module'] is not None and lesson['module'] not in modules:
                continue
            row = {k:lesson[k] for k in ('project_id','module','source','mode','outcome','reason','missed','change')}
            row['module'] = row['module'] or '*'
            row['record'] = lesson['id']
            row['snapshot'] = digest(row)
            relevant.append(row)
        policy['lessons'] = relevant[-48:]
    spec['management'] = policy
    result = preview(spec)
    if args.write:
        with args.write.open('x', encoding='utf-8') as f:
            json.dump(spec, f, indent=2)
            f.write('\n')
    return result


def add_cli(sub):
    from .calibration import calibrate
    timing = sub.add_parser('calibrate', help='Summarise recorded local Ollama telemetry without a model call')
    timing.add_argument('run',type=Path)
    timing.set_defaults(handler=lambda args: calibrate(args.run))
    cmd = sub.add_parser('staff', help='Review an adaptive plan with a named roster and optional project lessons')
    cmd.add_argument('file', type=Path)
    cmd.add_argument('roster', type=Path)
    cmd.add_argument('--register', type=Path)
    cmd.add_argument('--write', type=Path, help='Save a new unapproved design')
    cmd.set_defaults(handler=staff)
