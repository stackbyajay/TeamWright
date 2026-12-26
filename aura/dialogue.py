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
        updated['restatement'] = note
    if report['status']=='AWAITING_CONFIRMATION':
        updated['prompt'] = ('Does this goal, staffing, timing and acceptance plan match your intent? '
                             'Reply yes to lock and start, no to pause, or type a correction.')
    elif report['status']=='NEEDS_INPUT':
        updated['prompt'] = 'Resolve outstanding questions before confirmation. For yes/no choices use revise with --answer id=value.'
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
    with exclusive(run):
        require(not (run/'run.db').exists() and not history(run)
                and not (run/'requirements.json').exists(), 'use a fresh run folder')
        guard_start(run)
        _,report = prepare(project,**opts)
        dump(run/'project.json',{'project':str(Path(project).resolve())})
        return record(run, [], 'present', '',presentation(report,None),opts)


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
    scope = dict(report,status='ACCEPTED',approval='explicit',agreement=agreement)
    if 'recommendation' in report:
        require(agreement.get('attempt_limit')==1, 'designed missions allow a single attempt per task')
    if 'lead_update' in shown:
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
        project = read(run/'project.json')['project']
        last = turns[-1]
        old = last['presentation']
        opts = dict(last['options'],answers=last['options']['answers'].copy())
        note = old.get('lead_update')
        decision = message.strip().casefold()
        locked = run/'requirements.json'
        if locked.exists():
            require(not revise and decision=='yes','a lock exists, resume the approved start with yes')
        def refresh():
            plan, report = prepare(project,prior=old.get('decisions',{}),**opts)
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
            _,report = prepare(project,**opts)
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
            _, report = prepare(project,**opts)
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
        frozen = lock_plan(plan,report,agreement)
        dump(locked,frozen['scope'])
        Queue(run/'run.db').create(frozen,cap=report['staffing']['cap'],attempt_limit=attempt_limit)
        return dispatch(run)
