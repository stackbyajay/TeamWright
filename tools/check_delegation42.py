"""Exercise real local manager handoffs on reviewed PCM teaching sources.

Run with python3 -I -B tools/check_delegation42.py. Consent is simulated, the
workers are scripted and all code and checks are public in this checkout.
"""
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / 'tests/fixtures/delegation'
FIXTURE = 'e61eb68d9847ecfce9d366c7e9ce03ea639165ff79b7a3594e30b834011a4c67'
MODULES = dict(a='capture_frames', b='capture_limits', c='pcm_clipping',
               d='sequence_gaps', e='capture_grade', f='capture_report')
NEEDS = dict(a='', b='', c='a', d='a', e='bcd', f='cde')
TEAMS = {'engineering-1': 'ab', 'engineering-2': 'cd', 'engineering-3': 'ef'}


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def cli(command, run, *args, code=0):
    result = subprocess.run([sys.executable, '-B', '-m', 'aura', command, run, *args],
                            cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True,
                            timeout=180, text=True, env=dict(PATH=os.defpath, PYTHONNOUSERSITE='1',
                                                       PYTHONPATH=str(ROOT/'tools')))
    require(result.returncode == code, f'{command} exited {result.returncode}: {result.stderr[:300]}')
    if code != 2:
        return json.loads(result.stdout)


def check_structure(status):
    hierarchy = status['hierarchy']
    for lead, tasks in TEAMS.items():
        require(hierarchy['teams'][lead]['tasks'] == list(tasks), 'wrong team scope')
        for task in tasks:
            row = hierarchy['assignments'][task]
            require(row['chain'] == ['chief', 'engineering', lead]
                    and row['files'] == [MODULES[task] + '.py']
                    and row['needs'] == list(NEEDS[task]) and row['reviewer'] == 'quality'
                    and row['builder'] == 'engineer-' + task, 'wrong engineering assignment')
    edges = Counter((e['producer'], e['consumer']) for e in hierarchy['handoffs'])
    require(edges == Counter([('a', 'c'), ('a', 'd'), ('b', 'e'), ('c', 'e'),
                              ('d', 'e'), ('c', 'f'), ('d', 'f')]), 'wrong cross-team interfaces')
    require(status['slots']['cap'] == 2, 'unexpected approved capacity')


def expect_packets(run, names):
    expected = {f'{name}-1.json' for name in names}
    require({f.name for f in (run/'outbox').iterdir()} == expected, 'unexpected assignments')


def clip_reference(packet, profile):
    """A trusted adapter with no model, exclusively for the clipping module."""
    module = 'pcm_clipping.py'
    require(list(packet['files']) == [module], 'manager sent a task beyond the authorised scope')
    return dict(ticket=packet['ticket'], files={module: (PROJECT/'reference'/module).read_text()})


def scoped_worker(run):
    config = run/'lab.toml'
    config.write_text('[profiles.fixture]\nkind="custom"\nmodel="local-clips"\n'
                      'adapter="check_delegation42:clip_reference"\ntimeout=20\n')
    result = cli('parallel', run, '--profile', 'fixture', '--config', config,
                 '--manager', 'engineering-2')
    require(result['outcomes'] == {'c': 'AWAITING_INSPECTION'}
            and result['executed'] is False and result['tasks']['b']['stage'] == 'AWAITING_PICKUP'
            and not (run/'receipts/b-1.json').exists(), 'cross-team pickup or premature execution')


