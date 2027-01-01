"""Offline end-to-end manager exercise using the inspected stereo PCM fixture.

Run python3 -I -B tools/check_coaching.py from the source tree. The manager and
engineers use fixed local adapters or reviewed submissions. Only inspected sources
and the known Boolean-limits mutant from check_delegation42.py are executed.
"""
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory


if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import check_delegation42 as pcm


require = pcm.require
cli = pcm.cli
QUESTION = 'How will you handle retransmitted stereo frames in the clipping count?'
ANSWER = 'Count both channels on every observed row, including retransmissions.'
GUIDE = 'Include repeated frames in the observed sample count.'
GUIDE_STEPS = ['Inspect both channels of every received frame in order.',
               'Count each sample at either signed endpoint, including repeated rows.']
CORRECTION = 'Repair the strict validation of both limits before grading the capture.'
FIX_STEPS = ['Check each limit for an exact built-in integer type before comparing its value.',
             'Reject negative limits and return the two valid limits in their original order.']
LIMITS_REVIEW = 'Inspect the repaired limit checks before independent verification.'
LIMITS_GUIDE = 'Validate the pair before returning either limit.'
LIMITS_STEPS = ['Collect max_clips and max_missing without coercing either value.',
                'Reject any value outside the exact non-negative integer domain.']


def directive(action, message, steps=()):
    return dict(action=action, message=message, steps=[dict(do=s, check=1) for s in steps])


def manager(packet, profile):
    """A scripted decision depends on what the manager was actually told."""
    require(packet['ticket'] == 'planning-only' and packet['files'] == {'plan.json': '{}'}
            and not packet['public_tests'], 'unexpected code or ticket in manager input')
    context = json.loads(packet['brief'])
    require(not any(s in packet['brief'] for s in
                    ('test_reject_bools', 'test_stale_rows', 'test_retransmissions', 'test_channels',
                     'test_accepted', 'def limits(', 'def clips(', '"ticket"')), 'test or source leaked')
    task = context['task']
    contract, = [item for item in json.loads((pcm.PROJECT/'design.json').read_bytes())['contracts']
                 if item['module'] == pcm.MODULES[task]]
    require(context['checks'] == [contract['check']] and context['engineer'] == 'engineer-' + task,
            'manager received the wrong contract')
    actions = context['allowed_actions']
    if 'assess' in actions:
        require(actions == ['assess'] and context['stage'] == 'PICKED_UP'
                and context['progress']['artifact_stage'] == 'AWAITING_INSPECTION',
                'assessment missed the pending proposal')
    if task == 'c' and 'ask' in actions:
        decision = directive('ask', QUESTION)
    elif task == 'c' and 'guide' in actions:
        require(context['answer'] == ANSWER and context['question'] == QUESTION,
                'assigned engineer reply did not reach the manager')
        decision = directive('guide', GUIDE, GUIDE_STEPS)
    elif task == 'c' and 'assess' in actions:
        decision = directive('assess', 'Inspect the proposed stereo endpoint comparisons before review.')
    elif task == 'b' and 'correct' in actions:
        require(actions == ['correct'] and context['stage'] == 'BLOCKED'
                and context['progress']['outcome'] == 'FAIL'
                and context['progress']['public_result'] == 'PASS',
                'missing public evidence of the failed limits task')
        require(ANSWER not in packet['brief'], 'another engineer’s answer reached the wrong team')
        decision = directive('correct', CORRECTION, FIX_STEPS)
    elif task == 'b' and 'assess' in actions:
        decision = directive('assess', LIMITS_REVIEW)
    elif task == 'b' and 'guide' in actions:
        decision = directive('guide', LIMITS_GUIDE, LIMITS_STEPS)
    else:
        raise RuntimeError('unexpected manager request')
    return dict(ticket=packet['ticket'], files={'plan.json': json.dumps(decision)})


def clipping(packet, profile):
    """Require both steps in the worker request before returning the fixed reference."""
    require(all(s in packet['brief'] for s in (GUIDE, *GUIDE_STEPS)),
            'validated manager advice did not reach the scoped worker')
    return pcm.clip_reference(packet, profile)


def limits(packet, profile):
    """The new engineer must actually see the approved correction before replying."""
    module = 'capture_limits.py'
    require(list(packet['files']) == [module] and
            all(s in packet['brief'] for s in (CORRECTION, *FIX_STEPS, LIMITS_GUIDE, *LIMITS_STEPS)),
            'missing scoped advice for limits engineer')
    return dict(ticket=packet['ticket'], files={module: (pcm.PROJECT/'reference'/module).read_text()})


