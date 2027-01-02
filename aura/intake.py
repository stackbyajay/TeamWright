"""Lead intake. A forecast never assigns an engineer or executes project code."""
import json
from pathlib import Path
import re

from .engineering import digest, load_project, require, unique_object
from .estimate import estimate
from .organisation import assemble
from .queue import validate


def text(value):
    if not isinstance(value,str) or not 0 < len(value) <= 4096:
        return False
    cleaned = ' '.join(re.findall(r'\w+', value.casefold()))
    return cleaned not in ('', 'tbd', 'todo', 'unknown', 'not sure', 'to be determined',
                            'to be decided', 'no idea', 'i don t know', 'n a')


def read_answers(items):
    answers = {}
    for item in items:
        name, sep, answer = item.partition('=')
        require(sep and name not in answers and text(answer), 'use one --answer id=value per decision')
        answers[name] = answer.strip()
    return answers


def questions(decisions, answers):
    require(isinstance(decisions, dict) and isinstance(answers, dict)
            and answers.keys() <= decisions.keys(), 'unknown decision')
    pending = {}
    for key, spec in decisions.items():
        require(re.fullmatch('[a-z][a-z0-9_]{0,63}', key) and isinstance(spec, dict)
                and spec.keys() <= {'ask', 'choices'} and text(spec.get('ask')),
                'provide a named question with ask and optional choices')
        choices = spec.get('choices', [])
        if 'choices' in spec:
            require(isinstance(choices, list) and 2 <= len(choices) <= 32
                    and all(text(c) and c==c.strip() for c in choices)
                    and len(choices)==len(set(choices)), 'specify distinct choices')
        if key not in answers:
            pending[key] = spec
        else:
            require(text(answers[key]) and (not choices or answers[key] in choices),
                    'missing or unsupported answer for ' + key)
    return pending


def forecast(goal, jobs, inputs, cap, answers, budget, *, historical=False, management=None):
    required = {'outcome', 'acceptance', 'constraints', 'questions', 'work_minutes',
                'review_minutes', 'integration_minutes'}
    require(isinstance(inputs, dict) and required <= inputs.keys() <= required | {'approval','budget_minutes','cap','review'},
            'provide outcome, acceptance, constraints, questions and three minute estimates')
    require(text(goal) and text(inputs['outcome']), 'provide a concrete goal and outcome')
    for name in ('acceptance', 'constraints'):
        values = inputs[name]
        require(isinstance(values, list) and values and all(map(text, values)),
                'specify ' + name)
    pending = questions(inputs['questions'], answers)
    from .team import attach
    jobs = attach(jobs, management)
    result = estimate(jobs, cap, inputs['work_minutes'], inputs['review_minutes'], inputs['integration_minutes'])
    require(management is not None or all(pair[1] <= 55 for pair in inputs['work_minutes'].values()),
            'split work over 55 minutes to fit a builder lease')
    require(inputs.get('approval','automatic') in ('automatic','confirm'), 'invalid approval setting')
    limits = [inputs['budget_minutes']] if 'budget_minutes' in inputs else []
    if budget is not None:
        limits.append(budget)
    require(all(type(n) is int and n > 0 for n in limits), 'use a positive budget in minutes')
    limit = min(limits, default=None)
    if limit is not None:
        from .estimate import planning_ceiling
        result['planning_ceiling_minutes'] = planning_ceiling(
            jobs, cap, inputs['work_minutes'], inputs['review_minutes'], inputs['integration_minutes'])
    reasons = []
    if not historical:
        require(inputs.get('approval','confirm')=='confirm', 'new missions require explicit confirmation')
        reasons.append('Confirm the goal, assignments and estimate before starting.')
    if limit is not None and result['planning_ceiling_minutes'] > limit:
        reasons.append('The conservative planning ceiling exceeds the planning budget. Rescope or approve the exception.')
    status = 'NEEDS_INPUT' if pending else 'AWAITING_CONFIRMATION' if reasons else 'READY'
    assignments = assemble(jobs)['assignments']
    work = {k: dict(**assignments[k], needs=job['needs'], files=list(job['files']),
                    build_minutes=inputs['work_minutes'][k]) for k,job in jobs.items()}
    return dict(goal=goal, restatement=inputs['outcome'], status=status, questions=pending,
                approval_reasons=reasons, acceptance=inputs['acceptance'], constraints=inputs['constraints'],
                decisions=inputs['questions'], answers=answers, budget_minutes=limit,
                requested_budget_minutes=budget, work=work, **result)


