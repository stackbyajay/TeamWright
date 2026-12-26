"""Paired public-execution experiment. Generation never executes generated code."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from aura import providers
from aura.change import compare_sources
from aura.diagnosis import DIAGNOSIS, diagnosis_request, implementation_request
from aura.dialogue import exclusive, read, timestamp
from aura.engineering import digest, integrate, require
from aura.intake import prepare
from aura.manager import dump
from aura.repair import assess_trace, observe
from tools.ollama_pair import inventory, timed_call
from tools.repair_sensor import note, upstream
from tools.score_pair import check_usage, elapsed
from tools.trace_trial import MODELS, request as single_request

PROJECT = ROOT / 'examples/packetizer'
EVIDENCE = ROOT / 'evidence/packetizer'
MODEL = 'qwen2.5-coder:7b'
RUNTIME = {'version': '0.40.26'}
MODULE = 'pcm_packets.py'
SECONDS, TOKENS, EXPLANATION = 900, 1024, 256
ORDER = ('control', 'measured')
STAGES = {'control': ('combined',), 'measured': ('diagnose', 'write')}
AGREE = ('yes',)


def current():
    plan, report = prepare(PROJECT)
    require(report['status'] == 'AWAITING_CONFIRMATION' and not report['questions'],
            'incomplete assignment')
    job = plan['jobs']['packets']
    ref = {MODULE: (EVIDENCE/'reference'/MODULE).read_text()}
    return plan, report, job, ref


def controls():
    plan, report, job, ref = current()
    results = {name: integrate(plan['jobs'], {'packets': code}, plan['final'])
               for name, code in [('baseline', job['files']), ('reference', ref)]}
    for suite, good in results['reference']['suites'].items():
        bad = results['baseline']['suites'][suite]
        require(good['status'] == 'PASS' and bad['status'] == 'FAIL'
                and bad['ids'] == good['ids'] and len(set(good['ids'])) == good['ran'] > 0
                and not any(r[k] for r in [good, bad] for k in
                            ('errors', 'skipped', 'unexpected', 'expected', 'subtests')),
                'need a working oracle and a reproducible assertion failure per suite')
    # Logs include wall times and temporary paths. Freeze the structured inventories.
    for run in results.values():
        for suite in run['suites'].values():
            suite.pop('log', None)
    old = results['baseline']['suites']['packets/public']
    evidence = observe(job, dict(files=job['files'], public=old))
    return results, dict(example=evidence, failing=sorted(old['failed_ids']))


def request(stage, job, public, diagnosis=None, used=0):
    rules = '\n'.join(line for line in upstream('tdd/SKILL.md').read_text().splitlines()
                      if line.startswith(('1. **', '- Do not ')))
    if stage == 'combined':
        profile, body = single_request('7b', job, job['files'], public)
        profile['max_tokens'] = body['options']['num_predict'] = TOKENS
        # The PCM baseline is newly authored. There was no previous repair attempt.
        system = body['messages'][0]
        system['content'] = system['content'].replace(
            'The previous edit changed no executable logic and failed. ', '')
    else:
        require(stage in ('diagnose', 'write'), 'unknown stage')
        profile = dict(kind='ollama', model=MODEL,
                       max_tokens=EXPLANATION if stage == 'diagnose' else TOKENS-used)
        if stage == 'diagnose':
            body = diagnosis_request(profile, job, public['example'], rules)
        else:
            require(type(used) is int and 0 < used <= EXPLANATION, 'invalid diagnosis usage')
            body = implementation_request(profile, job, public['example'], diagnosis, rules)
    body['options'].update(num_thread=4, num_ctx=8192)
    require(body['model'] == MODEL and body['options']['num_predict'] == profile['max_tokens'],
            'wrong model or limits')
    return profile, body


def scope(records, public):
    _, report, job, ref = current()
    bodies = {key: digest(request(key, job, public)[1]) for key in ('combined', 'diagnose')}
    # Bind the second template before the explanation and token usage are known.
    bodies['write'] = digest(request('write', job, public, {'strategy': 'STRATEGY'}, 1)[1])
    return dict(plan=report, public=public, controls=digest(records), reference=digest(ref),
                prompts=bodies, order=list(ORDER), model=MODEL, manifest=MODELS['7b'],
                runtime=RUNTIME, seconds_per_arm=SECONDS, tokens_per_arm=TOKENS,
                diagnosis_cap=EXPLANATION, stages=STAGES)


def preview():
    records, public = controls()
    proposal = scope(records, public)
    return dict(scope_id=digest(proposal), scope=proposal)


def lock(folder, expected, reply):
    require(reply.strip().casefold() in AGREE, 'affirmative decision required')
    records, public = controls()
    proposal = scope(records, public)
    require(digest(proposal) == expected, 'changed proposal')
    folder.mkdir(parents=True, exist_ok=False)
    dump(folder/'controls.json', records)
    dump(folder/'approval.json', dict(scope_id=expected, scope=proposal, reply=reply,
                                     source='operator', at=timestamp()))
    shutil.copyfile(upstream('show-me-your-work/references/decision-log-template.tsv'),
                    folder/'decisions.tsv')
    note(folder, 'comparison', 'Lock', 'Owner decision on the PCM scope', 'approval.json', 'ACCEPTED')


def instant(raw):
    value = datetime.fromisoformat(raw)
    require(value.utcoffset() is not None and value <= datetime.now(timezone.utc), 'invalid timestamp')
    return value


def check_lock(folder, *, rerun=False):
    record = read(folder/'approval.json')
    require(record['source'] == 'operator' and record['reply'].strip().casefold() in AGREE,
            'missing operator decision')
    instant(record['at'])
    controls_saved = read(folder/'controls.json')
    actual = scope(controls_saved, record['scope']['public'])
    require(digest(actual) == digest(record['scope']) == record['scope_id'], 'assignment drift')
    if rerun:
        require(preview()['scope_id'] == record['scope_id'], 'controls or measured failure changed')
    return record


def parse(stage, row, profile, body, prior, finish, public, *, job=None):
    require(row['name'] == stage and digest(row['request']) == digest(body), 'wrong stage or prompt')
    started = instant(row['started'])
    duration = elapsed(row['elapsed'])
    require(prior <= started <= finish and abs(duration-(finish-started).total_seconds()) <= .02,
            'unreliable local time')
    status = row['state']
    result = dict(stage=stage, state=status, seconds=duration)
    if status != 'RECEIVED':
        require(status in ('TIMEOUT', 'REQUEST_FAILED', 'NOT_STARTED') and
                (status == 'TIMEOUT' or 'response' not in row), 'invalid incomplete request')
        return result, None
    require(0 < duration <= SECONDS, 'duration outside budget')
    try:
        response = row.get('response')
        require(isinstance(response, dict), 'expected response object')
        check_usage(response, profile, duration, SECONDS)
        at = instant(response['created_at'])
        require(started.timestamp()-.02 <= at.timestamp() <= started.timestamp()+duration+.02
                and at <= finish, 'response outside request')
    except (KeyError, ValueError, TypeError, OverflowError) as exc:
        return dict(result, state='INVALID_RECEIPT', reason=str(exc)), None
    result.update(tokens=response['eval_count'], prompt_tokens=response['prompt_eval_count'])
    try:
        require(response.get('done_reason') == 'stop', 'incomplete output')
        answer = providers._decode(providers._content(response, 'ollama'))
        fields = set(body['format']['required'])
        if (stage != 'write' and type(answer) is dict and
                all(isinstance(answer.get(key), str) and answer[key].strip() for key in DIAGNOSIS)):
            result['diagnosis'] = {k: answer[k] for k in DIAGNOSIS}
        # A patch may carry an empty explanation. Review it after measuring the source.
        require(type(answer) is dict and answer.keys() == fields and
                all(isinstance(v, str) and (v.strip() or (stage == 'patch' and k == 'cause'))
                    for k, v in answer.items()), 'bad answer fields')
        if job is None:
            job = current()[2]
        if 'source' in fields:
            filename, = job['files']
            files = {filename: answer['source']}
            require(compare_sources(job['files'], files)['kind'] != 'INVALID',
                    'invalid Python submission')
        if stage == 'diagnose':
            # The handoff admits only a short strategy, never the old chat.
            request('write', job, public,
                    answer, result['tokens'])
    except (ValueError, TypeError, RecursionError) as exc:
        return dict(result, state='INVALID_PROPOSAL', reason=str(exc)), None
    return dict(result, state='COMPLETE'), answer


def evaluate_arm(record, approval, arm, prior):
    """Reconstruct both prompts, including the exact strategy handed off by the model."""
    require(record['arm'] == arm and record['approval'] == digest(approval)
            and record['runtime'] == RUNTIME and record['manifest'] == MODELS['7b'],
            'wrong experiment, model or version')
    public = approval['scope']['public']
    job = current()[2]
    rows = record['rows']
    phases = STAGES[arm]
    started = instant(record['started'])
    end = instant(record['finished'])
    require(prior <= started <= end and 1 <= len(rows) <= len(phases), 'invalid request order')
    used, calls, diagnosis, files = 0, [], None, {}
    prior = started
    for stage, item in zip(phases, rows):
        require(not calls or calls[-1]['state'] == 'COMPLETE', 'continued after failed diagnosis')
        profile, body = request(stage, job, public, diagnosis, used)
        finish = instant(item['at'])
        result, answer = parse(stage, item['call'], profile, body, prior, finish, public)
        require(finish <= end, 'call outside assignment')
        prior = finish
        diagnosis = result.pop('diagnosis', diagnosis)
        calls.append(result)
        used += result.get('tokens', 0)
        if answer is not None and 'source' in answer:
            files[MODULE] = answer['source']
    state = calls[-1]['state']
    total = elapsed(record['seconds'])
    require(prior == end and abs(total-(end-started).total_seconds()) <= .02
            and sum(item['seconds'] for item in calls) <= total+.001,
            'invalid elapsed time')
    require(state in ('TIMEOUT', 'NOT_STARTED') or total <= SECONDS,
            'time budget exceeded')
    require(state != 'NOT_STARTED' or (total >= SECONDS and calls[-1]['seconds'] == 0),
            'premature missing request')
    require(state != 'TIMEOUT' or total >= SECONDS-.02, 'premature timeout')
    require(state != 'COMPLETE' or len(rows) == len(phases), 'missing implementation')
    require(used <= TOKENS, 'output budget exceeded')
    summary = dict(state=state, receipt=digest(record), calls=calls, elapsed=total, diagnosis=diagnosis,
                   trace=assess_trace(public['example'], diagnosis),
                   source=digest(files) if files else None)
    return summary, files


def load_arm(folder, approval, arm, prior):
    record = read(folder/(arm+'.json'))
    require(read(folder/(arm+'.seal.json')) == {'receipt': digest(record)}, 'receipt changed')
    summary, files = evaluate_arm(record, approval, arm, prior)
    return summary, files, instant(record['finished'])


def generate(folder, arm):
    require(arm in ORDER, 'unknown arm')
    with exclusive(folder):
        approval = check_lock(folder, rerun=True)
        prior = instant(approval['at'])
        if arm == 'measured':
            _, _, prior = load_arm(folder, approval, 'control', prior)
        require(not any((folder/(arm+ext)).exists() for ext in ('.started', '.json', '.seal.json')),
                'assignment already reserved')
        version = inventory('/api/version')
        tags = [m['digest'] for m in inventory('/api/tags')['models'] if m['name'] == MODEL]
        require(version == RUNTIME and tags == [MODELS['7b']] and not inventory('/api/ps')['models'],
                'expected the pinned, unloaded local model')
        public = approval['scope']['public']
        job = current()[2]
        (folder/(arm+'.started')).touch(exist_ok=False)
        started, then = timestamp(), time.monotonic()
        rows, answer, used = [], None, 0
        for stage in STAGES[arm]:
            profile, body = request(stage, job, public, answer, used)
            print(arm, stage, 'reserved', flush=True)
            row = timed_call(profile, body, stage, then+SECONDS)
            seconds, at = time.monotonic()-then, timestamp()
            rows.append(dict(call=row, at=at))
            dump(folder/(stage+'.raw.json'), rows[-1])
            print(stage, row['state'], round(row['elapsed'], 2),
                  row['response'].get('eval_count') if isinstance(row.get('response'), dict) else None,
                  flush=True)
            result, answer = parse(stage, row, profile, body, prior, instant(at), public)
            if answer is None:
                break
            used += result['tokens']
        record = dict(arm=arm, approval=digest(approval), runtime=version, manifest=tags[0],
                      started=started, rows=rows, seconds=seconds, finished=at)
        dump(folder/(arm+'.json'), record)
        summary, _ = evaluate_arm(record, approval, arm, prior)
        dump(folder/(arm+'.seal.json'), dict(receipt=digest(record)))
        note(folder, arm, 'Local trial', 'One reserved arm', arm+'.json', summary['state'])


def collect(folder):
    approval = check_lock(folder)
    prior = instant(approval['at'])
    profiles, files = {}, {}
    for arm in ORDER:
        profiles[arm], files[arm], prior = load_arm(folder, approval, arm, prior)
    return dict(approval=digest(approval), profiles=profiles, files=files)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    actions = cli.add_subparsers(dest='action', required=True)
    for command in ('preview', 'lock', 'generate', 'inspect'):
        part = actions.add_parser(command)
        if command != 'preview':
            part.add_argument('folder', type=Path)
        if command == 'lock':
            part.add_argument('--scope-id', required=True)
            part.add_argument('--reply', required=True)
        if command == 'generate':
            part.add_argument('arm', choices=ORDER)
    args = cli.parse_args()
    if args.action == 'preview':
        print(json.dumps(preview(), indent=2))
    elif args.action == 'lock':
        lock(args.folder, args.scope_id, args.reply)
    elif args.action == 'generate':
        generate(args.folder, args.arm)
    else:
        record = collect(args.folder)
        print(json.dumps(dict(handle=digest(record), **record), indent=2))


if __name__ == '__main__':
    main()