def local_config(run):
    config = run/'study.toml'
    config.write_text(''.join(
        f'[profiles.{name}]\nkind="custom"\nmodel="scripted-{name}"\n'
        f'adapter="check_coaching:{callback}"\ntimeout=20\n'
        for name, callback in [('lead', 'manager'), ('clips', 'clipping'), ('limits', 'limits')]))
    return config


def coach(run, lead, task, expected):
    result = cli('coach', run, lead, task, '--profile', 'lead', '--config', run/'study.toml')
    require(result['manager'] == lead and result['task'] == task and result['ref']
            and result['decision'] == expected, 'unexpected decision or attribution')
    return result['ref']


def verify_repair(run):
    config = local_config(run)
    guide = coach(run, 'engineering-1', 'b', directive('guide', LIMITS_GUIDE, LIMITS_STEPS))
    result = cli('propose', run, 'b', '--profile', 'limits', '--config', config)
    require(result['status'] == 'AWAITING_INSPECTION' and not result['executed']
            and result['guide_ref'] == guide and result['packet'] != result['guided_packet'],
            'corrected worker bypassed inspection')
    assessment = coach(run, 'engineering-1', 'b', directive('assess', LIMITS_REVIEW))
    module = 'capture_limits.py'
    files = {module: (pcm.PROJECT/'reference'/module).read_text()}
    reply = run/'proposals/b-1.json'
    require(json.loads(reply.read_bytes())['files'] == files, 'unexpected proposed repair')
    handle = cli('submit', run, 'b', reply, '--worker', 'provider-b')['review_handle']
    inspection = cli('inspect', run, 'b')
    require(inspection['handle'] == handle and inspection['files'] == files, 'repair changed')
    check = cli('verify', run, 'b', handle, '--reviewer', 'quality', '--trusted-code')
    require(check['baseline']['status'] == 'FAIL' and check['reviewer'] == 'quality'
            and check['public']['status'] == check['private']['status'] == 'PASS',
            'limits repair failed independent validation')
    return assessment


def check_evidence(run, ref):
    """Damage only the temporary export, restore each file and check both refusals."""
    evidence = run/'evidence.json'
    receipt = run/'receipts/b-1.json'
    history = json.loads(evidence.read_bytes())['coaching']
    require(history['b']['assessment']['ref'] == ref, 'export lost the new manager assessment')
    for path in (evidence, receipt):
        original = path.read_bytes()
        changed = json.loads(original)
        if path == evidence:
            changed['coaching']['b']['assessment']['decision']['message'] = 'Altered assessment.'
        else:
            changed['guided_packet'] = changed['packet']
        try:
            path.write_text(json.dumps(changed))
            cli('audit', run, pcm.PROJECT, code=2)
        finally:
            path.write_bytes(original)
    require(cli('audit', run, pcm.PROJECT)['consistency'] == 'PASS', 'restored audit failed')


