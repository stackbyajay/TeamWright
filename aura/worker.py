"""One budgeted, inspectable provider proposal for an approved design."""
from contextlib import contextmanager
import signal
import time

from . import providers, resource, investigate83
from .dialogue import timestamp
from .engineering import digest, inspect_proposal, require
from .manager import assignment, dump, encoded


@contextmanager
def deadline(seconds):
    """Limit a single CLI call on POSIX. Does not cancel remote processing."""
    def timeout(*_):
        raise TimeoutError('provider wall time exhausted')

    require(signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0), 'a process timer is already active')
    prior = signal.signal(signal.SIGALRM, timeout)
    try:
        signal.setitimer(signal.ITIMER_REAL, seconds)
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, prior)


def check_provider_consent(agreement, config):
    """Keep offline teaching runs off real provider transports on every worker path."""
    source = agreement.get('source')
    require(source == 'operator' or
            (source == 'demo_replay' and config['kind'] == 'custom'
             and 'endpoint' not in config and 'key_env' not in config),
            'simulated approval is limited to a trusted offline adapter')


def assigned(state, name):
    plan = state['plan'].get('scope', {}).get('recommendation', {})
    if 'routing' in plan:
        return plan['routing']['assignments'][name]


def check_route(state, name, profile, config):
    """Bind the exact pre-limit profile. No provider settings are copied into the ticket."""
    route = assigned(state, name)
    if route is not None:
        require(route['profile'] == profile and route['fingerprint'] == digest(config)
                and route['kind'] == config['kind'] and route['model'] == config['model'],
                'profile differs from approved assignment for ' + name)
        recommendation = state['plan']['scope']['recommendation']
        if 'override' in route:
            from . import task_override
            task_override.check_transport(route['override'], config)
            require(task_override.cooled(recommendation, name, time.time()), 'task override backoff active')
        if 'delegation' in recommendation:
            from .allocate import check_transport
            check_transport(config)
        if 'capacity' in recommendation:
            from .capacity import eligible
            assessment = recommendation['capacity']['tasks'][name]
            limits = recommendation['compute']
            cold = 'management' in recommendation and assessment.get('source')=='unmeasured'
            require(eligible(assessment, recommendation) and assessment['profile']==profile
                    and (cold or (assessment['budget_ms'] <= 1000*min(config.get('timeout',limits['seconds_per_call']),
                                                          limits['seconds_per_call'])
                    and assessment['output_limit'] <= min(config.get('max_tokens',limits['tokens_per_call']),
                                                          limits['tokens_per_call']))),
                    'configured limits are tighter than the approved capacity for '+name)
    return route


def handoffs(state, name):
    result = {}
    for key in state['plan']['jobs'][name]['needs']:
        producer = state['tasks'][key]
        require(producer['state'] == 'VERIFIED' and producer['history'], 'missing verified handoff')
        verified = producer['history'][-1]
        source = digest(producer['proposal']['files'])
        require(verified['status'] == 'PASS' and verified['candidate'] == source
                and verified['ticket'] == producer['ticket'], 'changed verified handoff')
        result[key] = dict(candidate=source, receipt=producer['receipt_id'], check=digest(verified))
    return result


def recheck(root, state, names):
    """Check the dependency closure against the existing queue. Never run submitted code."""
    checked = set()
    def visit(name):
        if name in checked or assigned(state, name) is None:
            return
        for key in state['plan']['jobs'][name]['needs']:
            visit(key)
        task = state['tasks'][name]
        check_origin(root, state, name, task.get('worker'), task['proposal'])
        if task['state']=='VERIFIED':
            from .audit import _check, _counts, _subtests
            job = state['plan']['jobs'][name]
            record = task['history'][-1]
            source = digest(task['proposal']['files'])
            checks = [e.get('check_id') for e in state['events']
                      if e['action']=='CHECKED' and e['task']==name]
            require(checks==[digest(record)], 'changed verification record')
            require(record['status']=='PASS' and record['candidate']==source
                    and record['ticket']==task['ticket'] and record['builder']==task['builder']
                    and record['reviewer']==state['plan']['organisation']['assignments'][name]['reviewer'],
                    'invalid verified producer')
            for stage, original in [('public','baseline'), ('private','private_baseline')]:
                before = record[original]
                _counts(before)
                require(before['source']==digest(job['files']) and before['suite']==digest(job[stage]),
                        'invalid producer baseline')
                _subtests(record[stage],before,False)
                _check(record[stage],job[stage],source,before['ids'])
        checked.add(name)
    for name in names:
        visit(name)


def generate(q, snapshot, name, config, destination, *, on_pickup=None, profile=None):
    """Check shared capacity before consuming the reservation or making a call."""
    policy = snapshot['plan']['scope']['recommendation'].get('management')
    with resource.admission(policy, profile):
        return _generate(q, snapshot, name, config, destination, on_pickup=on_pickup, profile=profile)


