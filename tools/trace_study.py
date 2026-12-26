"""Compare ordinary and trace-assisted diagnosis using the 0.3.6 verified repair driver."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from aura import providers
from aura.dialogue import exclusive, read, timestamp
from aura.engineering import digest, require
from aura.intake import prepare
from aura.manager import dump
from aura.trace_compare import ARMS, evidence_block, numbered, prompt_pair
from tools import verified_repair as base
from tools.diagnosis_trial import instant, request
from tools.public_execution import capture
from tools.repair_sensor import note, upstream

QA = ROOT/'evidence/trace-study/qa'
TASKS = ('pcm', 'framing', 'loadcurve')
ORDER = [('pcm', 'ordinary'), ('pcm', 'traced'), ('framing', 'traced'),
         ('framing', 'ordinary'), ('loadcurve', 'ordinary'), ('loadcurve', 'traced')]
REPLY = 'yes'  # Require an explicit reply and a matching scope digest.
PROTOCOL = dict(base.PROTOCOL, version='0.3.7', order=[list(x) for x in ORDER],
                goal='Compare ordinary and trace-assisted diagnosis, then validate on a held-out assignment.',
                minutes=[25, 180], holdout=TASKS[-1], primary='fully verified tasks per arm',
                secondary='cause accepted with matching values, calls, wall time and tokens',
                acceptance=['specific faulty operation, causal effect on public example and intended correction',
                            'exact observed and expected values', 'reviewed source, complexity per contract',
                            'independent agreement, every case passing, zero regressions', 'two adversarial reviews'])


def assignment(task):
    require(task in TASKS, 'unknown task')
    if task != TASKS[-1]:
        return base.assignment(task)
    plan, report = prepare(ROOT/'examples'/task)
    require(report['status'] == 'AWAITING_CONFIRMATION' and not report['questions'], 'open scope')
    key, = plan['jobs']
    job = plan['jobs'][key]
    name, = job['files']
    return plan, key, job, {name: (QA.parent/'reference'/name).read_text()}


def build(arm, trace, stage, job, example, attempt, answer=None, used=0, previous=None):
    require(arm in ARMS and stage in ('diagnose', 'write') and attempt in (1, 2), 'bad stage')
    profile, body = request(stage, job, dict(example=example), answer, used)
    system, user = body['messages']
    if stage == 'diagnose':
        code, = job['files'].values()
        require(user['content'].endswith(code) and example == trace['public'], 'different reproducer')
        user['content'] = user['content'][:-len(code)] + numbered(code)
        if attempt == 2 and previous:
            user['content'] += '\nPrior unsuccessful proposal for comparison only\n' + previous
        if arm == 'traced':
            user['content'] += evidence_block(job, trace)
        system['content'] += (' In cause, name the faulty expression or line, explain its Python behavior '
                              'on this exact input, and identify the first wrong state. A symptom is insufficient. '
                              'In strategy, predict what should happen at that point. Use plain English. '
                              'Copy exception names without parentheses.')
    else:
        system['content'] += (' Check all input types, boundaries and data preservation before answering. '
                              'Meet the stated complexity bound, including total copying cost.')
    if attempt == 2:
        system['content'] += (' The prior attempt did not qualify. Re-evaluate from first principles. '
                              'Follow this particular input step by step and avoid repeating the earlier conclusion.')
    return profile, body


def inputs():
    """Content, including the holdout contract and independent runner, frozen before dispatch."""
    paths = [p for p in QA.rglob('*') if p.suffix in ('.py', '.json')]
    for task, spec in read(QA/'frozen.json').items():
        paths.extend(ROOT/p for p in spec['files'])
        project = ROOT/'examples'/base.TASKS.get(task, task)
        paths.extend(p for p in project.rglob('*') if p.suffix in ('.json', '.py', '.md'))
    return {str(p.relative_to(ROOT)): base.sha(p.read_bytes()) for p in paths}


def freeze_task(task):
    pins = read(QA/'frozen.json')[task]
    require(all(base.sha((ROOT/path).read_bytes()) == v for path,v in pins['files'].items()),
            'frozen test material changed')
    data = assignment(task)
    job = data[2]
    record = capture(task, job, provenance='Inspected public starter before dispatch')
    def standard(*args, **kw):
        return build('ordinary', record, *args, **kw)
    section = base.measure(task, data, pins, QA, base.sha((QA/'independent.py').read_bytes()),
                           base.sha((QA/'frozen.json').read_bytes()), standard)
    require(record['public'] == section['example'], 'different public example')
    pairs = {}
    for n in (1, 2):
        pairs[str(n)] = prompt_pair(lambda arm: build(
            arm, record, 'diagnose', job, section['example'], n, previous='PRIOR')[1], job, record)
    return dict(section, trace=record, pairs=pairs, complexity_field='complexity_met')


def preview():
    return dict(protocol=PROTOCOL, inputs=inputs(), tasks={task:freeze_task(task) for task in TASKS})


def lock(folder, reply, expected):
    require(reply == REPLY, 'need confirmation of this study')
    proposal = preview()
    require(digest(proposal) == expected, 'changed proposal')
    folder.mkdir(parents=True, exist_ok=False)
    receipt = dict(scope=proposal, scope_id=expected, reply=reply, source='operator', at=timestamp())
    dump(folder/'approval.json', receipt)
    for arm in ARMS:
        dump(folder/arm/'approval.json', dict(receipt, arm=arm))
        shutil.copyfile(upstream('show-me-your-work/references/decision-log-template.tsv'),
                        folder/arm/'decisions.tsv')
        note(folder/arm, 'v0.3.7', 'Lock', 'Owner confirmed study', 'approval.json', 'ACCEPTED')


def verify_lock(folder, *, rerun=False):
    record = read(folder/'approval.json')
    scope = record['scope']
    require(record['reply'] == REPLY and record['source'] == 'operator'
            and record['scope_id'] == digest(scope) and scope['protocol'] == PROTOCOL
            and set(scope['tasks']) == set(TASKS) and scope['inputs'] == inputs(), 'scope drift')
    instant(record['at'])
    for arm in ARMS:
        require(read(folder/arm/'approval.json') == dict(record, arm=arm), 'arm drift')
    if rerun:
        require(scope == preview(), 'controls or public traces did not reproduce')
    return record


class Arm:
    """Inject only the locked assignment, trace and request builder."""
    assignment = staticmethod(assignment)

    def __init__(self, folder, arm, task, receipt):
        self.arm = arm
        self.folder = folder / arm
        self.task = task
        self.receipt = receipt
        self.policy = receipt['scope']['tasks'][task]

    def approved(self, folder, task):
        require(folder == self.folder and task == self.task
                and verify_lock(folder.parent) == self.receipt, 'different study')
        return dict(self.receipt, arm=self.arm)

    def prompt(self, *args, **kwargs):
        return build(self.arm, self.policy['trace'], *args, **kwargs)

    def act(self, n, action, trusted):
        return base.step(self.folder, self.task, n, action, trusted=trusted, engine=self)


def check_cause(review):
    fields = [review[k] for k in ('mechanism', 'effect', 'correction')]
    require(all(type(v) is bool for v in fields) and review['cause_verified'] is all(fields),
            'missing or inconsistent independent finding')


def material(folder, engine, n, stage, *, check_only=False):
    directory = engine.folder/f'{engine.task}-{n}'
    item = read(directory/(stage+'.json'))
    token = digest(item)
    label = token[:14]
    inbox = folder/'blind'/label
    if any((inbox/name).exists() for name in ('ready','source.review.json','cause.review.json')):
        check_only = True
    job = assignment(engine.task)[2]
    info = dict(task=engine.task, contract=job['brief'], public=engine.policy['example'])
    if stage == 'diagnose':
        content = providers._decode(item['call']['response']['message']['content'])
        info.update(original=job['files'], diagnosis=content, subject=token)
    else:
        name, = job['files']
        payload = (directory/name).read_bytes()
        info.update(module=name, subject=base.sha(payload))
        if not check_only:
            inbox.mkdir(exist_ok=True, parents=True)
        if not check_only and not (inbox/name).exists():
            with (inbox/name).open('xb') as stream:
                stream.write(payload)
        require((inbox/name).read_bytes() == payload, 'blind copy differs')
    if check_only:
        require(read(inbox/'packet.json') == info, 'blind packet changed')
    else:
        dump(inbox/'packet.json', info)
    return inbox


def audit_review(folder, engine, n, decision):
    directory = engine.folder/f'{engine.task}-{n}'
    labels = set()
    for stage, kind in [('diagnose','cause'), ('write','source')]:
        if kind+'_review' not in decision:
            continue
        inbox = material(folder, engine, n, stage, check_only=True)
        filename = kind+'.review.json'
        require((inbox/'ready').is_file() and read(inbox/filename) == read(directory/filename),
                'independent review differs from attestation')
        allowed = {'packet.json', 'ready', filename}
        if stage == 'write':
            allowed.add(read(inbox/'packet.json')['module'])
            if 'qa' in decision:
                require(read(inbox/'independent.json') == read(directory/'independent.json'),
                        'independent evidence differs from attestation')
                allowed.add('independent.json')
        require({p.name for p in inbox.iterdir()} == allowed, 'unexpected review artifacts')
        labels.add(inbox.name)
    return labels


def accept_review(directory, inbox, kind):
    filename = kind+'.review.json'
    if not (inbox/'ready').is_file():
        return False
    packet = read(inbox/'packet.json')
    stage = 'diagnose' if kind == 'cause' else 'write'
    item = read(directory/(stage+'.json'))
    report = base.reviewed(inbox, kind, packet['subject'], item['at'])
    allowed = {'packet.json', 'ready', filename}
    qa = None
    if kind == 'cause':
        require(packet['subject'] == digest(item), 'unrelated diagnosis')
        check_cause(report)
    else:
        name = packet['module']
        allowed.add(name)
        payload = (directory/name).read_bytes()
        require((inbox/name).read_bytes() == payload and base.sha(payload) == packet['subject']
                and type(report['safe_to_run']) is bool, 'unrelated source')
        if report['safe_to_run']:
            require(type(report['complexity_met']) is type(report['correct']) is bool,
                    'missing contract or complexity review')
            allowed.add('independent.json')
            qa = read(inbox/'independent.json')
            task = packet['task']
            policy = read(directory.parent/'approval.json')['scope']['tasks'][task]
            base.check_qa(task, policy, qa, {name: payload.decode()}, report)
    require({p.name for p in inbox.iterdir()} == allowed, 'unexpected review artifacts')
    if qa is not None:
        dump(directory/'independent.json', qa)
    dump(directory/filename, report)
    return True


def run_one(folder, engine, attempt, *, trusted, prior=None):
    directory = engine.folder/f'{engine.task}-{attempt}'
    path = directory/'diagnose.json'
    action = 'inspect_diagnosis' if path.exists() else 'diagnose'
    metrics = engine.act(attempt, action, trusted)['metrics']
    require(prior is None or instant(read(path)['call']['started']) >= prior,
            'overlapping assignments')
    if metrics['state'] == 'COMPLETE':
        inbox = material(folder, engine, attempt, 'diagnose')
        if not accept_review(directory, inbox, 'cause'):
            return dict(wait='cause', packet=inbox.name)
        report = read(directory/'cause.review.json')
        gate = base.diagnosis_gate(engine.policy['example'], metrics['diagnosis'],
                                   cause_verified=report['cause_verified'])
        if gate['permit_write']:
            action = 'inspect_source' if (directory/'write.json').exists() else 'write'
            proposal = engine.act(attempt, action, trusted)
            if proposal['subject']:
                inbox = material(folder, engine, attempt, 'write')
                if not accept_review(directory, inbox, 'source'):
                    return dict(wait='source', packet=inbox.name)
    return engine.act(attempt, 'finish', trusted)


def campaign(folder, *, live=False, trusted=False):
    receipt = verify_lock(folder, rerun=True)
    prior = instant(receipt['at'])
    rows = []
    expected = {arm: set() for arm in ARMS}
    reviewed = set()
    for task, arm in ORDER:
        engine = Arm(folder, arm, task, receipt)
        for n in (1, 2):
            directory = engine.folder/f'{task}-{n}'
            expected[arm].add(directory.name)
            if (directory/'decision.json').is_file():
                decision = engine.act(n, 'replay', trusted)
            else:
                require(live, 'incomplete trial')
                for key in ARMS:
                    require({d.name for d in (folder/key).iterdir() if d.is_dir()} <= expected[key],
                            'out of order assignments')
                decision = run_one(folder, engine, n, trusted=trusted, prior=prior)
                if 'wait' in decision:
                    return decision
            first = read(directory/'diagnose.json')
            require(instant(first['call']['started']) >= prior, 'overlapping assignments')
            prior = instant(decision['closed'])
            if 'cause_review' in decision:
                check_cause(read(directory/'cause.review.json'))
            reviewed.update(audit_review(folder, engine, n, decision))
            rows.append(dict(arm=arm, **decision))
            if decision['next'] != 'RETRY':
                break
        if (task, arm) == ORDER[3]:
            checkpoint = dict(phase='comparison', attempts=len(rows), decisions=digest(rows),
                              closed=rows[-1]['closed'])
            if live and not (folder/'comparison.json').exists():
                require(not any((folder/a/f'{TASKS[-1]}-{i}').exists()
                                for a in ARMS for i in (1, 2)), 'missing seal after validation started')
                dump(folder/'comparison.json', checkpoint)
            require(read(folder/'comparison.json') == checkpoint, 'comparison not sealed')
    for key in ARMS:
        require({d.name for d in (folder/key).iterdir() if d.is_dir()} == expected[key],
                'unexpected attempt')
    if (folder/'blind').exists() or reviewed:
        require({p.name for p in (folder/'blind').iterdir()} == reviewed, 'unexpected review packet')
    summary = dict(scope_id=receipt['scope_id'], attempts=rows)
    if live:
        dump(folder/'summary.json', summary)
    require(read(folder/'summary.json') == summary, 'summary mismatch')
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['preview','lock','advance','replay'])
    parser.add_argument('folder', nargs='?', type=Path)
    parser.add_argument('--scope-id')
    parser.add_argument('--reply')
    parser.add_argument('--trusted-code', action='store_true')
    args = parser.parse_args()
    if args.action == 'preview':
        data = preview()
        print(json.dumps(dict(scope_id=digest(data), scope=data), indent=2))
    elif args.action == 'lock':
        lock(args.folder, args.reply, args.scope_id)
    else:
        if args.action == 'advance':
            with exclusive(args.folder):
                result = campaign(args.folder, live=True, trusted=args.trusted_code)
        else:
            result = campaign(args.folder, trusted=args.trusted_code)
        if 'wait' in result:
            print(json.dumps(result))
        else:
            print('Closed', len(result['attempts']), 'attempts', digest(result))


if __name__ == '__main__':
    main()
