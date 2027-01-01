"""Bounded manager advice. Only the queue can authorise work or accept a result."""
from pathlib import Path

from . import coaching_model, dialogue
from .engineering import digest, require
from .hierarchy import hierarchy


def _public(scope, manager, task, stage, actions, facts, question=None, answer=None):
    """Select a single public contract. Never pass a snapshot or test feedback to a model."""
    row = hierarchy(scope)['assignments'].get(task)
    require(row and row['manager'] == manager, 'only the direct manager can coach this task')
    progress = dict(facts, inputs=sorted({i for c in row['contracts'] for i in c['reads']}),
                    constraints=scope['constraints'])
    if stage == 'DRAFT':
        progress['outcome'] = scope['restatement']
    else:
        progress['expected_outcome'] = scope['restatement']
    if scope.get('answers'):
        progress['decisions'] = {k:dict(question=scope['decisions'][k]['ask'], answer=a)
                                 for k,a in scope['answers'].items()}
    return dict(goal=scope['goal'], manager=manager, task=task, module=row['module'],
                engineer=row['builder'], checks=row['checks'], handoffs=row['handoffs'],
                outputs=row['outputs'], risk=row['risk'], stage=stage,
                allowed_actions=actions, question=question, answer=answer, progress=progress)


def preview(file, manager, task, config):
    """Plan on a public design file alone. No mission or worker ticket exists here."""
    from .design import preview as design_preview
    draft = design_preview(dialogue.read(Path(file)))
    require(draft['status'] == 'DRAFT', 'resolve open decisions and planning limits first')
    context = _public(draft['forecast'], manager, task, 'DRAFT', ['guide','ask'], {})
    decision, receipt = coaching_model.advise(context, config)
    return dict(mode='PREVIEW', task=task, manager=manager, dispatched=False,
                decision=decision, receipt=receipt, context_digest=digest(context))


def _sealed(**fields):
    return dict(fields, ref=digest(fields))


def _binding(state, name):
    # Expiry removes the active ticket. The original claim remains in the ledger.
    claims = [e for e in state['events'] if e.get('task') == name and e['action']=='CLAIM']
    require(len(claims)==1 and state['tasks'][name]['attempt']==1, 'expected one design claim')
    return digest([state['id'], state['plan_id'], name, claims[0]['ticket']])


def _decision(rows, phase):
    row = rows.get(phase, {})
    return row.get('decision', {}) if row.get('status') == 'RECORDED' else {}


def pending(rows):
    return _decision(rows, 'plan').get('action') == 'ask' and 'answer' not in rows


def guide(rows):
    # An answer can reach its own engineer without waiting for a model followup.
    if 'verified_source' in rows:
        return rows['verified_source']
    delivery = {}
    if 'answer' in rows:
        delivery.update(ref=rows['answer']['ref'],clarification=dict(
            question=rows['plan']['decision']['message'],answer=rows['answer']['text']))
    for key in ('followup','plan'):
        if _decision(rows,key).get('action') == 'guide':
            delivery.update(ref=rows[key]['ref'], decision=rows[key]['decision'])
            break
    return delivery or None


