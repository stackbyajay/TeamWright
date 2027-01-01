"""Advisory natural-language intake and handoff to a trusted project author."""
import json
import keyword
import re
import sys

from . import intake, profiles, providers
from .engineering import require, skill, unique_object
from .manager import dump
from .organisation import assemble


def delegation(report):
    """Explain the initial slot allocation without claiming or modifying a ticket."""
    work = report['work']
    capacity = report['staffing']['cap']
    ready = [key for key, item in work.items() if not item['needs']]
    from .team import window
    first = window(report.get('recommendation',{}), ready)[:capacity]
    ready_for_confirmation = report['status']=='AWAITING_CONFIRMATION' and not report['questions']
    assignments = {}
    for key, item in work.items():
        assignments[key] = dict(owner=item['builder'], manager=item['manager'],
                                reviewer=item['reviewer'], files=list(item['files']),
                                requires_verified=list(item['needs']),
                                successors=[k for k,v in work.items() if key in v['needs']])
    tree = assemble(work)
    return dict(dispatched=False, assignments=assignments, unresolved=list(report['questions']),
                requires_revision=report['status']=='NEEDS_REVISION',
                interface_owner='engineering' if 'engineering' in tree['people'] else 'chief',
                follow_up_owner='programme', integration_reviewer=tree['integration_reviewer'],
                first_after_confirmation=first if ready_for_confirmation else [],
                waiting_for_capacity=[k for k in ready if k not in first] if ready_for_confirmation else [],
                waiting_for_dependencies=[k for k,v in work.items() if v['needs']],
                peak_builders=report['staffing']['peak_builders'])


def display(report):
    """Derive a CLI preview without changing the approved inputs or past audits."""
    if 'work' not in report or report.get('status') not in (
            'AWAITING_CONFIRMATION','NEEDS_INPUT','NEEDS_REVISION'):
        return report
    view = dict(report,delegation=delegation(report))
    if 'recommendation' in report:
        from .hierarchy import hierarchy
        view['hierarchy'] = hierarchy(report)
    return view


def review(request, draft, cap, budget):
    """Validate the proposed split independently of the source of the draft."""
    require(isinstance(draft,dict) and intake.text(draft.get('outcome')), 'missing restatement')
    if draft.keys()=={'outcome','questions'}:
        pending = intake.questions(draft['questions'],{})
        require(pending,'a clarification request needs questions')
        return dict(status='NEEDS_INPUT',goal=request,restatement=draft['outcome'],questions=pending,
                    next_action='Include the answers in your revised request and ask the lead to rescope it.')
    required = {'outcome','acceptance','constraints','questions','review_minutes','integration_minutes'}
    require(draft.keys()==required | {'tasks'} and isinstance(draft['tasks'],list)
            and 1 <= len(draft['tasks']) <= 12, 'expected a complete lead plan with 1..12 tasks')
    scope = {k:v for k,v in draft.items() if k!='tasks'}
    scope.update(work_minutes={},approval='confirm',cap=cap)
    jobs, briefs, tasks = {}, {}, []
    for task in draft['tasks']:
        require(isinstance(task,dict) and task.keys()=={'id','module','needs','brief','minutes'}
                and intake.text(task['brief']), 'invalid task contract')
        name, module = task['id'],task['module']
        for label in (name,module):
            require(isinstance(label,str) and re.fullmatch('[a-z][a-z0-9_]{0,63}',label),'invalid task name')
        require(name not in jobs and module not in briefs and module!='integrated'
                and not keyword.iskeyword(module) and module not in sys.stdlib_module_names, 'duplicate task or invalid module')
        jobs[name] = dict(files={module+'.py':None},needs=task['needs'])
        scope['work_minutes'][name] = task['minutes']
        briefs[module] = task['brief']
        tasks.append(dict(id=name,module=module,needs=task['needs']))
    require(not set(briefs).intersection('test_'+m for m in briefs)
            and 'test_integrated' not in briefs,'module overlaps a test')
    preview = intake.forecast(request,jobs,scope,cap,{},budget)
    from .review_plan import allocate, attach
    attach(preview, allocate(jobs, {}))
    if budget is not None:
        scope['budget_minutes'] = budget
    return dict(status='NEEDS_INPUT' if preview['questions'] else 'DRAFT',
                goal=request, restatement=scope['outcome'], questions=preview['questions'],
                preview=preview, delegation=delegation(preview), mission=dict(goal=request,tasks=tasks), scope=scope, briefs=briefs,
                next_action='Review contracts. Supply the original modules and independent tests before running scope.')


def brief(args):
    request = args.request
    require(intake.text(request),'provide a goal')
    require(1<=args.cap<=4 and (args.budget is None or args.budget>0),'check cap and budget')
    require(args.profile is not None or (args.model is None and args.config is None),
            'select a profile explicitly before using provider options')
    if args.write:
        require(not args.write.exists(), 'choose a fresh draft folder')
    if args.profile is not None:
        name, profile = profiles.selected(args.config,args.profile,args.model)
        draft, reported = providers.lead(request,skill('organisation/intake'),profile)
        source = dict(kind='provider',profile=name,requested_model=profile['model'],reported_model=reported)
    elif args.draft:
        draft = json.loads(args.draft.read_text(encoding='utf-8'),object_pairs_hook=unique_object)
        source = dict(kind='supplied')
    else:
        draft = dict(outcome=request,questions={
            'deliverable':dict(ask='What exact behaviour should change and what should stay unchanged?'),
            'verification':dict(ask='Which example currently fails and what output would prove the fix?'),
            'constraints':dict(ask='Which environment, resources and deadline matter?')})
        source = dict(kind='offline_interview')
    result = review(request,draft,args.cap,args.budget)
    if args.write and 'mission' in result:
        target = args.write
        target.mkdir(parents=True,exist_ok=False)
        dump(target/'mission.json',result['mission'])
        dump(target/'scope.json',result['scope'])
        for module, description in result['briefs'].items():
            with (target/f'brief_{module}.md').open('x',encoding='utf-8') as stream:
                stream.write(description+'\n')
        result['draft_folder'] = str(target)
    return dict(**result,source=source,dispatched=False)


def clarify(shown, message, profile):
    """Draft a revision from public planning data. The caller still requires a new yes."""
    fields = ('goal','restatement','acceptance','constraints','questions','decisions',
              'answers','budget_minutes','staffing','work','prompt','feedback')
    view = {k:shown[k] for k in fields if k in shown}
    for name in ('low','high'):
        if name in shown:
            view[name+'_minutes'] = shown[name]['elapsed_minutes']
    request = json.dumps(dict(plan=view, response=message),ensure_ascii=False)
    data, model = providers.lead(request,skill('organisation/clarify'),profile)
    require(isinstance(data,dict) and data.keys()=={'restatement','answers','cap','question'}
            and intake.text(data['restatement']) and isinstance(data['answers'],dict)
            and (data['cap'] is None or (type(data['cap']) is int and 1<=data['cap']<=4))
            and (data['question'] is None or intake.text(data['question'])),
            'invalid lead revision, keep the discussion open')
    intake.questions(shown.get('decisions',{}),data['answers'])
    return data, dict(provider=profile['kind'],requested_model=profile['model'],reported_model=model)
