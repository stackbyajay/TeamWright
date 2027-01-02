"""Derive a bounded team from data contracts, before opening any queue."""
from __future__ import annotations

import keyword
import re
import sys

from .engineering import digest, require
from .estimate import estimate, planning_ceiling
from .intake import questions, text
from .organisation import assemble


QUALITY_GATE = 'Pass independent component and integration tests.'


def _name(value):
    return isinstance(value, str) and re.fullmatch('[a-z][a-z0-9_]{0,63}', value)


def _names(items):
    require(isinstance(items, list) and all(map(_name, items)) and len(set(items)) == len(items),
            'use a list of distinct lowercase interface names')
    return set(items)


def _contracts(spec, *, adaptive=False):
    """One owner per write target, even when more than one requirement changes it."""
    external = _names(spec['inputs'])
    contracts = spec['contracts']
    require(isinstance(contracts, list) and 1 <= len(contracts) <= 48,
            'provide 1..48 input and output contracts')
    modules, producer = {}, {}
    for unit in contracts:
        require(isinstance(unit, dict) and unit.keys() == {'module','reads','produces','check','risk'}
                and text(unit['check']) and unit['risk'] in ('standard','elevated'),
                'each contract needs module, reads, produces, check and standard or elevated risk')
        module, output = unit['module'], unit['produces']
        require(_name(module) and not keyword.iskeyword(module) and module not in sys.stdlib_module_names
                and module not in ('integrated','test_integrated'), 'invalid write target')
        require(_name(output) and output not in producer and output not in external,
                'each output must be new and have exactly one producer')
        _names(unit['reads'])
        producer[output] = module
        modules.setdefault(module, []).append(unit)
    require(len(modules) <= 12, 'rescope into at most 12 module owners')
    require(not any('test_'+m in modules for m in modules), 'module overlaps a test')
    # Validate the interface graph, including cycles entirely inside a single module.
    unresolved = {u['produces']: set(u['reads']) - external for u in contracts}
    missing = set.union(*unresolved.values()) - producer.keys()
    require(not missing, 'declare external inputs or supply producers for ' + ', '.join(sorted(missing)))
    while unresolved:
        available = {k for k, reads in unresolved.items() if not reads}
        require(available, 'cyclic input and output contracts, clarify the interface')
        unresolved = {k: v - available for k, v in unresolved.items() if k not in available}
    edges = {m:{producer[x] for unit in units for x in unit['reads'] if x not in external} - {m}
             for m, units in modules.items()}
    # Recheck after grouping. Contract chains can otherwise require opposite handoffs.
    names = {}
    while len(names) < len(modules):
        ready = sorted(m for m in modules if m not in names and edges[m] <= names.keys())
        require(ready, 'circular module handoff, revise the ownership boundaries')
        for m in ready:
            names[m] = chr(ord('a') + len(names))
    tasks, basis, effort = [], {}, {}
    for m, name in names.items():
        needs = sorted(names[p] for p in edges[m])
        units = modules[m]
        elevated = any(u['risk']=='elevated' for u in units)
        # Transparent planning prior, not a prediction calibrated to model throughput.
        low = 4 + 2*len(units) + 2*int(elevated) + 2*max(0,len(needs)-1)
        require(adaptive or 2*low <= 55, 'split the overloaded module before assigning ' + m)
        effort[name] = [low, 2*low]
        tasks.append(dict(id=name, module=m, needs=needs))
        basis[name] = dict(module=m, contracts=units, checks=[u['check'] for u in units],
                           risk='elevated' if elevated else 'standard',
                           outputs=sorted(u['produces'] for u in units),
                           handoffs={x:names[producer[x]] for u in units for x in u['reads']
                                     if x not in external and producer[x]!=m},
                           internal_contracts=len(units))
    return tasks, basis, effort


