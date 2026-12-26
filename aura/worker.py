"""One budgeted, inspectable provider proposal for an approved design."""
from contextlib import contextmanager
import signal
import time

from . import providers
from .dialogue import timestamp
from .engineering import digest, inspect_proposal, require
from .manager import assignment, dump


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


def generate(q, snapshot, name, config, destination):
    """Consume the reservation before contacting the model. Never execute its text."""
    task = snapshot['tasks'][name]
    limits = snapshot['plan']['scope']['recommendation']['compute']
    require(task['state']=='BUILDING' and 'worker' not in task and task['attempt']==1,
            'one proposal per available assignment')
    ticket, builder = task['ticket'], task['builder']
    packet = assignment(snapshot, name)
    providers.validate(config)
    config = dict(config, max_tokens=min(limits['tokens_per_call'], config.get('max_tokens',limits['tokens_per_call'])),
                  timeout=min(limits['seconds_per_call'], config.get('timeout',limits['seconds_per_call'])))
    providers.validate(config)
    record = destination.parent.parent/'receipts'/destination.name
    require(not destination.exists() and not record.exists(), 'an earlier proposal needs review')
    worker = 'provider-' + name
    claim = q.pickup(name, builder, ticket, worker, generated=True)
    receipt = dict(worker=worker, task=name, ticket=ticket, provider=config['kind'],
                   requested_model=config['model'], max_output=config['max_tokens'],
                   timeout_seconds=config['timeout'], packet=digest(packet), started=timestamp())
    start = time.monotonic()
    stage = 'REQUEST_FAILED'
    usage = {}
    try:
        remaining = min(claim['until'] - time.time(), config['timeout'])
        if remaining <= 0:
            raise TimeoutError('assignment expired before the model call')
        with deadline(remaining):
            answer = providers.propose(packet, config, receipt=receipt, usage=usage)
        stage = 'INVALID_PROPOSAL'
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
    return receipt


def check_origin(root, state, name, worker, proposal):
    """Reconcile a generated submission with its single public request and receipt."""
    from .dialogue import read
    from .engineering import packet

    plan = state['plan']
    scope = plan.get('scope', {})
    if 'recommendation' not in scope or worker != 'provider-' + name:
        return
    limits = scope['recommendation']['compute']
    filename = name+'-1.json'
    receipt = read(root/'receipts'/filename)
    source = read(root/'proposals'/filename)
    sent = packet(plan['jobs'][name], proposal['ticket'], scope)
    require(digest(sent) == receipt['packet'] == digest(read(root/'outbox'/filename))
            and receipt['status']=='AWAITING_INSPECTION' and receipt['worker']==worker
            and receipt['task']==name and receipt['ticket']==proposal['ticket']
            and source==proposal and digest(proposal['files'])==receipt['candidate'],
            'submitted bytes differ from the provider proposal or packet')
    require(type(receipt['max_output']) is int and 0 < receipt['max_output'] <= limits['tokens_per_call']
            and type(receipt['timeout_seconds']) in (float,int)
            and 0 < receipt['timeout_seconds'] <= limits['seconds_per_call'],
            'provider request differs from approved limits')
    require(receipt.get('provider') in ('ollama','openai','anthropic','custom')
            and providers._model_name(receipt.get('requested_model')), 'missing provider or model name')
    if receipt['provider']=='ollama':
        providers._reported_model(dict(model=receipt.get('reported_model')),
                                  dict(kind='ollama',model=receipt['requested_model']),None)
    if 'output_tokens' in receipt:
        require(type(receipt['output_tokens']) is int and 0<=receipt['output_tokens']<=receipt['max_output'],
                'provider usage exceeds approved limit')