def work(run, task, *, mutant=False):
    module = MODULES[task] + '.py'
    packet = json.loads((run/'outbox'/f'{task}-1.json').read_bytes())
    require(list(packet['files']) == [module] and set(packet) ==
            {'brief', 'files', 'instructions', 'public_tests', 'ticket'}, 'wrong worker packet')
    contract, = [item for item in json.loads((PROJECT/'design.json').read_bytes())['contracts']
                 if item['module'] == MODULES[task]]
    assignment = json.loads(packet['brief'].split('\n', 2)[1])['assignment']
    lead, = [manager for manager, tasks in TEAMS.items() if task in tasks]
    require(assignment['task'] == task and assignment['manager'] == lead
            and assignment['checks'] == [contract['check']]
            and assignment['outputs'] == [contract['produces']]
            and sorted(assignment['handoffs'].values()) == list(NEEDS[task])
            and packet['public_tests'] == {'test_' + module: (PROJECT/'public'/('test_' + module)).read_text()}
            and 'test_reject_bools' not in packet['brief'], 'wrong contract in operator packet')
    source = (PROJECT/'reference'/module).read_text(encoding='utf-8')
    if mutant:
        # Python treats bool as an int subclass. The reviewed mutant passes
        # visible examples but fails the independent strict-type test.
        require(task == 'b' and source.count('type(value) is not int') == 1, 'invalid control')
        source = source.replace('type(value) is not int', 'not isinstance(value, int)')
    files = {module: source}
    expected = dict(ticket=packet['ticket'], files=files)
    if task == 'c':
        worker = 'provider-c'
        reply = run/'proposals/c-1.json'
        require(json.loads(reply.read_bytes()) == expected, 'unexpected adapter proposal')
    else:
        worker = 'fixture-' + task
        cli('pickup', run, task, '--builder', 'engineer-' + task, '--ticket', packet['ticket'],
            '--worker', worker)
        reply = run/f'{task}.json'
        reply.write_text(json.dumps(expected), encoding='utf-8')
    handle = cli('submit', run, task, reply, '--worker', worker)['review_handle']
    inspection = cli('inspect', run, task)
    require(inspection['handle'] == handle and inspection['files'] == files, 'wrong review input')
    if task == 'a':
        cli('verify', run, task, handle, '--reviewer', 'engineer-a', '--trusted-code', code=2)
    check = cli('verify', run, task, handle, '--reviewer', 'quality', '--trusted-code',
                code=1 if mutant else 0)
    require(check['baseline']['status'] == 'FAIL' and check['public']['status'] == 'PASS'
            and check['reviewer'] == 'quality', 'missing control or independent verification')
    if mutant:
        failures = check['private']['failed_ids']
        require(check['status'] == check['private']['status'] == 'FAIL'
                and failures and all('test_reject_bools' in name for name in failures),
                'wrong negative control')
    else:
        require(check['status'] == check['private']['status'] == 'PASS', 'expected a verified source')


def finish_success(run):
    for task, packets in [('e', 'abcde'), ('f', 'abcdef')]:
        cli('delegate', run, 'engineering-3')
        expect_packets(run, packets)
        work(run, task)
    cli('join', run, '--reviewer', 'engineering-3', '--trusted-code', code=2)
    joined = cli('join', run, '--reviewer', 'quality', '--trusted-code')
    require(joined['status'] == 'PASS' and joined['suites']['integrated']['ran'] == 3,
            'combined PCM checks failed')
    require(cli('export', run)['state'] == 'READY_FOR_REVIEW', 'export failed')
    saved = json.loads((run/'evidence.json').read_bytes())
    stages = [(e['action'], e.get('task')) for e in saved['events']]
    for action in ('CLAIM', 'PICKUP', 'SUBMIT', 'CHECK', 'CHECKED'):
        require(Counter(t for op, t in stages if op == action) == Counter(MODULES.keys()),
                f'duplicate or missing {action}')
    require(all(stages.index(('CHECKED', dep)) < stages.index(('CLAIM', task))
                for task, needs in NEEDS.items() for dep in needs), 'premature downstream handoff')
    for event in saved['events']:
        if event['action'] == 'CLAIM':
            manager, = [lead for lead, tasks in TEAMS.items() if event['task'] in tasks]
            require(event['delegation']['chain'] == ['chief', 'engineering', manager],
                    'claim differs from the inspected reporting line')
            if event['task'] not in 'ab':
                require(event['delegation']['requested_by'] == manager, 'missing manager attribution')
    require(saved['joins'] == 1, 'unexpected integration count')
    audit = cli('audit', run, PROJECT, '--rerun-trusted-code')
    require(audit['test_methods'] == 22 and audit['agreement_source'] == 'demo_replay'
            and all(audit[k] == 'PASS' for k in ('consistency', 'baseline_replay', 'rerun')),
            'saved PCM results did not reproduce')
    return dict(state=saved['state'], verified=6, integration=joined['status'], joins=saved['joins'],
                scoped_worker=['c'], cross_team_handoffs=7, methods=audit['test_methods'], replay=audit['rerun'])