def coverage(deliverables, basis):
    """Trace required values back through the validated contracts, including local edges."""
    require(isinstance(deliverables, list) and 1 <= len(deliverables) <= 48,
            'declare 1..48 deliverable names')
    targets = _names(deliverables)
    reads = {unit['produces']: unit['reads'] for item in basis.values()
             for unit in item['contracts']}
    reaches = {name: set() for name in reads}
    for target in targets.intersection(reads):
        pending = [target]
        while pending:
            output = pending.pop()
            if target in reaches[output]:
                continue
            reaches[output].add(target)
            pending.extend(value for value in reads[output] if value in reads)
    return dict(targets=sorted(targets), missing=sorted(targets - reads.keys()),
                unused=sorted(name for name in reads if not reaches[name]),
                contributes_to={name: sorted(reaches[name]) for name in sorted(reads)})


def coverage_blockers(trace):
    reasons = []
    if trace['missing']:
        reasons.append('Supply a producer for each missing deliverable: ' + ', '.join(trace['missing']))
    if trace['unused']:
        reasons.append('Connect these outputs to a deliverable or revise the scope: ' +
                       ', '.join(trace['unused']))
    return reasons


def delivery_contracts(basis, trace):
    """Give each owner the checks for direct inputs and the destination of each output."""
    producers = {}
    consumers = {}
    for task, item in basis.items():
        for unit in item['contracts']:
            producers[unit['produces']] = dict(task=task, module=item['module'], check=unit['check'])
        for name in item['handoffs']:
            consumers.setdefault(name, []).append(task)
    return {
        task: dict(inputs={name: producers[name] for name in sorted(item['handoffs'])},
                   outputs={name: dict(consumers=sorted(consumers.get(name, [])),
                                       targets=trace['contributes_to'][name])
                            for name in item['outputs']})
        for task, item in basis.items()
    }