def exercise(run):
    from aura import dialogue
    from aura.queue import Queue

    cli('new', run, pcm.PROJECT, '--budget', '96')
    dialogue.respond(run, 'yes', fixture=True)
    config = local_config(run)
    pcm.work(run, 'a')
    cli('delegate', run, 'engineering-2')
    packet = run/'outbox/c-1.json'
    original = packet.read_bytes()
    cli('coach', run, 'engineering-1', 'c', '--profile', 'lead', '--config', config, code=2)
    question = coach(run, 'engineering-2', 'c', directive('ask', QUESTION))
    tasks = cli('status', run)['tasks']
    require(tasks['c']['coaching'] and tasks['c']['stage'] == 'AWAITING_ANSWER'
            and tasks['b']['stage'] == 'AWAITING_PICKUP', 'question stalled the wrong task')
    cli('pickup', run, 'c', '--builder', 'engineer-c', '--worker', 'fixture-c',
        '--ticket', json.loads(original)['ticket'], code=2)
    cli('answer', run, 'c', question, ANSWER, '--engineer', 'engineer-a', code=2)
    cli('answer', run, 'c', question, ANSWER, '--engineer', 'engineer-c')
    cli('answer', run, 'c', question, ANSWER, '--engineer', 'engineer-c', code=2)
    guide = coach(run, 'engineering-2', 'c', directive('guide', GUIDE, GUIDE_STEPS))
    generated = cli('parallel', run, '--manager', 'engineering-2',
                    '--profile', 'clips', '--config', config)
    require(generated['outcomes'] == {'c': 'AWAITING_INSPECTION'} and not generated['executed']
            and not (run/'receipts/b-1.json').exists(), 'wrong worker or premature execution')
    review = coach(run, 'engineering-2', 'c', directive(
        'assess', 'Inspect the proposed stereo endpoint comparisons before review.'))
    require(packet.read_bytes() == original and GUIDE not in original.decode(),
            'manager changed the original ticket')
    status = cli('status', run)
    require(status['tasks']['c']['stage'] == 'AWAITING_INSPECTION'
            and status['progress']['verified'] == 1, 'manager advanced an unreviewed candidate')

    # The fixed mutant passes public checks but fails independent verification.
    pcm.work(run, 'b', mutant=True)
    cli('delegate', run, 'engineering-2')
    pcm.work(run, 'c')
    pcm.work(run, 'd')
    pcm.expect_packets(run, 'abcd')
    status = cli('status', run)
    require(status['state'] == 'BLOCKED' and status['progress']['verified'] == 3
            and all(status['tasks'][k]['blocked_by'] == ['b'] for k in 'ef'),
            'faulty limits failed to isolate the affected branch')
    cli('export', run, code=2)
    fix = coach(run, 'engineering-1', 'b', directive('correct', CORRECTION, FIX_STEPS))
    require(len({question, guide, review, fix}) == 4, 'decision reference reused')
    parent = Queue(run/'run.db').snapshot()
    require(parent['state'] == 'BLOCKED' and parent['tasks']['b']['attempt'] == 1,
            'advice reopened a spent ticket')
    pickup, = [e for e in parent['events'] if e['action'] == 'PICKUP' and e['task'] == 'c']
    require(pickup['guide_ref'] == guide, 'pickup lost the manager directive')

    target = run.parent/'revised'
    cli('replan', run, target, '--correction', guide, code=2)
    offer = cli('replan', run, target, '--correction', fix)
    require(offer['status'] == 'AWAITING_CONFIRMATION' and offer['revision']['correction']['ref'] == fix
            and offer['revision']['parent_mission'] == parent['id'], 'new proposal lost the correction')
    require(not any((target/k).exists() for k in ('requirements.json', 'run.db', 'outbox')),
            'corrective draft dispatched without owner approval')
    dialogue.respond(target, 'yes', fixture=True)
    pcm.expect_packets(target, 'ab')
    expected = {k:v for k,v in directive('correct', CORRECTION, FIX_STEPS).items() if k != 'action'}
    context = json.loads(dialogue.read(target/'outbox/b-1.json')['brief'].split('\n', 2)[1])
    require(context['assignment']['advisory_correction'] == expected, 'incorrect corrective advice')
    pcm.work(target, 'a')
    cli('delegate', target, 'engineering-2')
    pcm.scoped_worker(target)
    reassessment = verify_repair(target)
    cli('delegate', target, 'engineering-2')
    pcm.work(target, 'c')
    pcm.work(target, 'd')
    rerun = pcm.finish_success(target)
    check_evidence(target, reassessment)
    rerun['decisions'] = ['guide', 'assess']
    for task in 'abcdef':
        before = run/'outbox'/f'{task}-1.json'
        after = dialogue.read(target/'outbox'/f'{task}-1.json')
        require(all((part in after['brief']) == (task == 'b') for part in (CORRECTION, *FIX_STEPS))
                and GUIDE not in after['brief'] and LIMITS_GUIDE not in after['brief'],
                'advice crossed owners or missions')
        if before.exists():
            require(dialogue.read(before)['ticket'] != after['ticket'], 'old ticket reused')
    require(Queue(run/'run.db').snapshot() == parent, 'correction changed the parent mission')
    return dict(result='PASS', mode='offline_scripted_workers', live_model='NOT_TESTED',
                consent='demo_replay', fixture=pcm.FIXTURE,
                clarification=dict(task='c', wrong_engineer='REFUSED', repeated_answer='REFUSED',
                                   early_pickup='REFUSED', worker_received_steps=True,
                                   original_packet_preserved=True),
                parent=dict(state=parent['state'], failed='b', verified=list('acd'),
                            decisions=['ask', 'guide', 'assess', 'correct'],
                            withheld=list('ef'), public='PASS', independent='FAIL', export='REFUSED'),
                correction=dict(task='b', fresh_consent_required=True, original_preserved=True,
                                worker_received_steps=True, reassessed=True),
                audit=dict(altered_assessment='REFUSED', altered_receipt='REFUSED'),
                rerun=rerun)


def main():
    paths = sorted(p for p in pcm.PROJECT.rglob('*') if p.is_file() and '__pycache__' not in p.parts)
    digest = sha256(b''.join(str(p.relative_to(pcm.PROJECT)).encode() + b'\0' + p.read_bytes() + b'\0'
                             for p in paths)).hexdigest()
    require(digest == pcm.FIXTURE, 'inspect changed teaching sources before execution')
    with TemporaryDirectory() as folder:
        print(json.dumps(exercise(Path(folder)/'initial')))


if __name__ == '__main__':
    main()