def prepare(project, cap=None, *, answers=None, budget=None, historical=False, prior=None, revision=None, review=False):
    """Read one copy of the inputs for both review and queue creation."""
    design_path = Path(project)/'design.json'
    auto = None
    require(revision is None or design_path.is_file(), 'a revised mission needs a design project')
    if design_path.exists():
        from .design import design
        require(design_path.resolve().is_relative_to(Path(project).resolve()),'design file outside project')
        require(not any((Path(project)/file).exists() for file in ('mission.json','scope.json')),
                'use design.json or a prepared mission and scope, never both')
        spec = json.loads(design_path.read_text(encoding='utf-8'), object_pairs_hook=unique_object)
        auto = design(spec,cap,budget,allocate_reviews=review)
        plan = load_project(project, config=auto['mission'])
        if 'deliverables' in spec:
            from .design import delivery_contracts
            proposal = auto['recommendation']
            # Bind the public contract into the existing approval, packet and audit paths.
            for name, contract in delivery_contracts(proposal['basis'], proposal['coverage']).items():
                plan['jobs'][name]['brief'] += '\n\nDelivery contract\n' + json.dumps(
                    contract, sort_keys=True, ensure_ascii=False)
        cap = auto['scope']['cap']
    else:
        plan = load_project(project)
    validate(plan)
    plan['organisation'] = assemble(plan['jobs'])
    path = Path(project)/'scope.json'
    require(budget is None or (type(budget) is int and budget>0), 'use a positive budget in minutes')
    require(path.resolve().is_relative_to(Path(project).resolve()), 'scope file outside project')
    inputs = auto['scope'] if auto else {}
    if path.exists():
        require(not auto,'conflicting scope inputs')
        inputs = json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=unique_object)
    require(isinstance(inputs,dict), 'expected a scope object')
    if 'discussion' in inputs:
        from .conversation import confirmed
        folder = (Path(project) / inputs.pop('discussion')).resolve(strict=True)
        require(folder.is_relative_to(Path(project).resolve()), 'discussion outside project')
        brief = confirmed(folder)
        require(plan['goal'] == brief['goal'], 'The mission goal differs from the confirmed goal.')
        for key in ('outcome', 'constraints', 'acceptance'):
            require(key not in inputs or inputs[key] == brief[key],
                    'The project changes the confirmed ' + key)
            inputs[key] = brief[key]
    default = inputs.get('cap',2)
    require(type(default) is int and 1 <= default <= 4, 'cap must be 1..4')
    cap = default if cap is None else cap
    require(type(cap) is int and 1 <= cap <= 4, 'cap must be 1..4')
    answers = {} if answers is None else answers
    if prior is not None:
        current = inputs.get('questions',{})
        require(isinstance(current,dict),'expected a questions object')
        answers = {k:v for k,v in answers.items() if k in prior and current.get(k)==prior[k]}
    prompts = {
        'outcome':'What should the finished work deliver?',
        'acceptance':'Which observable checks prove success?',
        'constraints':'Which constraints or exclusions matter?',
        'questions':'What open decisions must be resolved? Use an empty object if none.',
        'review_minutes':'How many minutes does each independent review need?',
        'integration_minutes':'How many minutes are needed to verify the combined result?'}
    gaps = {k:dict(ask=v) for k,v in prompts.items() if k not in inputs}
    efforts = inputs.get('work_minutes', {})
    require(isinstance(efforts,dict) and efforts.keys() <= plan['jobs'].keys(),
            'work estimates must use existing task IDs')
    for name in plan['jobs']:
        if name not in efforts:
            gaps['work_minutes.'+name] = dict(ask=f'How many builder minutes should {name} take?')
    if gaps:
        gaps.update({'decisions.'+k:dict(v,answer_id=k) for k,v in questions(inputs.get('questions',{}),answers).items()})
        return plan, dict(status='NEEDS_INPUT', goal=plan['goal'], questions=gaps,
                          decisions=inputs.get('questions',{}), answers=answers,
                          next_action='Complete missing fields in scope.json and supply any decisions with --answer.')
    report = forecast(plan['goal'], plan['jobs'], inputs, cap, answers, budget, historical=historical,
                      management=auto['recommendation'].get('management') if auto else None)
    if auto:
        proposal = report['recommendation'] = auto['recommendation']
        if report['questions']:
            report['approval_reasons']=['Resolve open questions before confirmation.']
        if proposal['blockers']:
            report.update(status='NEEDS_REVISION',approval_reasons=proposal['blockers'],
                          prompt='Resolve the planning constraints and present an updated plan.')
    if review or 'review' in inputs or auto and 'review_plan' in auto:
        from .review_plan import allocate, attach
        attach(report, auto['review_plan'] if auto else allocate(plan['jobs'], inputs.get('review', {})))
    if revision is not None:
        report['revision'] = revision
    # Canonical JSON sorts mapping keys. Bind dispatch order separately.
    report['scope_id'] = digest([plan, list(plan['jobs']), inputs, report])
    return plan, report


def rebuild(project, saved):
    old = saved['plan']['scope']
    historical = old.get('approval')=='automatic'
    cap = old.get('recommendation',{}).get('requested_cap',saved['cap'])
    plan, report = prepare(project, cap, answers=old['answers'],
                           budget=old['requested_budget_minutes'], historical=historical,
                           revision=old.get('revision'), review='review_plan' in old)
    if 'recommendation' in old:
        require(saved['cap']==report['staffing']['cap'], 'queue differs from selected staffing')
    if historical:
        require(report['status']=='READY','inconsistent historical scope')
        return dict(plan,scope=dict(report,status='ACCEPTED',approval='automatic'))
    from .dialogue import lock_plan
    return lock_plan(plan,report,old['agreement'])


def ensure_current(root, state):
    """Before spending a design ticket, reconcile frozen and current inputs."""
    scope = state['plan'].get('scope', {})
    if 'recommendation' not in scope and not scope.get('review_plan', {}).get('required'):
        return
    from .dialogue import history, read
    require(digest(history(root)) == digest(scope['agreement']['turns']),
            'confirmation history changed')
    origin = read(root / 'project.json')
    require(digest(origin.get('revision')) == digest(scope.get('revision')),
            'replan history changed')
    rebuilt = rebuild(origin['project'], state)
    require(digest(rebuilt) == state['plan_id']
            and list(rebuilt['jobs']) == list(state['plan']['jobs']),
            'approved project differs from current inputs')