def _context(state, manager, task, root=None):
    scope = state['plan'].get('scope', {})
    require('recommendation' in scope and state['attempt_limit']==1 and task in scope['work'],
            'coaching requires an assigned designed task')
    require('routing' not in scope['recommendation'], 'routed work has no extra manager call budget')
    item = state['tasks'][task]
    rows = state.get('coaching',{}).get(task,{})
    stage = item['state']
    if state['state']=='BLOCKED' and stage=='BLOCKED':
        phase, actions = 'correction', ['correct']
    elif state['state']=='OPEN' and stage=='BUILDING' and 'worker' not in item:
        require(not pending(rows),'wait for the assigned engineer to answer')
        stage = 'AWAITING_PICKUP'
        phase, actions = ('followup',['guide']) if 'answer' in rows else ('plan',['guide','ask'])
    elif state['state']=='OPEN' and stage in ('BUILDING','SUBMITTED','CHECKING'):
        phase, actions = 'assessment', ['assess']
        if stage=='BUILDING':
            stage = 'PICKED_UP'
    else:
        raise ValueError('this task has no available manager action')
    # Report states only. Test source, reviewer prose, stdout and provider responses
    # remain private. A pickup is not proof the engineer is currently active.
    last = next(e for e in reversed(state['events']) if e.get('task')==task)
    facts = dict(verified_inputs=scope['work'][task]['needs'], event=last['action'],
                 attempt=item['attempt'])
    facts['outcome'] = last.get('status',last.get('failure'))
    if stage in ('PICKED_UP','AWAITING_PICKUP'):
        from .progress import proposal_stage
        facts['artifact_stage'] = proposal_stage(root,state,task,dict(worker=item.get('worker'),attempt=item['attempt']))
    if stage=='BLOCKED' and item['history']:
        facts['public_result'] = item['history'][-1].get('public',{}).get('status','NOT_TESTED')
    question = _decision(rows, 'plan').get('message') if 'answer' in rows else None
    context = _public(scope,manager,task,stage,actions,facts,question,rows.get('answer',{}).get('text'))
    return phase, context


def _book(state, name):
    return state.setdefault('coaching',{}).setdefault(name,{})


def coach(run, manager, task, config):
    """Reserve before calling the provider. A lost reservation cannot trigger a retry."""
    from .queue import Queue
    from .worker import check_provider_consent
    from .providers import _key
    queue = Queue(Path(run)/'run.db')
    profile = coaching_model.limits(config)
    key = _key(profile)
    require(not key or key not in profile['model'], 'invalid manager profile')
    with queue.transaction(check_inputs=True) as (state, at):
        phase, context = _context(state, manager, task, queue.path.parent)
        check_provider_consent(state['plan']['scope']['agreement'], profile)
        rows = _book(state, task)
        require(phase not in rows, 'this manager request has already been reserved')
        basis = dict(binding=_binding(state,task), phase=phase, manager=manager, task=task,
                     context=digest(context), requested_at=at, model=profile['model'],
                     provider=profile['kind'])
        claim = rows[phase] = _sealed(**basis,status='RESERVED')

    # Other teams and cancellation remain responsive while the model is thinking.
    try:
        decision, receipt = coaching_model.advise(context, profile)
        with queue.transaction(check_inputs=True) as (state, at):
            latest, updated = _context(state, manager, task, queue.path.parent)
            rows = _book(state, task)
            require(latest == phase and rows.get(phase)==claim
                    and _binding(state,task)==basis['binding']
                    and digest(updated)==basis['context'], 'manager response superseded')
            coaching_model.validate_decision(updated,decision)
            record = rows[phase] = _sealed(**basis,status='RECORDED',decision=decision,receipt=receipt)
        return record
    except Exception:
        with queue.transaction() as (state, at):
            rows = state.get('coaching',{}).get(task,{})
            if rows.get(phase)==claim:
                rows[phase] = _sealed(**basis,status='NOT_APPLIED')
        raise


def answer(run, task, ref, message, engineer):
    """Record an implementation clarification only. This does not edit the scope."""
    from .intake import text
    from .queue import Queue
    require(text(message) and len(message)<=512 and message.isprintable(),
            'answer in one public line of at most 512 characters')
    with Queue(Path(run)/'run.db').transaction(check_inputs=True) as (state, at):
        rows = state.get('coaching',{}).get(task,{})
        require(pending(rows) and rows['plan']['ref']==ref, 'no matching open question')
        item = state['tasks'][task]
        require(state['state']=='OPEN' and item['state']=='BUILDING' and 'worker' not in item
                and engineer==item['builder'], 'only the assigned engineer can answer before pickup')
        rows['answer'] = _sealed(task=task,engineer=engineer,question=ref,text=message,
                                 binding=_binding(state,task),at=at)
        return rows['answer']