def finish_failure(run):
    from aura import dialogue
    from aura.queue import Queue
    expect_packets(run, 'abcd')
    status = cli('status', run)
    board = status['programme']
    require(status['state'] == 'BLOCKED' and board['replan_allowed']
            and board['teams']['engineering-3']['blocked_by'] == {'e': ['b'], 'f': ['b']}
            and [k for k, row in status['tasks'].items() if row['state'] == 'VERIFIED'] == list('acd'),
            'failed prerequisite did not isolate the affected branch')
    require(any(row['task'] == 'b' and row['reason'] == 'VERIFICATION_FAILED'
                and row['route'] == ['engineering-1', 'engineering', 'chief']
                for row in board['escalations']), 'wrong route for the failed limit check')
    cli('join', run, '--reviewer', 'quality', '--trusted-code', code=2)
    cli('export', run, code=2)
    previous = Queue(run/'run.db').snapshot()
    target = run.parent/'revised'
    offer = cli('replan', run, target, '--cap', '1', '--budget', '128')
    require(offer['status'] == 'AWAITING_CONFIRMATION' and offer['staffing']['cap'] == 1
            and offer['revision']['parent_mission'] == previous['id']
            and offer['revision']['failed_tasks'] == ['b'] and offer['revision']['previous_attempts'] == 4
            and offer['revision']['verified_tasks'] == list('acd'), 'incorrect revision history')
    cli('delegate', target, 'engineering-1', code=2)
    require(not any((target/name).exists() for name in ('run.db', 'requirements.json', 'outbox')),
            'revision dispatched without approval')
    dialogue.respond(target, 'yes', fixture=True)
    expect_packets(target, 'a')
    fresh = Queue(target/'run.db').snapshot()
    require(fresh['id'] != previous['id'] and fresh['cap'] == 1
            and fresh['tasks']['a']['ticket'] != previous['tasks']['a']['ticket']
            and fresh['plan']['scope']['agreement']['source'] == 'demo_replay'
            and Queue(run/'run.db').snapshot() == previous, 'revision changed or reused old work')
    return dict(state=status['state'], bad_limits=dict(public='PASS', independent='FAIL'),
                verified=list('acd'), blocked_dependants=list('ef'), export='REFUSED',
                replan=dict(fresh_approval_required=True, previous_cap=2, new_cap=fresh['cap'],
                            first_after_reconfirmation=['a'], original_preserved=True))


def exercise(run, *, mutant=False):
    from aura import dialogue
    offer = cli('new', run, PROJECT, '--budget', '96')
    require(offer['status'] == 'AWAITING_CONFIRMATION' and not (run/'run.db').exists(),
            'unexpected automatic approval')
    dialogue.respond(run, 'yes', fixture=True)
    check_structure(cli('status', run))
    expect_packets(run, 'ab')
    work(run, 'a')
    cli('delegate', run, 'quality', code=2)
    cli('delegate', run, 'engineering-3')
    expect_packets(run, 'ab')
    cli('delegate', run, 'engineering-2')
    expect_packets(run, 'abc')  # B still occupies the other slot.
    scoped_worker(run)
    work(run, 'b', mutant=mutant)
    if mutant:
        interim = cli('status', run)
        require(interim['state'] == 'OPEN' and not interim['programme']['replan_allowed'],
                'replan must wait for independent work')
        cli('replan', run, run.parent/'premature', code=2)
    cli('delegate', run, 'engineering-2')
    expect_packets(run, 'abcd')
    work(run, 'c')
    cli('delegate', run, 'engineering-3')
    expect_packets(run, 'abcd')
    work(run, 'd')
    return finish_failure(run) if mutant else finish_success(run)


def main():
    files = sorted(p for p in PROJECT.rglob('*') if p.is_file() and '__pycache__' not in p.parts)
    digest = sha256(b''.join(str(p.relative_to(PROJECT)).encode() + b'\0' + p.read_bytes() + b'\0'
                             for p in files)).hexdigest()
    require(digest == FIXTURE, 'review the changed teaching sources before execution')
    sys.path.insert(0, str(ROOT))
    with TemporaryDirectory() as temp:
        root = Path(temp)
        success = exercise(root/'normal')
        failure = exercise(root/'negative', mutant=True)
    print(json.dumps(dict(result='PASS', mode='offline_scripted_workers', live_model='NOT_TESTED',
                          consent='demo_replay', fixture=digest, success=success, failure=failure)))


if __name__ == '__main__':
    main()
