"""Offline preview and rehearsal of the LARK transfer. No live execution path."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

from . import onboarding, providers, readiness, transfer, transfer_checks as checks
from .engineering import digest, require
from .envelopes import decode_object

# Select only the independently reviewed record in the archived 0.5.1 run.
LOCK = '4cea3c56b611a763ef42d06d3de583b9e22621c24e929a83d57ea31f4c54cb15'
ROWS = '419fb22debc78189e7bdd3dab387a5d631b3d5f0c0e562d50b83ca5687510f67'
URL = 'https://generativelanguage.googleapis.com/v1beta/openai/chat/completions'
FIXTURE = 'fixture-only'


def _read(path):
    with path.open('rb') as fp:
        raw = fp.read(1_048_577)
    require(len(raw) <= 1_048_576, 'oversize pilot evidence')
    return providers._decode(raw)


def _baseline(folder):
    receipt = _read(folder/'receipt.json')
    require(receipt['lock'] == LOCK and receipt['rows'] == ROWS, 'unexpected transfer')
    result = transfer.verify(folder)
    require(result == receipt['summary'] and result['source_induction'] is True
            and result['handoff'] == 'PASS', 'no reviewed handoff')
    record = _read(folder/'record.json')
    return checks.handoff(transfer._raw(record))


def _profile(model, seconds):
    config = dict(kind='openai', endpoint=URL, key_env='GEMINI_API_KEY', model=model,
                  response_models=[model], timeout=seconds, max_tokens=readiness.OUTPUT,
                  token_field='max_tokens')
    providers.validate(config)
    return config


def _plan(handoff, model):
    facts = [checks.ADMIN, handoff]
    exam = dict(knowledge=facts, questions=[onboarding._prompt(q) for q in checks.HANDOFF_EXAM])
    calls = []
    for name, seconds in [('control', 300), ('recall', 120), ('apply', 300)]:
        if name == 'recall':
            system, user = onboarding._INSTRUCTIONS, json.dumps(exam)
        else:
            supplied = facts[:1] if name == 'control' else facts
            system = transfer.SYSTEM
            user = 'Project facts\n' + '\n'.join(supplied) + '\n\n' + checks.APPLICATION
        # Reuse the hosted encoder, without reading credentials or making a request.
        profile = _profile(model or FIXTURE, seconds)
        body = providers._decode(providers._chat_payload(profile, system, user, 'json'))
        body.update(model=model, temperature=0, response_format={'type': 'json_object'})
        calls.append(dict(task=name, seconds=seconds, body=body))
    return dict(version='lark-preflight-1', source_lock=LOCK, source_rows=ROWS,
                target=URL, attempts_per_task=1, independent_sessions=True,
                application_requires='correct recall',
                planned_input_per_task=readiness.INPUT, calls=calls)


def preview(folder, evidence, *, now=None):
    gate = readiness.assess(evidence, now=now)
    model = gate['model'] if not gate['issues'] else None
    plan = _plan(_baseline(folder), model)
    return dict(readiness=gate, plan=plan, plan_id=digest(plan), evidence_id=digest(evidence),
                authority_granted=False, provider_calls=0, qualifications_granted=0)


def _answer(call, model, row):
    require(type(row) is dict and row.keys() == {'request', 'seconds', 'reply'}
            and row['request'] == digest(call), 'missing or changed request')
    elapsed = row['seconds']
    require(type(elapsed) in (float, int) and 0 < elapsed < call['seconds'], 'invalid elapsed time')
    reply = row['reply']
    require(type(reply) is dict and reply.keys() == {'model', 'choices', 'usage'},
            'expected a normalised offline reply')
    profile = _profile(model, call['seconds'])
    providers._reported_model(reply, profile, None)
    content = providers._content(reply, 'openai')
    choice = reply['choices'][0]
    require(choice.keys() == {'message', 'finish_reason'}
            and choice['message'].keys() == {'role', 'content'}, 'unexpected response field')
    usage = reply.get('usage')
    require(type(usage) is dict and usage.keys() == {
        'prompt_tokens', 'completion_tokens', 'total_tokens'}, 'need inclusive token counts')
    i, o, total = (usage[key] for key in ('prompt_tokens', 'completion_tokens', 'total_tokens'))
    require(all(type(n) is int for n in (i, o, total)) and total == i + o
            and 0 < i <= readiness.INPUT and 0 < o <= readiness.OUTPUT, 'invalid token usage')
    require(0 < len(content.encode('utf-8')) <= 4096, 'invalid response length')
    return content, i, o


def _recall(raw):
    try:
        exam = decode_object(raw, providers._decode)
    except ValueError:
        return False
    answers = exam.get('answers')
    return (exam.keys() == {'answers'} and type(answers) is list
            and len(answers) == len(checks.HANDOFF_EXAM)
            and all(type(a) is str and 0 < len(a) <= 128
                    and onboarding._normal(a) == onboarding._normal(q['answer'])
                    for a, q in zip(answers, checks.HANDOFF_EXAM)))


def rehearse(folder, transcript):
    """Compare a normalised fixture with a re-derived plan, never credit a worker."""
    plan = _plan(_baseline(folder), FIXTURE)
    require(type(transcript) is dict and transcript.keys() == {'plan_id', 'rows'}
            and transcript['plan_id'] == digest(plan) and type(transcript['rows']) is list
            and 2 <= len(transcript['rows']) <= len(plan['calls']) == readiness.CALLS,
            'incomplete or unexpected rehearsal')
    results = [_answer(call, FIXTURE, row)
               for call, row in zip(plan['calls'], transcript['rows'])]
    abstained = checks.grade(results[0][0])['status'] == 'MISSING'
    remembered = _recall(results[1][0])
    require(len(results) == (3 if remembered else 2), 'wrong application count for recall result')
    comparison, application, points = 'BLOCKED', 'NOT_TESTED', None
    if remembered:
        application = checks.grade(results[2][0])['status']
        points = 10 if application == 'PASS' else 0
        comparison = 'INCONCLUSIVE' if not abstained else ('PASS' if points else 'FAIL')
    return dict(mode='OFFLINE_FIXTURE', comparison=comparison, abstained=abstained,
                recall=remembered, application=application, application_points=points,
                input_tokens=sum(r[1] for r in results), output_tokens=sum(r[2] for r in results),
                provider_calls=0, authority_granted=False, qualifications_granted=0)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(required=True, dest='command')
    show = sub.add_parser('preview')
    show.add_argument('archive', type=Path)
    show.add_argument('--readiness', type=Path)
    replay = sub.add_parser('rehearse')
    replay.add_argument('archive', type=Path)
    replay.add_argument('transcript', type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == 'preview':
            result = preview(args.archive, _read(args.readiness) if args.readiness else {})
            failed = bool(result['readiness']['issues'])
        else:
            result = rehearse(args.archive, _read(args.transcript))
            failed = result['comparison'] != 'PASS'
        print(json.dumps(result, indent=2, allow_nan=False))
        return int(failed)
    except (ValueError, TypeError, KeyError, AttributeError, OSError, IndexError,
            OverflowError, RecursionError, sqlite3.Error):
        print('HOLD. Cannot validate the archived transfer or pilot input.', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
