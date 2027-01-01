"""A two-attempt laboratory protocol. Each action stops at the next review boundary."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from aura.change import compare_sources
from aura.diagnosis import implementation_request
from aura.dialogue import exclusive, read, timestamp
from aura.engineering import digest, integrate, require
from aura.intake import prepare
from aura.manager import dump
from aura.repair import observe
from aura.verified import audit_cases, audit_suites, diagnosis_gate, route, verdict
from tools.diagnosis_trial import (MODEL, MODELS, RUNTIME, SECONDS, TOKENS, EXPLANATION,
                                   instant, parse, request)
from tools.ollama_pair import inventory, timed_call
from tools.repair_sensor import note, upstream
from tools.score_pair import score

TASKS = {'pcm': 'packetizer', 'framing': 'framing'}
QA = ROOT / 'evidence/verified-repair/qa'
PROTOCOL = dict(goal='Diagnose and repair the failed PCM submission and a new binary frame decoder.',
                model=MODEL, manifest=MODELS['7b'], runtime=RUNTIME, tokens_per_attempt=TOKENS,
                diagnosis_cap=EXPLANATION, seconds_per_attempt=SECONDS, max_attempts=2,
                staffing=dict(lead=1, local_engineer=1, independent_verifier=1), minutes=[20, 65],
                acceptance=['verified public diagnosis before writing', 'pass every test',
                            'zero regressions', 'independent code and linear complexity review',
                            'two adversarial reviews before handoff'],
                constraints=['local calls only', 'no manual candidate edits', 'no hidden hints',
                             'no paid calls or deployment', 'owner decides release'],
                questions=[])


def sha(data):
    return hashlib.sha256(data).hexdigest()


def assignment(task):
    project = TASKS[task]
    plan, report = prepare(ROOT/'examples'/project)
    require(report['status'] == 'AWAITING_CONFIRMATION' and not report['questions'], 'open decisions')
    key, = plan['jobs']
    job = plan['jobs'][key]
    name, = job['files']
    directory = ROOT/'evidence'/project
    if task == 'pcm':
        job['files'][name] = (directory/'trial/blind/maple'/name).read_text()
    oracle = {name: (directory/'reference'/name).read_text()}
    return plan, key, job, oracle


def prompt(stage, job, example, attempt, answer=None, used=0, previous=None):
    profile, body = request(stage, job, dict(example=example), answer, used)
    system, user = body['messages']
    if stage == 'diagnose':
        system['content'] += (' Identify the exact condition or state update in the supplied code '
                              'and explain why it produces this specific observation. '
                              'Copy exception names without parentheses. Keep strategy in plain English.')
    else:
        system['content'] += (' Before returning the module, check each contract sentence against '
                              'your code. Check exact types, boundary cases and total copying cost '
                              'for many small chunks and one large chunk. Use linear work.')
    if attempt == 2:
        system['content'] += (' The previous attempt did not qualify. Independently recheck the '
                              'original failure and all contract requirements. Avoid repeating mistakes.')
        if stage == 'diagnose' and previous:
            user['content'] += '\nEarlier unaccepted proposal for comparison only\n' + previous
    return profile, body


def cases(controls):
    return {suite: {key: ('ERROR' if key in row['error_ids'] else 'FAIL' if key in row['failed_ids']
                          else 'PASS') for key in row['ids']} for suite, row in controls.items()}


# Preserve the pre-dispatch fixtures at ab2509b, including the intake descriptions.
INTAKE = {'pcm': 'd4adf523d2e33f1464a78b1cb7a69fec2f808021e7b92854218c6af1822390a5',
          'framing': '0f250a45e592c804f1180e0652727ed77828260429f053655a012ab3a35675fb'}
FROZEN = 'b0d40b8ec1224cd4724f83a6660154bf956d31cc4eb522da93b099e4429c2179'
HARNESS = '1d27a1dd4fec9955519b6285fb4c12a679e1e51228d5dd090dbdbe0cf6617be2'


def fixtures(task):
    project = ROOT/'examples'/TASKS[task]
    meta = {f.name: sha(f.read_bytes()) for f in project.iterdir()
            if f.is_file() and f.suffix in ('.json', '.md')}
    require(sha((QA/'independent.py').read_bytes()) == HARNESS
            and sha((QA/'frozen.json').read_bytes()) == FROZEN
            and digest(meta) == INTAKE[task], 'changed intake or QA')
    pins = read(QA/'frozen.json')[task]
    require(all(sha((ROOT/path).read_bytes()) == expected for path, expected in pins['files'].items()),
            'fixture drift')
    actual = {f.relative_to(ROOT).as_posix() for f in project.rglob('*.py')}
    # The original packetizer base is never executed. Its measured submission replaces it.
    if task == 'pcm':
        actual.discard('examples/packetizer/base/pcm_packets.py')
    require(actual == {k for k in pins['files'] if k.startswith('examples/')}, 'extra fixture')
    return pins


def controls(task):
    pins = fixtures(task)
    return measure(task, assignment(task), pins, QA, HARNESS, FROZEN, prompt)


def measure(task, inputs, pins, qa_root, harness, frozen, build_prompt):
    plan, key, job, oracle = inputs
    rows = {}
    for label, files in [('starter', job['files']), ('reference', oracle)]:
        rows[label] = integrate(plan['jobs'], {key: files}, plan['final'])['suites']
        for row in rows[label].values():
            row.pop('log', None)
        qa = read(qa_root/f'{task}-{label}.json')
        audit_cases(qa, cases(rows['starter']))
        require(qa['task'] == task and qa['cases'] == cases(rows[label])
                and digest(qa['cases']) == pins[label] and qa['source_digest'] == digest(files)
                and qa['verifier_sha256'] == harness and qa['frozen_sha256'] == frozen
                and qa['source_sha256'] == sha(next(iter(files.values())).encode()),
                'independent controls differ')
    for label, good in rows['reference'].items():
        bad = rows['starter'][label]
        require(good['status'] == 'PASS' and bad['status'] in ('FAIL', 'PASS')
                and bad['ids'] == good['ids'] and len(set(good['ids'])) == good['ran'] > 0
                and all(r['runner_exit'] == 0 and not any(r[k] for k in
                    ('skipped', 'unexpected', 'expected', 'subtests')) for r in [bad, good]),
                'controls or inventory invalid')
    public = rows['starter'][key+'/public']
    example = observe(job, dict(files=job['files'], public=public))
    templates = {f'{n}-{s}': digest(build_prompt(s, job, example, n, {'strategy': 'PLAN'}, 1, 'PRIOR')[1])
                 for n in (1, 2) for s in ('diagnose', 'write')}
    return dict(example=example, controls=rows, templates=templates, source=digest(job['files']),
                reference=digest(oracle), contract=digest(job['brief']),
                verifier=harness, frozen=frozen)


def preview():
    return dict(protocol=PROTOCOL, tasks={k: controls(k) for k in TASKS})


def lock(folder, reply, expected):
    require(reply.strip().casefold() == 'yes', 'explicit confirmation required')
    proposal = preview()
    require(digest(proposal) == expected, 'changed scope')
    folder.mkdir(parents=True, exist_ok=False)
    dump(folder/'approval.json', dict(scope=proposal, scope_id=expected, reply=reply,
                                     source='operator', at=timestamp()))
    shutil.copyfile(upstream('show-me-your-work/references/decision-log-template.tsv'),
                    folder/'decisions.tsv')
    note(folder, 'v0.3.6', 'Lock', 'Owner confirmed both assignments', 'approval.json', 'ACCEPTED')


def approved(folder, task):
    record = read(folder/'approval.json')
    scope = record['scope']
    require(record['reply'].strip().casefold() == 'yes' and record['source'] == 'operator'
            and record['scope_id'] == digest(scope) and scope['protocol'] == PROTOCOL
            and set(scope['tasks']) == set(TASKS) and scope['tasks'][task] == controls(task),
            'scope, controls or measured public trace changed')
    instant(record['at'])
    return record


def receive(directory, stage, profile, body, prior, link, example, job, *, live, start=None, spent=0,
            pin=None, reservation=None):
    """Atomic reservations survive interruption. Never repeat a missing response."""
    model, manifest = pin or (MODEL, MODELS['7b'])
    require(profile['model'] == body['model'] == model, 'wrong request model')
    path = directory/(stage+'.json')
    flag = directory/(stage+'.reserved')
    if live:
        require(not any(directory.glob('*.py')) and not (directory/'source.review.json').exists()
                and not (directory/'independent.json').exists(), 'stale submission')
        if stage == 'diagnose':
            require(not directory.exists() or not any(directory.iterdir()), 'stale attempt')
        require(not any(directory.glob(stage+'.*')), 'already reserved')
        require(0 <= spent <= SECONDS, 'invalid time spent')
        resident = [(m.get('name'), m.get('digest')) for m in inventory('/api/ps')['models']]
        require(inventory('/api/version') == RUNTIME and
                [m['digest'] for m in inventory('/api/tags')['models'] if m['name'] == model]
                == [manifest] and resident in ([], [(model, manifest)]),
                'wrong local runtime')
        if reservation is not None:
            reservation.parent.mkdir(parents=True, exist_ok=True)
            reservation.touch(exist_ok=False)
        directory.mkdir(parents=True, exist_ok=True)
        flag.touch(exist_ok=False)
        remaining = SECONDS if start is None else SECONDS - (instant(timestamp())-start).total_seconds()
        print(directory.name, stage, 'reserved', flush=True)
        row = timed_call(profile, body, stage, time.monotonic()+min(remaining, SECONDS-spent))
        item = dict(call=row, at=timestamp(), parent=link, manifest=manifest, runtime=RUNTIME)
        dump(path, item)
        dump(directory/(stage+'.seal.json'), dict(receipt=digest(item)))
    item = read(path)
    require(flag.is_file() and read(directory/(stage+'.seal.json')) == dict(receipt=digest(item))
            and item['parent'] == link and item['runtime'] == RUNTIME
            and item['manifest'] == manifest, 'unbound receipt or missing reservation')
    end = instant(item['at'])
    response = item['call'].get('response')
    require(not isinstance(response, dict) or response.get('truncated', False) is False,
            'provider truncated the prompt')
    metrics, answer = parse(stage, item['call'], profile, body, prior, end, dict(example=example), job=job)
    started = instant(item['call']['started'])
    elapsed = (end - (start or started)).total_seconds()
    if metrics['state'] == 'NOT_STARTED':
        require(start is not None and elapsed >= SECONDS and metrics['seconds'] == 0,
                'unexplained missing request')
    elif metrics['state'] == 'TIMEOUT':
        require(elapsed >= SECONDS - .02 and metrics['seconds'] > 0, 'premature timeout')
    elif elapsed > SECONDS or spent + metrics['seconds'] > SECONDS:
        metrics['state'], answer = 'TIMEOUT', None
    return item, metrics, answer


def reviewed(directory, name, identity, since):
    review = read(directory/(name+'.review.json'))
    require(review['reviewer'] == 'independent-verifier' and review['subject'] == identity
            and review['rationale'].strip() and instant(review['at']) >= instant(since),
            'missing independent review of the exact submission')
    return review


def diagnose(folder, task, attempt, previous, *, live, engine=None):
    engine = engine or sys.modules[__name__]
    approval = engine.approved(folder, task)
    require(type(attempt) is int and attempt in (1, 2), 'attempt limit')
    directory = folder/f'{task}-{attempt}'
    job = engine.assignment(task)[2]
    example = approval['scope']['tasks'][task]['example']
    earlier = None
    if attempt == 1:
        require(previous is None, 'unexpected previous response')
        parent, prior = digest(approval), instant(approval['at'])
    else:
        require(previous['next'] == 'RETRY' and previous['task'] == task and previous['attempt'] == 1
                and previous['approval'] == digest(approval), 'retry not authorized')
        parent, prior = digest(previous), instant(previous['closed'])
        if 'source_sha256' in previous:
            earlier = (folder/f'{task}-1'/next(iter(job['files']))).read_bytes()
            require(sha(earlier) == previous['source_sha256'], 'modified prior proposal')
            earlier = earlier.decode()
    profile, body = engine.prompt('diagnose', job, example, attempt, previous=earlier)
    return receive(directory, 'diagnose', profile, body, prior, parent, example, job, live=live)


def implementation(directory, job, example, attempt, diagnosis, metrics, answer, review, *, live, engine=None):
    engine = engine or sys.modules[__name__]
    gate = diagnosis_gate(example, answer, cause_verified=review['cause_verified'])
    require(gate['permit_write'], 'diagnosis rejected')
    start = instant(diagnosis['call']['started'])
    profile, body = engine.prompt('write', job, example, attempt, answer, metrics['tokens'])
    write, data, proposed = receive(directory, 'write', profile, body, instant(review['at']),
                                    digest([diagnosis, review]), example, job, live=live, start=start,
                                    spent=metrics['seconds'])
    if proposed is not None:
        require(metrics['tokens'] + data['tokens'] <= TOKENS
                and metrics['seconds'] + data['seconds'] <= SECONDS, 'shared limit exceeded')
        source = proposed['source'].encode()
        path = directory/next(iter(job['files']))
        if live:
            with path.open('xb') as stream:
                stream.write(source)
        require(path.read_bytes() == source, 'proposal differs from the model output')
    return write, data, proposed


def check_qa(task, policy, qa, files, review):
    identity = sha(next(iter(files.values())).encode())
    require(qa['valid'] is True and qa['task'] == task and qa['source_sha256'] == identity
            and qa['source_digest'] == digest(files) and qa['verifier_sha256'] == policy['verifier']
            and qa['frozen_sha256'] == policy['frozen'] and instant(qa['utc']) >= instant(review['at']),
            'unrelated verification')
    audit_cases(qa, cases(policy['controls']['starter']))


def assess(directory, task, policy, write, proposed, *, trusted, engine=None):
    engine = engine or sys.modules[__name__]
    plan, _, job, _ = engine.assignment(task)
    name, = job['files']
    files = {name: proposed['source']}
    identity = sha(files[name].encode())
    review = reviewed(directory, 'source', identity, write['at'])
    result = dict(source_sha256=identity, source_review=digest(review), qualified=False)
    require(type(review['safe_to_run']) is bool, 'explicit source inspection required')
    if not review['safe_to_run']:
        return dict(result, state='REJECTED_BEFORE_EXECUTION')
    qa = read(directory/'independent.json')
    check_qa(task, policy, qa, files, review)
    require(trusted is True, 'review the archived sources before trusted execution')
    scored, raw = score(plan, files, policy['controls']['reference'])
    audit_suites(raw, policy['controls']['reference'], digest(files))
    require(scored['counts'] == qa['counts'] and scored['cases'] == cases(raw),
            'summary differs from execution')
    complexity_check = policy.get('complexity_field', 'linear')
    decision = verdict(cases(policy['controls']['starter']), scored['cases'], qa['cases'],
                       linear=review[complexity_check], correct=review['correct'])
    if complexity_check != 'linear':
        decision[complexity_check] = decision.pop('linear')
    change = compare_sources(job['files'], files)['kind']
    require(change == 'CHANGED' or not decision['qualified'], 'unchanged repair')
    return dict(result, **dict(decision, counts=scored['counts'], qa=digest(qa),
                               change=change, state='VERIFIED' if decision['qualified'] else 'REJECTED'))


def audit_artifacts(directory, job, result, replay):
    allowed = {'diagnose.'+ext for ext in ('json', 'reserved', 'seal.json')}
    if 'cause_review' in result:
        allowed.add('cause.review.json')
    if 'write' in result:
        allowed.update('write.'+ext for ext in ('json', 'reserved', 'seal.json'))
    if 'source_sha256' in result:
        allowed.update(job['files'])
        allowed.add('source.review.json')
    if 'qa' in result:
        allowed.add('independent.json')
    if replay:
        allowed.add('decision.json')
    require({f.name for f in directory.iterdir()} == allowed, 'inconsistent stage artifacts')


def step(folder, task, attempt, action, *, trusted=False, engine=None):
    """Replay every prerequisite. Actions never dispatch another stage implicitly."""
    engine = engine or sys.modules[__name__]
    require(type(attempt) is int and attempt in (1, 2), 'attempt limit')
    require(action in ('diagnose', 'write', 'finish', 'replay', 'inspect_diagnosis', 'inspect_source'), 'unknown action')
    directory = folder/f'{task}-{attempt}'
    if action != 'replay':
        require(not (directory/'decision.json').exists(), 'attempt already closed')
        require(attempt != 1 or not (folder/f'{task}-2').exists(), 'later attempt exists')
    previous = step(folder, task, 1, 'replay', trusted=trusted, engine=engine) if attempt == 2 else None
    item, metrics, answer = diagnose(folder, task, attempt, previous, live=action == 'diagnose', engine=engine)
    if attempt == 2 and answer is not None and 'source_sha256' in previous:
        # Reuse the original prose-only check against both sources before accepting the handoff.
        name, = engine.assignment(task)[2]['files']
        prior_files = {name: (folder/f'{task}-1'/name).read_bytes().decode()}
        public = read(folder/'approval.json')['scope']['tasks'][task]['example']
        try:
            implementation_request(dict(kind='ollama', model=MODEL, max_tokens=1),
                                   dict(engine.assignment(task)[2], files=prior_files),
                                   dict(public, source=digest(prior_files)), answer, '')
        except ValueError:
            metrics['state'], answer = 'INVALID_PROPOSAL', None
    if action in ('diagnose', 'inspect_diagnosis'):
        return dict(subject=digest(item), metrics=metrics)
    approval = read(folder/'approval.json')
    policy = approval['scope']['tasks'][task]
    example = policy['example']
    job = engine.assignment(task)[2]
    result = dict(task=task, attempt=attempt, approval=digest(approval), diagnosis=digest(item),
                  calls=[metrics], qualified=False, state='DIAGNOSIS_INCOMPLETE')
    last = item['at']
    allowed = False
    if answer is not None:
        review = reviewed(directory, 'cause', digest(item), item['at'])
        gate = diagnosis_gate(example, answer, cause_verified=review['cause_verified'])
        result.update(gate=gate, cause_review=digest(review), state='DIAGNOSIS_REJECTED')
        allowed, last = gate['permit_write'], review['at']
    if not allowed:
        require(action not in ('write', 'inspect_source') and not any(directory.glob('write.*'))
                and not any(directory.glob('*.py')) and not (directory/'independent.json').exists()
                and not (directory/'source.review.json').exists(), 'no authority to write')
    else:
        write, data, proposed = implementation(directory, job, example, attempt, item, metrics,
                                                answer, review, live=action == 'write', engine=engine)
        if action in ('write', 'inspect_source'):
            return dict(subject=sha(proposed['source'].encode()) if proposed else None, metrics=data)
        result['calls'].append(data)
        result.update(write=digest(write), state='IMPLEMENTATION_INCOMPLETE')
        last = write['at']
        if proposed is not None:
            result.update(assess(directory, task, policy, write, proposed, trusted=trusted, engine=engine))
            last = read(directory/('independent.json' if 'qa' in result else 'source.review.json'))[
                'utc' if 'qa' in result else 'at']
    audit_artifacts(directory, job, result, action == 'replay')
    result['next'] = route(attempt, result['qualified'])
    if attempt == 1 and result['next'] != 'RETRY':
        require(not (folder/f'{task}-2').exists(), 'extraneous retry')
    path = directory/'decision.json'
    if action == 'finish':
        require(not path.exists(), 'decision already recorded')
        result['closed'] = timestamp()
        dump(path, result)
        note(folder, directory.name, 'Close', result['state'], directory.name+'/decision.json', result['next'])
    saved = read(path)
    require(instant(saved['closed']) >= instant(last) and saved == dict(result, closed=saved['closed']),
            'decision differs from reconstructed evidence')
    return saved


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    actions = cli.add_subparsers(dest='action', required=True)
    actions.add_parser('preview')
    p = actions.add_parser('lock')
    p.add_argument('folder', type=Path)
    p.add_argument('--scope-id', required=True)
    p.add_argument('--reply', required=True)
    for name in ('diagnose', 'write', 'finish', 'replay'):
        p = actions.add_parser(name)
        p.add_argument('folder', type=Path)
        p.add_argument('task', choices=TASKS)
        p.add_argument('attempt', type=int, choices=(1, 2))
        p.add_argument('--trusted-code', action='store_true')
    args = cli.parse_args()
    if args.action == 'preview':
        scope = preview()
        print(json.dumps(dict(scope_id=digest(scope), scope=scope), indent=2))
    elif args.action == 'lock':
        lock(args.folder, args.reply, args.scope_id)
    elif args.action == 'replay':
        print(json.dumps(step(args.folder, args.task, args.attempt, args.action,
                              trusted=args.trusted_code), indent=2))
    else:
        with exclusive(args.folder):
            print(json.dumps(step(args.folder, args.task, args.attempt, args.action,
                                  trusted=args.trusted_code), indent=2))


if __name__ == '__main__':
    main()