def _generate(q, snapshot, name, config, destination, *, on_pickup, profile):
    """Consume the reservation before contacting the model. Never execute its text."""
    task = snapshot['tasks'][name]
    limits = snapshot['plan']['scope']['recommendation']['compute']
    require(task['state']=='BUILDING' and 'worker' not in task and task['attempt']==1,
            'one proposal per available assignment')
    ticket, builder = task['ticket'], task['builder']
    packet = assignment(snapshot, name)
    providers.validate(config)
    route = check_route(snapshot, name, profile, config)
    if route:
        current = q.snapshot()
        require(current['id']==snapshot['id'] and digest(snapshot['plan'])==current['plan_id']
                and digest(packet)==digest(assignment(current,name))
                and destination.resolve()==(q.path.parent/'proposals'/(name+'-1.json')).resolve(),
                'stale routed assignment or wrong proposal destination')
        if 'key_env' in config:
            providers._key(config)
    check_provider_consent(snapshot['plan']['scope']['agreement'], config)
    config = dict(config, max_tokens=min(limits['tokens_per_call'], config.get('max_tokens',limits['tokens_per_call'])),
                  timeout=min(limits['seconds_per_call'], config.get('timeout',limits['seconds_per_call'])))
    if 'capacity' in snapshot['plan']['scope']['recommendation']:
        fit = snapshot['plan']['scope']['recommendation']['capacity']['tasks'][name]
        config.update(timeout=min(fit['budget_ms']//1000, config['timeout']),
                      max_tokens=min(config['max_tokens'], fit['output_limit']))
    if route and 'override' in route:
        override = route['override']
        config.update(max_tokens=min(config['max_tokens'], override['output_tokens']),
                      timeout=min(config['timeout'], override['seconds']))
    providers.validate(config)
    record = destination.parent.parent/'receipts'/destination.name
    require(not destination.exists() and not record.exists(), 'an earlier proposal needs review')
    worker = 'provider-' + name
    route_args = {'route_id': digest(route)} if route else {}
    claim = q.pickup(name, builder, ticket, worker, generated=True, **route_args)
    if on_pickup is not None:
        on_pickup()
    receipt = dict(worker=worker, task=name, ticket=ticket, provider=config['kind'],
                   requested_model=config['model'], max_output=config['max_tokens'],
                   timeout_seconds=config['timeout'], packet=digest(packet), started=timestamp())
    if investigate83.tool_task(limits,name):
        receipt.update(provider='tool',requested_model=None,max_output=0,tool=investigate83.TOOL,
                       prediction_mode='deterministic',input_tokens=0,output_tokens=0,turns=[],prediction_records=[])
    if route:
        receipt.update(route=route, handoffs=handoffs(snapshot, name))
    start = time.monotonic()
    stage = 'REQUEST_FAILED'
    usage = {}
    try:
        if claim.get('guidance'):
            from .coaching import guided
            packet = guided(packet,claim['guidance'])
            receipt.update(guide_ref=claim['guide_ref'], guided_packet=digest(packet))
        # Pickup callbacks can outlive a guidance revision. Recheck admission
        # before the request, without holding the workforce DB during inference.
        from .workforce import gate
        with gate(snapshot['plan']['scope'], name):
            remaining = min(claim['until'] - time.time(), config['timeout'])
        if remaining <= 0:
            raise TimeoutError('assignment expired before the model call')
        predictive = limits.get('wav_prediction') in ('v1', 'v2', 'v3')
        if predictive:
            from . import wav_worker81
            try:
                answer = wav_worker81.propose(q,name,packet,config,receipt,usage,claim)
            except ValueError:
                if receipt.get('prediction_records'):
                    stage = 'INVALID_PROPOSAL'
                raise
        else:
            with deadline(remaining):
                answer = providers.propose(packet, config, receipt=receipt, usage=usage)
        # A provider may swallow the signal exception or return from a blocking
        # operation after its budget. The alarm alone is not proof of timeliness.
        if (time.time() >= claim['until'] if predictive else time.monotonic() - start >= remaining):
            raise TimeoutError('proposal returned after its deadline')
        stage = 'INVALID_PROPOSAL'
        if route and config['kind'] in ('openai', 'anthropic'):
            require(receipt.get('reported_model') == route['model'],
                    'routed work requires an exact reported model identity')
        if 'output_tokens' in usage:
            require(usage['output_tokens'] <= config['max_tokens'], 'provider exceeded the output limit')
        receipt['candidate'] = inspect_proposal(snapshot['plan']['jobs'][name], ticket, answer)
        state = q.snapshot()
        current = state['tasks'][name]
        require(state['state']=='OPEN' and current['state']=='BUILDING' and
                current.get('worker')==worker and current['ticket']==ticket,
                'assignment expired during generation')
        dump(destination, answer)
        receipt['status'] = 'AWAITING_INSPECTION'
    except Exception as error:
        receipt['status'] = 'TIMEOUT' if isinstance(error,(TimeoutError, providers.ProviderTimeout)) else stage
        try:
            q.fail_build(name, builder, ticket, receipt['status'], worker=worker)
        except ValueError:
            # Cancellation or expiry may have settled this exact attempt already.
            now = q.snapshot()['tasks'][name]
            if now['state']=='BUILDING' and now.get('ticket')==ticket:
                raise
        raise
    finally:
        receipt.update(usage)
        receipt.update(ended=timestamp(), elapsed_seconds=round(time.monotonic()-start,3))
        dump(record, receipt)
        if route:
            # Preserve the actual generated record before a reviewer can accept it.
            # A crash between writes leaves a spent, unconfirmed reservation.
            with q.transaction() as (current, _):
                live = current['tasks'][name]
                require(current['id']==snapshot['id'] and 'receipt_id' not in live
                        and any(e['action']=='PICKUP' and e['task']==name
                                and e['ticket']==ticket and e.get('route_id')==digest(route)
                                for e in current['events']), 'wrong provider reservation')
                live['receipt_id'] = digest(receipt)
    return receipt


def check_origin(root, state, name, worker, proposal):
    """Reconcile a generated submission with its single public request and receipt."""
    from .dialogue import read
    from .engineering import packet

    plan = state['plan']
    scope = plan.get('scope', {})
    route = assigned(state, name)
    if route is not None:
        require(worker == 'provider-' + name, 'a routed task requires its provider receipt')
    if 'recommendation' not in scope or worker != 'provider-' + name:
        return
    limits = scope['recommendation']['compute']
    filename = name+'-1.json'
    receipt = read(root/'receipts'/filename)
    source = read(root/'proposals'/filename)
    if limits.get('wav_prediction') in ('v1', 'v2', 'v3'):
        from .wav_worker81 import check_origin as check_prediction
        check_prediction(root,state,name,receipt,proposal)
    sent = packet(plan['jobs'][name], proposal['ticket'], scope)
    outbox = root/'outbox'/filename
    from .coaching import guide, guided
    advice = guide(state.get('coaching',{}).get(name,{}))
    if advice:
        require(receipt.get('guide_ref') == advice['ref']
                and receipt.get('guided_packet') == digest(guided(sent,advice)),
                'provider manager advice changed')
    else:
        require('guide_ref' not in receipt and 'guided_packet' not in receipt,
                'unexpected provider manager advice')
    require(digest(sent) == receipt['packet'] and outbox.is_file() and outbox.read_bytes() == encoded(sent)
            and receipt['status']=='AWAITING_INSPECTION' and receipt['worker']==worker
            and receipt['task']==name and receipt['ticket']==proposal['ticket']
            and source==proposal and digest(proposal['files'])==receipt['candidate'],
            'submitted bytes differ from the provider proposal or packet')
    tool=investigate83.tool_task(limits,name)
    if tool:
        investigate83.check_tool_receipt(receipt)
    else:
        require(type(receipt['max_output']) is int and 0 < receipt['max_output'] <= limits['tokens_per_call'],
                'provider output cap differs from approved limits')
    require(type(receipt['timeout_seconds']) in (float,int)
            and 0 < receipt['timeout_seconds'] <= limits['seconds_per_call'],
            'provider request differs from approved limits')
    require(tool or (receipt.get('provider') in ('ollama','openai','anthropic','custom')
            and providers._model_name(receipt.get('requested_model'))), 'missing provider or model name')
    if 'capacity' in scope['recommendation']:
        from .capacity import check_limits
        check_limits(scope['recommendation'], name, receipt)
    if receipt['provider']=='ollama':
        providers._reported_model(dict(model=receipt.get('reported_model')),
                                  dict(kind='ollama',model=receipt['requested_model']),None)
    if 'output_tokens' in receipt:
        require(type(receipt['output_tokens']) is int and 0<=receipt['output_tokens']<=receipt['max_output'],
                'provider usage exceeds approved limit')
    if route is not None:
        if 'override' in route:
            from .task_override import check_receipt
            check_receipt(route['override'], receipt)
        task = state['tasks'][name]
        pickups = [e for e in state['events'] if e['action']=='PICKUP' and e['task']==name]
        require(len(pickups)==1 and pickups[0]['ticket']==receipt['ticket']
                and pickups[0]['worker']==worker and pickups[0].get('route_id')==digest(route)
                and digest(receipt.get('route'))==digest(route)
                and (tool or (receipt['provider']==route['kind'] and receipt['requested_model']==route['model']))
                and digest(receipt.get('handoffs'))==digest(handoffs(state,name)),
                'assignment or verified handoff differs from receipt')
        if route['kind'] in ('openai','anthropic'):
            require(receipt.get('reported_model')==route['model'], 'reported model differs from route')
        require(task.get('receipt_id')==digest(receipt), 'missing or changed generated receipt')
        return digest(receipt)
