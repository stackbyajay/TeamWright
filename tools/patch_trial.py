"""Compare the same six model/task pairs. Promising edits go to review even with a weak explanation."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from aura.diagnosis import _public, _request
from aura.dialogue import exclusive, read, timestamp
from aura.engineering import digest, require
from aura.manager import dump
from aura.patch_policy import eligibility, disposition
from tools import trace_study as study, verified_repair as base
from tools.diagnosis_trial import instant
from tools.repair_sensor import upstream, note

SOURCE = ROOT/'evidence/trace-study/trial'
QA = ROOT/'evidence/patch-study/qa'
PINS = {'7b': (base.MODEL, base.MODELS['7b']),
        '14b': ('qwen2.5-coder:14b-instruct-q3_K_S',
                'ff7e2b2086f712b6825d425ef5258234de6814b69cf4cf8b52cebcfef5a5396a')}
ORDER = tuple((size, task) for size in PINS for task in study.TASKS)
REPLY = 'yes'  # Require an explicit reply and a matching scope digest.
PROTOCOL = dict(version='0.3.8', goal='Compare verified engineering repairs on the same three frozen tasks.',
                models={k:list(v) for k,v in PINS.items()}, runtime=base.RUNTIME,
                order=[list(pair) for pair in ORDER], seconds=900, output_tokens=1024, attempts=2,
                roles=dict(lead=1, local_engineer=1, independent_verifier=1, adversarial_reviews=2),
                questions=[], minutes=[20,180], context=4096, temperature=0, threads=4,
                primary='all cases verified, correct contract, complexity met and zero regressions',
                secondary='explanation accurate on the concrete witness, owner decides release',
                constraints=['local only','no paid calls','no manual edits','no private feedback',
                             'no deployment','stop after first technical success or second failure'])


def request(size, job, example, attempt, previous=None):
    require(size in PINS and type(attempt) is int and attempt in (1,2), 'invalid request')
    profile = dict(kind='ollama', model=PINS[size][0], max_tokens=PROTOCOL['output_tokens'])
    rules = '\n'.join(line for line in upstream('tdd/SKILL.md').read_text().splitlines()
                      if line.startswith(('1. **', '- Do not ')))
    system = ('Repair the Python module. Return JSON with source (the complete corrected module) '
              'and cause (one short sentence explaining the faulty operation on the example). '
              'Submit only one plain function with the original signature. No annotations, '
              'decorators, imports, nested functions, tests, markdown, I/O or external state. '
              'Use built-in operations. Keep correct behavior. Check exact type requirements '
              'and count all copying costs against the complexity bound.\n' + rules)
    user = _public(job, example) + '\nCurrent implementation\n' + next(iter(job['files'].values()))
    if attempt == 2:
        user += ('\nA previous proposal did not qualify. Recheck the public example and every '
                 'contract requirement. Provide a corrected implementation, not a repetition.')
        if previous is not None:
            user += '\nPrevious unaccepted proposal for comparison only\n' + previous
    body = _request(profile, system, user, ('source','cause'))
    body['options'].update(num_thread=4, num_ctx=4096)
    return profile, body


def preview():
    prior = study.verify_lock(SOURCE, rerun=True)
    require(prior['scope_id'] == 'aad4c25a95da571cab6aecdb3bd04ff440625f563e3a9ccfc3fc66df71bc4d91',
            'wrong assignment set')
    templates = {}
    for task in study.TASKS:
        job = study.assignment(task)[2]
        example = prior['scope']['tasks'][task]['example']
        for n in (1, 2):
            bodies = []
            for size in PINS:
                body = request(size, job, example, n, 'PRIOR')[1]
                require(body.pop('model') == PINS[size][0], 'unknown model')
                bodies.append(body)
            require(bodies[0] == bodies[1], 'unmatched model requests')
            templates[f'{task}-{n}'] = digest(bodies[0])
    return dict(protocol=PROTOCOL, frozen=prior['scope_id'], templates=templates,
                adapter=base.sha((QA/'verify.py').read_bytes()))


def lock(folder, reply, expected):
    require(reply == REPLY, 'missing confirmation')
    scope = preview()
    require(expected == digest(scope), 'changed proposal')
    folder.mkdir(parents=True, exist_ok=False)
    dump(folder/'approval.json', dict(at=timestamp(), reply=reply, source='operator',
                                     scope=scope, scope_id=expected))
    shutil.copyfile(upstream('show-me-your-work/references/decision-log-template.tsv'),
                    folder/'decisions.tsv')
    note(folder,'v0.3.8','Lock','Confirmed matched budgets and conditional review','approval.json','ACCEPTED')


def verify(folder):
    receipt = read(folder/'approval.json')
    require(receipt['source']=='operator' and receipt['reply']==REPLY
            and receipt['scope_id']==digest(receipt['scope'])==digest(preview()),
            'input or trial policy drift')
    instant(receipt['at'])
    return receipt


def generate(folder, approval, size, task, attempt, parent, previous, *, live):
    """Exactly one shared-budget call. Only the matching arm can supply retry data."""
    directory = folder/'steps'/f'{size}-{task}-{attempt}'
    key = f'{task}-{attempt}'
    policy = read(SOURCE/'approval.json')['scope']['tasks'][task]
    job = study.assignment(task)[2]
    template = request(size, job, policy['example'], attempt, 'PRIOR')[1]
    template.pop('model')
    require(digest(template) == approval['scope']['templates'][key], 'template drift')
    prior = instant(parent['closed'] if 'closed' in parent else parent['at'])
    if attempt == 1:
        require(previous is None, 'cross-assignment data')
    else:
        require(attempt == 2 and parent['size'] == size and parent['task'] == task
                and parent['attempt'] == 1 and parent['next'] == 'RETRY', 'unauthorized retry')
        require((base.sha(previous.encode()) if previous is not None else None) ==
                parent.get('proposed_sha256'), 'changed earlier source')
    profile, body = request(size, job, policy['example'], attempt, previous)
    path = directory/'patch.json'
    claim = folder/'claims'/directory.name
    if live and not path.exists():
        require(not directory.exists() and not claim.exists(), 'incomplete reservation')
    else:
        require(claim.is_file() and claim.read_bytes() == b'', 'missing dispatch claim')
    item, metrics, answer = base.receive(
        directory, 'patch', profile, body, prior,
        digest([digest(approval),size,task,attempt,digest(parent)]), policy['example'], job,
        live=live and not path.exists(), pin=PINS[size], reservation=claim)
    return item, metrics, answer


def produce(path, data, *, create):
    if create:
        if isinstance(data, bytes):
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('xb') as file:
                file.write(data)
        else:
            dump(path, data)
    current = path.read_bytes() if isinstance(data, bytes) else read(path)
    same = current == data if isinstance(data,bytes) else digest(current) == digest(data)
    require(same, 'archived artifact differs from model or public assignment')


def issue(folder, path, data, since, *, create):
    """Record the exact review request and earliest valid response time before release."""
    path_stamp = folder/'issued'/path.parent.name/path.name
    if create:
        require(not path_stamp.exists(), 'missing previously issued packet')
        dump(path_stamp, dict(subject=digest(data), issued_at=timestamp()))
    stamp = read(path_stamp)
    require(stamp['subject'] == digest(data) and instant(stamp['issued_at']) >= instant(since),
            'unbound review request')
    produce(path, data, create=create)
    return stamp['issued_at']


def handoff(folder, approval, task, item, answer, *, live, trusted):
    """Reveal the module first. A separate explanation verdict cannot suppress measurement."""
    job = study.assignment(task)[2]
    policy = read(SOURCE/'approval.json')['scope']['tasks'][task]
    name, = job['files']
    source = answer['source'].encode()
    label = digest(item)[:16]
    inbox = folder/'blind'/label
    packet = dict(task=task, contract=job['brief'], module=name, subject=base.sha(source))
    create = live and not inbox.exists()
    produce(inbox/name, source, create=create)
    sent = issue(folder, inbox/'packet.json', packet, item['at'], create=create)
    ready = inbox/'source.ready'
    if live and not ready.is_file():
        return dict(wait='source', packet=label)
    require(ready.is_file(), 'missing source review')
    review = base.reviewed(inbox, 'source', packet['subject'], sent)
    require(type(review['safe_to_run']) is bool, 'explicit source decision required')
    allowed = {name, 'packet.json', 'source.review.json', 'source.ready'}
    if review['safe_to_run']:
        allowed.add('independent.json')
        record = read(inbox/'independent.json')
        require(record['adapter_sha256'] == approval['scope']['adapter'], 'unrelated adapter')
        for kind in ('starter', 'reference'):
            original = read(study.QA/f'{task}-{kind}.json')
            require(record['controls'][kind] == dict(source_sha256=original['source_sha256'],
                                                     cases_sha256=digest(original['cases'])),
                    'wrong controls')
        require(type(review['correct']) is type(review['complexity_met']) is bool, 'missing inspection')
    allowed.update(('reason.json', 'cause.review.json', 'cause.ready'))
    require({p.name for p in inbox.iterdir()} <= allowed,'unexpected review artifact')
    result = base.assess(inbox, task, policy, item, answer, trusted=trusted, engine=study)
    # Bind the text review to the source decision and independent case record.
    reason = dict(task=task, starter=job['files'], public=policy['example'], cause=answer['cause'],
                  subject=digest([digest(item),result]))
    opened = (inbox/'cause.review.json').exists() or (inbox/'cause.ready').exists()
    after = record['utc'] if review['safe_to_run'] else review['at']
    issued = issue(folder, inbox/'reason.json', reason, after,
                   create=live and not opened and not (inbox/'reason.json').exists())
    if live and not (inbox/'cause.ready').is_file():
        return dict(wait='cause', packet=label)
    require({p.name for p in inbox.iterdir()} == allowed, 'incomplete review')
    require({p.name for p in (folder/'issued'/label).iterdir()} == {'packet.json','reason.json'},
            'unexpected handoff')
    cause = base.reviewed(inbox, 'cause', reason['subject'], issued)
    require(type(cause['mechanism']) is type(cause['effect']) is bool
            and cause['cause_verified'] is (cause['mechanism'] and cause['effect']),
            'inconsistent cause review')
    if review['safe_to_run']:
        require(instant(cause['at']) >= instant(record['utc']), 'early explanation review')
    return dict(result, packet=label, cause_verified=cause['cause_verified'] and bool(answer['cause'].strip()),
                cause_review=digest(cause), reviewed_at=cause['at'])


def execute(folder, receipt, size, task, n, parent, previous, *, live, trusted):
    directory = folder/'steps'/f'{size}-{task}-{n}'
    path = directory/'decision.json'
    new = live and not path.exists()
    item, metrics, answer = generate(folder, receipt, size, task, n, parent, previous, live=new)
    job = study.assignment(task)[2]
    result = dict(size=size, task=task, attempt=n, call=metrics, receipt=digest(item),
                  qualified=False, state=metrics['state'])
    source = None
    if answer is not None:
        source = answer['source']
        files = {next(iter(job['files'])): source}
        eligible = eligibility(job['files'], files)
        result.update(proposed_sha256=base.sha(source.encode()), state=eligible)
        if eligible == 'REVIEW':
            assessment = handoff(folder, receipt, task, item, answer, live=new, trusted=trusted)
            if 'wait' in assessment:
                return assessment, None
            result.update(assessment)
    result['next'] = disposition(result, cause_verified=result.get('cause_verified',False), attempt=n)
    require({f.name for f in directory.iterdir()} ==
            {'patch.reserved','patch.json','patch.seal.json'} | (set() if new else {'decision.json'}),
            'unexpected attempt artifacts')
    if new:
        dump(path, dict(result, closed=timestamp()))
        note(folder,directory.name,'Close',result['state'],str(path.relative_to(folder)),result['next'])
    saved = read(path)
    require(digest(saved) == digest(dict(result,closed=saved['closed'])) and instant(saved['closed']) >=
            instant(result.get('reviewed_at',item['at'])), 'decision mismatch')
    return saved, source


def check_log(folder, decisions):
    """A saved close entry also prevents redispatch after losing an attempt directory."""
    lines = (folder/'decisions.tsv').read_text().splitlines()
    rows = [['v0.3.8','Lock','Confirmed matched budgets and conditional review',
             'approval.json','ACCEPTED']]
    for record in decisions:
        key = '{size}-{task}-{attempt}'.format(**record)
        rows.append([key,'Close',record['state'],f'steps/{key}/decision.json',record['next']])
    require(lines and lines[0].split('\t') == ['ts','phase','decision','why','evidence','result']
            and [s.split('\t')[1:] for s in lines[1:]] == rows, 'inconsistent decision log')
    for line in lines[1:]:
        instant(line.split('\t')[0])


def check_pending(folder, model, directory, blind):
    pending = tuple(PINS)[tuple(PINS).index(model):]
    require(not (folder/'summary.json').exists() and
            not any((folder/(key+'.sealed.json')).exists() for key in pending),
            'missing decision in sealed campaign')
    possible = set(blind)
    if (directory/'patch.json').is_file():
        possible.add(digest(read(directory/'patch.json'))[:16])
    for area in ('blind', 'issued'):
        require({p.name for p in (folder/area).glob('*')} <= possible,
                'unexpected prior review packet')


def campaign(folder, *, size=None, trusted=False):
    receipt = verify(folder)
    parent = receipt
    decisions, expected, blind = [], set(), set()
    for model, task in ORDER:
        previous = None
        for n in (1, 2):
            key = f'{model}-{task}-{n}'
            expected.add(key)
            directory = folder/'steps'/key
            if not (directory/'decision.json').exists():
                require(size == model, 'missing earlier decision or wrong model')
                require({f.name for f in (folder/'steps').glob('*')} <= expected,'out of order')
                check_pending(folder, model, directory, blind)
                check_log(folder, decisions)
                require({f.name for f in (folder/'claims').glob('*')} <= expected,
                        'out of order dispatch claim')
            parent, previous = execute(folder, receipt, model, task, n, parent, previous,
                                       live=model==size, trusted=trusted)
            if 'wait' in parent:
                return parent
            decisions.append(parent)
            if 'packet' in parent:
                blind.add(parent['packet'])
            if parent['next'] != 'RETRY':
                break
        if task == study.TASKS[-1]:
            issued = {label: {kind:read(folder/'issued'/label/(kind+'.json'))
                              for kind in ('packet','reason')} for label in blind}
            checkpoint = dict(model=model, decisions=digest(decisions), closed=parent['closed'],
                              handoffs=digest(issued))
            seal = folder/(model+'.sealed.json')
            if model == ORDER[-1][0] or not seal.exists() or size == model:
                check_log(folder, decisions)
            if not seal.exists() and model == size:
                require({f.name for f in (folder/'steps').glob('*')} == expected,'missing prior model seal')
                dump(seal,checkpoint)
            require(read(seal) == checkpoint,'invalid boundary between models')
            if size == model and model != ORDER[-1][0]:
                return dict(complete=model)
    require({f.name for f in (folder/'steps').iterdir()} == expected and
            {p.name for p in (folder/'claims').glob('*')} == expected and
            {p.name for p in (folder/'issued').glob('*')} == blind and
            {p.name for p in (folder/'blind').glob('*')} == blind,'unexpected trial artifacts')
    summary = dict(scope=receipt['scope_id'], attempts=decisions)
    produce(folder/'summary.json',summary,create=size is not None)
    return summary


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('action', choices=['preview','lock','advance','replay'])
    cli.add_argument('folder', nargs='?', type=Path)
    cli.add_argument('--model', choices=PINS)
    cli.add_argument('--scope-id')
    cli.add_argument('--reply')
    cli.add_argument('--trusted-code', action='store_true')
    args = cli.parse_args()
    if args.action == 'preview':
        data = preview()
        print(json.dumps(dict(scope_id=digest(data),scope=data),indent=2))
    elif args.action == 'lock':
        lock(args.folder, args.reply, args.scope_id)
    else:
        if args.action == 'advance':
            require(args.model in PINS,'explicit model required')
            with exclusive(args.folder):
                result = campaign(args.folder, size=args.model, trusted=args.trusted_code)
        else:
            result = campaign(args.folder, trusted=args.trusted_code)
        if 'attempts' in result:
            print(json.dumps(dict(attempts=len(result['attempts']), digest=digest(result))))
        else:
            print(json.dumps(result))


if __name__ == '__main__':
    main()
