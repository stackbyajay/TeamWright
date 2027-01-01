"""Persistent, explicit requirements agreement for local, cooperative runs."""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path

from .engineering import digest, require, unique_object
from .intake import prepare, text
from .manager import dump
from .queue import Queue, guard_start


def read(path):
    return json.loads(path.read_text(encoding='utf-8'),object_pairs_hook=unique_object)


@contextmanager
def exclusive(run):
    run.mkdir(parents=True,exist_ok=True)
    with (run/'intake.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        yield


def history(run):
    return [read(p) for p in sorted((run/'turns').glob('*.json'))]


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def current(run):
    if not (run/'run.db').exists():
        guard_start(run)
    turns = history(run)
    require(turns,'start the discussion with new')
    return turns[-1]['presentation']


def presentation(report, note, source=None):
    updated = dict(report)
    if source:
        updated['lead_model'] = source
    if note:
        updated['lead_update'] = note
    correction = report.get('revision',{}).get('correction')
    if correction:
        updated['restatement'] = report['revision']['correction_outcome']
    elif note:
        updated['restatement'] = note
    if report['status']=='AWAITING_CONFIRMATION':
        updated['prompt'] = ('Does this goal, staffing, timing and acceptance plan match your intent? '
                             'Reply yes to lock and start, no to pause, or type a correction.')
    elif report['status']=='NEEDS_INPUT':
        updated['prompt'] = 'Resolve outstanding questions before confirmation. For yes/no choices use revise with --answer id=value.'
    if correction:
        updated['prompt'] = ('This correction keeps the previously agreed outcome. Revision text is a '
                             'discussion note only. For a new goal or outcome, replan without the correction. '
                             + updated.get('prompt',''))
    return updated


def record(run, turns, action, reply, shown, options, source=None):
    item = dict(turn=len(turns)+1, at=timestamp(), action=action, text=reply,
                presentation=shown, options=options)
    if source:
        item['source'] = source
    dump(run/'turns'/f"{item['turn']:08d}.json",item)
    return shown


def begin(run, project, cap=None, *, answers=None, budget=None):
    run = Path(run)
    opts = dict(cap=cap,budget=budget,answers=answers or {})
    return _present(run, project, opts)


def _correction_binding(plan, report, revision):
    """Bind a correction to its original job and named incoming and outgoing interfaces."""
    from .hierarchy import hierarchy
    note = revision['correction']
    name = note['task']
    tasks = hierarchy(report)['assignments']
    require(name in revision['failed_tasks'] and name in tasks, 'correction needs the failed task')
    task = tasks[name]
    require(note['module'] == task['module'] and note['engineer'] == task['builder']
            and note['manager'] == task['manager'], 'correction owner or module changed')
    links = [(src, tasks[src]['module'], value, dst, row['module'])
             for dst, row in tasks.items() for value, src in sorted(row['handoffs'].items())
             if name in (src, dst)]
    # Retain only a digest of the original inputs, including the target and
    # integration checks. Sibling implementation changes may be proposed.
    # Freeze all public design terms (including the goal, outcome, consumer
    # checks and decision definitions). Staffing flags may still be revisited.
    answers = revision['correction_answers']
    require(all(answers.get(k) == digest(v) for k,v in report['answers'].items()),
            'changed decision invalidates the correction, replan without advice')
    return digest([note, task, links, plan['jobs'][name], plan['final'],
                   report['recommendation']['design_id'], revision['correction_outcome'], answers])


def _check_correction(plan, report):
    revision = report.get('revision', {})
    fields = {'correction','correction_binding','correction_answers','correction_outcome'}
    if fields & revision.keys():
        require(fields <= revision.keys() and
                revision.get('correction_binding') == _correction_binding(plan, report, revision),
                'manager correction no longer matches the approved task')


def _prepare_offer(project, **opts):
    plan, report = prepare(project, review=True, **opts)
    _check_correction(plan, report)
    from .workforce import gate
    with gate(report):
        return plan, report


def replan(run, destination, *, project=None, cap=None, budget=None, correction=None):
    """Start a new discussion after a terminal failure. Never reopen a spent ticket."""
    root, target = Path(run).resolve(), Path(destination).resolve()
    state = Queue(root/'run.db').snapshot()
    scope = state['plan'].get('scope', {})
    require(state['state'] == 'BLOCKED' and 'recommendation' in scope,
            'replan requires a blocked designed mission')
    require(digest(history(root)) == digest(scope['agreement']['turns']),
            'previous confirmation history changed')
    original = Path(read(root/'project.json')['project']).resolve()
    source = original if project is None else Path(project).resolve()
    require(not target.exists() and all(not target.is_relative_to(p) for p in (root, source, original)),
            'place the new discussion outside previous runs and project inputs')
    # These counts describe the failed assignment. Nothing is inherited as a
    # solution, an answer to a new question, a fresh authorisation or credit.
    previous = scope['recommendation']
    if 'routing' in previous:
        from .progress import progress
        decision = progress(root, state=state)['supervision']
        require(decision['replan_allowed'], 'reconcile approval, handoff and review evidence before replanning')
    ceiling = previous['requested_cap'] or previous['compute']['workers']
    revision = dict(parent_mission=state['id'], parent_plan=state['plan_id'],
                    previous_worker_limit=min(ceiling, previous['compute']['workers']),
                    parent_snapshot=digest(state), previous_goal=scope['goal'],
                    previous_budget_minutes=scope['budget_minutes'], previous_cap=state['cap'],
                    previous_attempts=sum(t['attempt'] for t in state['tasks'].values()),
                    failed_tasks=[k for k,t in state['tasks'].items() if t['state']=='BLOCKED'],
                    verified_tasks=[k for k,t in state['tasks'].items() if t['state']=='VERIFIED'],
                    last_event=state['events'][-1]['action'],
                    integration=state.get('integration',{}).get('status','NOT_TESTED'),
                    policy='Fresh mission and budget. Review all tasks again. No past approvals or calls transfer.')
    if correction is not None:
        from .coaching import correction_for
        note = correction_for(state, correction)
        require(note['ref'] == correction, 'incorrect manager correction reference')
        revision['correction'] = note
        revision['correction_outcome'] = scope['restatement']
        revision['correction_answers'] = {k:digest(v) for k,v in scope['answers'].items()}
        revision['correction_binding'] = _correction_binding(state['plan'], scope, revision)
    # Re-evaluate all previously permitted options. A short deadline may
    # require more engineers than the last plan actually staffed.
    opts = dict(cap=revision['previous_worker_limit'] if cap is None else cap,
                budget=scope['budget_minutes'] if budget is None else budget,
                answers={}, revision=revision)
    return _present(target, source, opts)


def _present(run, project, opts):
    # Validate the draft before allocating a destination or creating intake.lock.
    _, report = _prepare_offer(project, **opts)
    with exclusive(run):
        require(not (run/'run.db').exists() and not history(run)
                and not (run/'requirements.json').exists(), 'use a fresh run folder')
        guard_start(run)
        origin = {'project':str(Path(project).resolve())}
        if 'revision' in opts:
            origin['revision'] = opts['revision']
        dump(run/'project.json', origin)
        return record(run, [], 'present', '',presentation(report,None),opts)


def _check_lineage(turns, revision):
    expected = digest(revision)
    require(all(digest(item['options'].get('revision')) == expected and
                digest(item['presentation'].get('revision')) == expected for item in turns),
            'replan history changed')


def lock_plan(plan, report, agreement):
    turns = agreement['turns']
    require(isinstance(turns,list) and turns and report['status']=='AWAITING_CONFIRMATION',
            'a complete, current presentation is required')
    last = turns[-1]
    shown = last['presentation']
    require(last['action'] in ('present','revise','answer','refresh') and
            agreement['reply'].strip().casefold()=='yes' and
            agreement['turn']==len(turns)==last['turn'] and
            digest(presentation(report,shown.get('lead_update'),last.get('source'))) == digest(shown)
            and agreement['presentation_id']==digest(shown),
            'agreement does not match the final presentation')
    if 'revision' in report or any('revision' in t.get('options',{}) or
                                   'revision' in t['presentation'] for t in turns):
        _check_lineage(turns, report.get('revision'))
    _check_correction(plan, report)
    if 'correction' in report.get('revision', {}):
        version = agreement.get('delegation_version')
        require(type(version) is int and version == 1, 'manager correction requires task delegation')
    scope = dict(report,status='ACCEPTED',approval='explicit',agreement=agreement)
    if 'recommendation' in report:
        require(agreement.get('attempt_limit')==1, 'designed missions allow a single attempt per task')
    if 'correction' in report.get('revision',{}):
        scope['restatement'] = report['revision']['correction_outcome']
    elif 'lead_update' in shown:
        scope['restatement'] = shown['lead_update']
    return dict(plan,scope=scope)


def respond(run, message, *, revise=False, answers=None, cap=None, budget=None, fixture=False, profile=None, attempt_limit=None):
    """Only an unqualified yes to a complete, unchanged presentation creates a queue."""
    from .manager import dispatch
    require(attempt_limit is None or type(attempt_limit) is int and 1 <= attempt_limit <= 3,
            'invalid attempt limit')
    run = Path(run)
    require(isinstance(message,str) and message.strip() and len(message)<=4096,'empty or long response')
    with exclusive(run):
        require(not (run/'run.db').exists(),'requirements are locked, start a new run to amend them')
        guard_start(run)
        turns = history(run)
        require(turns,'start the discussion with new')
        origin = read(run/'project.json')
        _check_lineage(turns, origin.get('revision'))
        project = origin['project']
        last = turns[-1]
        old = last['presentation']
        opts = dict(last['options'],answers=last['options']['answers'].copy())
        note = old.get('lead_update')
        decision = message.strip().casefold()
        locked = run/'requirements.json'
        if locked.exists():
            require(not revise and decision=='yes','a lock exists, resume the approved start with yes')
        def refresh():
            plan, report = _prepare_offer(project,prior=old.get('decisions',{}),**opts)
            opts['answers'] = report['answers'].copy()
            return plan, report

        if revise:
            if 'recommendation' in old:
                # Supersede the previous offer even when a requested change is invalid.
                withdrawn = dict(old,status='NEEDS_REVISION',feedback=message,
                                 prompt='Correct the revision and present a fresh plan before approval.')
                record(run,turns,'feedback',message,withdrawn,last['options'])
                turns = history(run)
            require(text(message) and decision not in ('yes','no'), 'supply a revised goal or explanation')
            if cap is not None:
                opts['cap']=cap
            if budget is not None:
                opts['budget']=budget
            refresh()
            if callable(answers):
                answers = answers()
            opts['answers'].update(answers or {})
            _,report = _prepare_offer(project,**opts)
            return record(run,turns,'revise',message,presentation(report,message),opts)
        require(not answers and cap is None and budget is None,'use revise for scope changes')
        if decision!='yes':
            pending = old.get('questions',{})
            if old['status']=='NEEDS_INPUT' and len(pending)==1 and decision!='no':
                name,spec = next(iter(pending.items()))
                if message in spec.get('choices',[]) and 'answer_id' not in spec:
                    opts['answers'][name]=message
                    _,report = refresh()
                    return record(run,turns,'answer',message,presentation(report,None),opts)
            shown = dict(old,status='NEEDS_REVISION',feedback=message,
                         prompt='What should change? Have the lead revise the plan and present it again.')
            # Persist feedback first so even a failed provider call cancels prior readiness.
            record(run,turns,'feedback',message,shown,opts)
            if decision=='no' or profile is None:
                return shown
            from .lead import clarify
            if callable(profile):
                label,profile = profile()
            else:
                label = None
            data, source = clarify(old,message,profile)
            if label:
                source['profile'] = label
            turns = history(run)
            _,report = refresh()
            if not report.get('scope_id') or report['scope_id']!=old.get('scope_id'):
                return record(run,turns,'refresh','',presentation(report,None),opts)
            opts['answers'].update(data['answers'])
            if data['cap'] is not None:
                opts['cap'] = data['cap']
            _, report = _prepare_offer(project,**opts)
            shown = presentation(report,data['restatement'],source)
            if data['question'] is not None:
                shown.update(status='NEEDS_REVISION',prompt=data['question'])
            return record(run,turns,'revise',data['restatement'],shown,opts,source=source)
        require(old['status']=='AWAITING_CONFIRMATION','resolve open decisions and restate the plan before yes')
        plan,report = refresh()
        shown = presentation(report,note,last.get('source'))
        if digest(shown)!=digest(old):
            require(not locked.exists(),'locked inputs changed, restore the approved project')
            shown = presentation(report,None)
            record(run,turns,'refresh','',shown,opts)
            return dict(shown,notice='Inputs changed. Review the refreshed plan before confirming again.')
        if 'recommendation' in report:
            require(attempt_limit in (None,1),'designed missions allow a single attempt per task')
            attempt_limit = 1
        if locked.exists():
            agreement = read(locked)['agreement']
            original = agreement.get('attempt_limit',attempt_limit or 3)
            require(attempt_limit in (None,original), 'attempt budget differs from approval')
            attempt_limit = original
        else:
            attempt_limit = attempt_limit or 3
            agreement = dict(turns=turns,turn=len(turns),reply=message,at=timestamp(),
                             attempt_limit=attempt_limit,
                             presentation_id=digest(shown),source='demo_replay' if fixture else 'operator')
        if not locked.exists() and 'recommendation' in report:
            agreement['delegation_version'] = 1
        frozen = lock_plan(plan,report,agreement)
        dump(locked,frozen['scope'])
        Queue(run/'run.db').create(frozen,cap=report['staffing']['cap'],attempt_limit=attempt_limit)
        return dispatch(run, detailed=True)