def correction_for(state, ref):
    """Return only actionable advice. A failed ticket stays closed."""
    require(state['state']=='BLOCKED', 'only a blocked mission can supply corrections')
    validate_history(state)
    for task, rows in state.get('coaching',{}).items():
        item = rows.get('correction',{})
        if item.get('ref')==ref and _decision(rows,'correction').get('action')=='correct':
            scope = state['plan']['scope']
            phase, context = _context(state,item['manager'],task)
            require(phase=='correction' and item['context']==digest(context),'stale manager correction')
            return dict(ref=ref,task=task,manager=item['manager'],engineer=scope['work'][task]['builder'],
                        module=context['module'], message=item['decision']['message'],
                        steps=item['decision']['steps'])
    raise ValueError('no matching manager correction for this mission')


def validate_history(state, root=None):
    """Reconcile local side records with a single assignment and the original public checks."""
    from .live_worker57 import validate
    validate(state, root)
    for task, item in state['tasks'].items():
        rows = state.get('coaching',{}).get(task)
        require(item.get('coaching_digest') == (digest(rows) if rows else None),
                'manager history and assignment differ')
    for task, rows in state.get('coaching',{}).items():
        if 'verified_source' in rows:
            continue  # Independently replayed against the producer records above.
        scope = state['plan']['scope']
        job = scope['work'][task]
        binding = _binding(state,task)
        permitted = dict(plan=['guide','ask'], followup=['guide'], assessment=['assess'],
                         correction=['correct'])
        for key,row in rows.items():
            require(row['ref']==digest({k:v for k,v in row.items() if k!='ref'})
                    and row['binding']==binding and row['task']==task, 'manager record changed')
            if key=='answer':
                require(_decision(rows,'plan').get('action')=='ask' and row['question']==rows['plan']['ref']
                        and row['engineer']==job['builder'], 'answer differs from recorded question')
                continue
            require(key in permitted and key==row['phase'] and row['manager']==job['manager']
                    and row['status'] in ('RESERVED','RECORDED','NOT_APPLIED')
                    and (key!='followup' or 'answer' in rows), 'invalid manager record')
            if row['status']=='RECORDED':
                checks = scope['recommendation']['basis'][task]['checks']
                coaching_model.validate_decision(dict(allowed_actions=permitted[key],checks=checks),
                                                 row['decision'])
    for event in state['events']:
        if event['action']=='SUBMIT':
            rows = state.get('coaching',{}).get(event['task'],{})
            require(not pending(rows) and (not guide(rows) or event.get('worker')),
                    'submission omitted manager clarification or advice')
        if event['action']=='PICKUP':
            rows = state.get('coaching',{}).get(event['task'],{})
            selected = guide(rows)
            require(not pending(rows) and event.get('guide_ref')==(selected['ref'] if selected else None),
                    'pickup and manager advice differ')


def reconcile_history(state, root):
    """Close outstanding requests atomically with a change of stage, including export eligibility."""
    for task, rows in state['coaching'].items():
        for phase, row in rows.items():
            if row.get('status') != 'RESERVED':
                continue
            try:
                current, context = _context(state,row['manager'],task,root)
                if phase == current and digest(context) == row['context']:
                    continue
            except ValueError:
                pass
            fields = {k:v for k,v in row.items() if k not in ('ref','status')}
            rows[phase] = _sealed(**fields,status='NOT_APPLIED')
        state['tasks'][task]['coaching_digest'] = digest(rows)


def guided(packet, record):
    """Keep the outbox immutable, recording the augmented request separately."""
    import json
    if not record:
        return packet
    if 'sources' in record:
        from .live_worker57 import render
        return render(packet, record)
    body = json.dumps({k:v for k,v in record.items() if k!='ref'},ensure_ascii=False)
    return dict(packet,brief=packet['brief']+'\n\nAdvisory steps from the manager. '
                'The approved contract and checks take priority.\n'+body)