def design(spec, cap=None, budget=None, *, allocate_reviews=True):
    """Compare feasible staffing alternatives without running code or calling a model."""
    required = {'goal','outcome','constraints','questions','inputs','contracts','limits'}
    require(isinstance(spec,dict) and required <= spec.keys() <= required | {
                'wav_prediction','deadline_minutes','routing','capacity','management','review',
                'delegation','deliverables','application','planned_cap'},
            'supply a goal, outcome, constraints, questions, inputs, contracts and limits')
    require(text(spec['goal']) and text(spec['outcome']) and isinstance(spec['constraints'], list)
            and spec['constraints'] and all(map(text,spec['constraints'])), 'clarify outcome and constraints')
    questions(spec['questions'], {})
    limits = spec['limits']
    require(isinstance(limits,dict) and limits.keys() == {
        'workers','tokens_per_call','total_output_tokens','seconds_per_call'}
        and all(type(n) is int and n > 0 for n in limits.values())
        and limits['workers'] <= 4 and limits['seconds_per_call'] <= 600
        and limits['tokens_per_call'] <= 65536, 'invalid worker, output or per-call limits')
    require(cap is None or type(cap) is int and 1 <= cap <= 4, 'cap must be 1..4')
    deadlines = [spec['deadline_minutes']] if 'deadline_minutes' in spec else []
    if budget is not None:
        deadlines.append(budget)
    require(all(type(n) is int and n > 0 for n in deadlines), 'supply a positive minute deadline')
    deadline = min(deadlines, default=None)
    from . import team
    tasks, basis, effort = _contracts(spec, adaptive='management' in spec)
    policy = team.validate(spec, basis) if 'management' in spec else None
    analysis = None
    jobs = {t['id']:dict(needs=t['needs']) for t in tasks}
    review, integration = [2,4], [4,8]
    slots = min(cap or 4, limits['workers'], len(jobs))
    routes, missing, capacity = None, [], None
    if 'capacity' in spec:
        require('routing' in spec and isinstance(spec['capacity'],dict),
                'capacity planning requires a routing rule and a capacity object')
    if 'delegation' in spec:
        require(isinstance(spec['delegation'], dict) and policy and 'workforce' in policy,
                'prepare a delegation snapshot with the current workforce')
    if 'routing' in spec:
        from .routing import plan
        routes, missing = plan(spec['routing'], basis, capacity=spec.get('capacity'), limits=limits, team=policy,
                                        delegation=spec.get('delegation'))
        capacity = routes.pop('capacity', None)
    if capacity:
        slots = min(slots, capacity['max_parallel_calls'])
        if not policy:
            from .capacity import apply_forecast
            apply_forecast(capacity, effort)
    if policy:
        analysis = team.assess(policy, basis, routes, spec['routing']['needs'], capacity, effort, missing)
        if 'delegation' in routes:
            disabled = set(routes['delegation']['unavailable'])
            analysis['unavailable'] = sorted(set(analysis['unavailable']) | disabled)
            analysis['standby'] = sorted(set(analysis['standby']) - disabled)
        jobs = team.attach(jobs, analysis)
        slots = min(slots, max(1,len(analysis['active_members'])), policy.get('resource',{}).get('slots',4))
    target = policy.get('target_minutes') if policy else None
    options = []
    for n in range(1, slots+1):
        result = estimate(jobs, n, effort, review, integration)
        bound = planning_ceiling(jobs, n, effort, review, integration)
        options.append(dict(cap=n, low=result['low']['elapsed_minutes'],
                            high=result['high']['elapsed_minutes'], ceiling=bound,
                            fits_deadline=deadline is None or bound<=deadline))
    possible = [o for o in options if o['fits_deadline']]
    preferred = [o for o in possible if target and o['high'] <= target]
    if 'planned_cap' in spec:
        planned = spec['planned_cap']
        require(type(planned) is int and 1 <= planned <= slots
                and not {'routing', 'management', 'wav_prediction', 'application'} & spec.keys(),
                'use an available planned cap for a plain local design')
        selected = options[planned - 1]
        possible = [selected] if selected['fits_deadline'] else []
        reason = 'Use the proposed staffing count within the current slot and deadline limits.'
    elif preferred:
        selected = preferred[0]
        reason = 'Fewest concurrent slots meeting the advisory high scenario target.'
    elif deadline is not None and possible:
        selected = possible[0]
        reason = 'Fewest slots whose conservative single-pass bound fits the deadline.'
    else:
        selected = min(options, key=lambda o:(o['high'], o['low'], o['cap']))
        reason = 'Fastest high scenario, then fastest low scenario, then fewest slots.'
    blocks = []
    if not possible:
        if 'planned_cap' in spec:
            blocks.append('The proposed staffing count exceeds the deadline. Review the split or staffing.')
        elif policy:
            blocks.append('No tested slot count meets the explicit deadline with these assignments. Review the split or deadline.')
        else:
            blocks.append('No staffing option meets the conservative deadline. Reduce scope or change the deadline.')
    needed = len(jobs) * limits['tokens_per_call']
    serial_seconds = len(jobs)*limits['seconds_per_call']
    if capacity and len(routes['assignments'])==len(jobs):
        fitted = capacity['tasks'].values()
        needed = sum(f['output_limit'] for f in fitted)
        serial_seconds = sum(f['budget_ms']//1000 for f in fitted)
    if routes and routes.get('overrides'):
        require('wav_prediction' not in spec, 'one-job override needs a single-call design')
        if not capacity:
            for route in routes['assignments'].values():
                if 'override' in route:
                    needed -= limits['tokens_per_call'] - route['override']['output_tokens']
                    serial_seconds -= limits['seconds_per_call'] - route['override']['seconds']
    if 'wav_prediction' in spec:
        from .wav_worker81 import validate_design
        validate_design(spec, tasks)
        if spec['wav_prediction']=='v3':
            needed = 2 * (len(jobs)-1) * limits['tokens_per_call']
            serial_seconds = (2*len(jobs)-1) * limits['seconds_per_call']
        else:
            needed *= 2
            serial_seconds *= 2
    if needed > limits['total_output_tokens']:
        blocks.append('Insufficient output allowance for one attempt per module. Revise scope or limits.')
    org = assemble(jobs)
    groups = {'coordinator': ['chief','programme']}
    if 'engineering' in org['people']:
        groups['coordinator'].append('engineering')
    for person, info in org['people'].items():
        if info['role']=='domain-lead':
            groups[person]=[person]
    compute = dict(**limits, calls=len(jobs), output_ceiling=needed,
                   serialized_seconds=serial_seconds, attempts_per_task=1)
    if 'wav_prediction' in spec:
        compute.update(wav_prediction=spec['wav_prediction'], calls=2*len(jobs), public_corrections_per_task=1)
        if spec['wav_prediction']=='v3':
            compute.update(calls=2*(len(jobs)-1),tool_tasks=['c'])
    recommendation = dict(version=1, design_id=digest(spec), inputs=spec['inputs'],
                          requested_cap=cap, options=options,
                          selected=selected, reason=reason, basis=basis, deadline_minutes=deadline,
                          blockers=blocks, compute=compute, coordination_seats=groups,
                          engineering_seats=selected['cap'], verification_seats=1,
                          estimates='Minutes are assumptions. Start at 4, add 2 per contract, 2 for elevated risk and 2 per extra predecessor. Double for the high scenario.',
                          review_policy='One separate verifier checks every assignment and the integrated result.',
                          escalation='Stop on an unmet prerequisite, a failed check or exhaustion. Replan before any new attempt.')
    if 'deliverables' in spec:
        trace = coverage(spec['deliverables'], basis)
        recommendation.update(deliverables=list(spec['deliverables']), coverage=trace)
        blocks.extend(coverage_blockers(trace))
    if 'application' in spec:
        from .application import describe
        recommendation['application'] = describe(spec, basis)
    if routes is not None:
        if 'delegation' in routes:
            recommendation['delegation'] = routes.pop('delegation')
        recommendation['routing'] = routes
        blocks.extend(missing)
    if capacity:
        recommendation['capacity'] = capacity
        if policy:
            capacity['basis'] = ('Historical or estimated demand is advisory. CAUTION permits owner review. '
                                 'Only the declared output and request limits bind execution.')
        if not policy:
            recommendation['estimates'] += ' Use at least the forecast provider minutes rounded up for each fitted job.'
        if missing:
            recommendation['reason'] += ' Provisional staffing only. Resolve blocked routes first.'
    if policy:
        recommendation.update(management=analysis, project_id=policy['project_id'])
        recommendation['estimates'] += (' Study each module for input reading, unfamiliar work, uncertainty, '
                                        'trial skills and onboarding. Timing history is advisory.')
        if target and selected['high'] > target:
            analysis['warnings'].append(dict(signal='TARGET_AT_RISK', target_minutes=target,
                                             action='Discuss schedule risks. Continue under approved limits.'))
        recommendation['management_id'] = digest(analysis)
    scope = dict(outcome=spec['outcome'], acceptance=[u['check'] for u in spec['contracts']] +
                 [QUALITY_GATE], constraints=spec['constraints'],
                 questions=spec['questions'], approval='confirm', cap=selected['cap'],
                 work_minutes=effort, review_minutes=review, integration_minutes=integration)
    if deadline is not None:
        scope['budget_minutes']=deadline
    draft = dict(mission=dict(goal=spec['goal'], tasks=tasks), scope=scope, recommendation=recommendation)
    if allocate_reviews or 'review' in spec:
        from .review_plan import allocate
        recommendation.update(version=2, review_request=spec.get('review', {}))
        draft['review_plan'] = allocate(jobs, recommendation['review_request'], recommendation)
    return draft


def preview(spec, cap=None, budget=None):
    """Draft a team even when no starter or test files exist. Never approve work."""
    from .intake import forecast
    from .lead import delegation
    from .hierarchy import hierarchy
    draft = design(spec, cap, budget)
    jobs = {t['id']:dict(needs=t['needs'], files={t['module']+'.py':None})
            for t in draft['mission']['tasks']}
    report = forecast(spec['goal'], jobs, draft['scope'], draft['scope']['cap'], {}, budget,
                      management=draft['recommendation'].get('management'))
    report['recommendation'] = draft['recommendation']
    from .review_plan import attach
    attach(report, draft['review_plan'])
    if report['questions']:
        report['approval_reasons']=['Resolve open questions before confirmation.']
    if draft['recommendation']['blockers']:
        report.update(status='NEEDS_REVISION', approval_reasons=draft['recommendation']['blockers'])
    next_action = dict(NEEDS_REVISION='Revise the blocked limits or work description before approval.',
                       NEEDS_INPUT='Resolve the outstanding questions and present the plan again.',
                       AWAITING_CONFIRMATION='Review the contracts and supply independent fixtures before presenting for approval.')
    return dict(draft, status='DRAFT' if report['status']=='AWAITING_CONFIRMATION' else report['status'],
                dispatched=False, forecast=report, delegation=delegation(report), hierarchy=hierarchy(report),
                next_action=next_action[report['status']])


def from_goal(goal, profile=None, *, receipt=None):
    """Draft only the public contract. The planning model has no budget or approval authority."""
    from . import providers
    from .engineering import skill
    from .worker import deadline
    require(text(goal),'provide a concrete goal')
    if profile is None:
        from .conversation import preview as interview
        return interview(goal)
    providers.validate(profile)
    bounded = dict(profile, timeout=min(profile.get('timeout',600),600),
                   max_tokens=min(profile.get('max_tokens',1024),1024))
    with deadline(bounded['timeout']):
        response, model = providers.lead(goal,skill('organisation/design'),bounded)
    if receipt is not None:
        receipt.update(reported_model=model,timeout_seconds=bounded['timeout'],max_output=bounded['max_tokens'])
    require(isinstance(response,dict) and text(response.get('outcome')),'missing proposed outcome')
    if response.keys()=={'outcome','questions'}:
        require(questions(response['questions'],{}),'provide specific questions')
    else:
        require(response.keys()=={'outcome','constraints','questions','inputs','contracts'},
                'return only the contract fields or clarification questions')
    return response


def plan_command(args):
    """Support an offline file, an offline interview, or an explicitly selected provider."""
    import json
    from . import profiles
    from .dialogue import read
    require((args.file is None)!=(args.goal is None),'supply a contract file or --goal')
    require(args.profile is not None or args.model is None and args.config is None,
            'select a profile explicitly to use a provider')
    require(args.cap is None or 1<=args.cap<=4,'cap must be 1..4')
    require(args.budget is None or args.budget>0,'supply a positive budget')
    if args.write:
        require(not args.write.exists(), 'choose a new design file')
    if args.file:
        require(args.profile is None and args.write is None,'file previews are offline and read-only')
        return preview(read(args.file),args.cap,args.budget)
    config=None
    if args.profile:
        _, config=profiles.selected(args.config,args.profile,args.model)
    source=dict(kind='offline_interview') if not config else dict(
        kind=config['kind'],profile=args.profile,requested_model=config['model'])
    draft=from_goal(args.goal,config,receipt=source)
    if config is None:
        return draft
    if 'contracts' not in draft:
        return dict(status='NEEDS_INPUT',goal=args.goal,restatement=draft['outcome'],
                    questions=draft['questions'],source=source,dispatched=False,
                    next_action='Answer the questions and present the revised goal again.')
    limits=dict(workers=args.cap or 4, tokens_per_call=1024, total_output_tokens=12288, seconds_per_call=600)
    spec=dict(draft,goal=args.goal,limits=limits)
    if args.budget is not None:
        spec['deadline_minutes']=args.budget
    result=preview(spec)
    result.update(source=source,design=spec)
    if args.write:
        args.write.parent.mkdir(parents=True,exist_ok=True)
        with args.write.open('x',encoding='utf-8') as stream:
            json.dump(spec,stream,indent=2)
            stream.write('\n')
        result['design_file']=str(args.write)
    return result
