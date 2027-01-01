"""Exercise peer review across fresh CLI processes on the trusted DMA fixture.

Run with python3 -IBS tools/peer_demo.py [--run NEW_DIRECTORY].
All participants use scripted inputs. No provider is selected or called.
"""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / 'examples/pcm_progress'
sys.path.insert(0, str(ROOT))
from aura import dialogue
from aura.engineering import require


def exercise(run):
    started = monotonic()
    run.mkdir(parents=True, exist_ok=False, mode=0o700)
    options = dict(cwd=ROOT, env={'PATH': os.defpath}, timeout=90, stdin=subprocess.DEVNULL,
                   text=True, capture_output=True)

    def cli(action, *args, blocked=None):
        cmd = [sys.executable, '-BS', '-m', 'aura', action, run, *args]
        result = subprocess.run(cmd, **options)
        if blocked:
            require(result.returncode == 2 and blocked in result.stderr,
                    f'{action} should have stopped for {blocked}. {result.stderr[:300]}')
            return
        require(result.returncode == 0, f'{action} failed. {(result.stderr or result.stdout)[:400]}')
        return json.loads(result.stdout)

    offered = cli('new', PROJECT)
    panel = offered['review_plan']
    owners = [row['owner'] for row in panel['reviewers']]
    quality = ['--reviewer', panel['verifier'], '--trusted-code']
    require(offered['status'] == 'AWAITING_CONFIRMATION' and panel.get('required')
            and len(owners) == 2 and not (run/'run.db').exists(), 'expected a fresh two-peer offer')
    # This is deliberately a fixture confirmation. Never attribute it to the operator.
    dialogue.respond(run, 'yes', fixture=True, attempt_limit=2)
    feedback = 'Wrap counts 1 and 3 at the same offset collapse to the same position.'
    notes = {
        'position': ('The cumulative wrap count now preserves full laps.',
                     'The public three-wrap case distinguishes parity from cumulative wraps.'),
        'periods': ('The next boundary is a full period away at an exact endpoint.',
                    'The two-frame example straddles a period despite its short duration.'),
        '@integration': ('Both modules use absolute frame positions across wrap boundaries.',
                         'The trace distinguishes unchanged offsets with and without full wraps.'),
    }

    def submit(task, attempt=1):
        item = offered['work'][task]
        packet = dialogue.read(run/'outbox'/f'{task}-{attempt}.json')
        ticket = packet['ticket']
        worker = 'fixture-' + task
        cli('pickup', task, '--ticket', ticket, '--builder', item['builder'], '--worker', worker)
        filename, = item['files']
        source = (PROJECT/'candidate'/filename).read_text(encoding='utf-8')
        if task == 'position' and attempt == 1:
            # A wrap parity bit loses the distance travelled over two full laps.
            wrong = source.replace('wraps * buffer_frames', '(wraps % 2) * buffer_frames')
            require(source != wrong, 'rejection fixture no longer changes the source')
            source = wrong
        if attempt == 2:
            require(feedback in packet['brief'], 'review feedback missing from the second assignment')
        files = {filename: source}
        proposal = run/f'{task}-{attempt}.json'
        proposal.write_text(json.dumps(dict(ticket=ticket, files=files)), encoding='utf-8')
        handle = cli('submit', task, proposal, '--worker', worker)['review_handle']
        seen = cli('inspect', task)
        require(seen['files'] == files and seen['handle'] == handle, 'different submission on inspection')
        return handle

    def review(task, handle, owner, decision='APPROVE', *, blocked=None):
        note = feedback if decision == 'REQUEST_CHANGES' else notes[task][owners.index(owner)]
        return cli('peer-review', task, handle, '--reviewer', owner, '--decision', decision,
                   '--note', note, blocked=blocked)

    tasks = ('position', 'periods')
    with ThreadPoolExecutor(max_workers=2) as pool:
        handles = dict(zip(tasks, pool.map(submit, tasks)))
    old = handles['position']
    review('position', old, owners[0], 'REQUEST_CHANGES')
    require(cli('status')['tasks']['position']['state'] == 'QUEUED', 'rejection must return to the queue')
    cli('dispatch')
    handles['position'] = submit('position', 2)
    require(handles['position'] != old, 'correction reused the original handle')
    review('position', old, owners[0], blocked='candidate changed')

    for task, handle in handles.items():
        review(task, handle, owners[0])
        cli('verify', task, handle, *quality, blocked='peer review incomplete')
        review(task, handle, owners[1])
        result = cli('verify', task, handle, *quality)
        require(result['status'] == 'PASS' and result['baseline']['status'] == 'FAIL',
                f'{task} did not reproduce and repair its original failure')

    merged = cli('inspect', '@integration')
    require(merged['pending'] == owners and not merged['approved'], 'component approval transferred')
    review('@integration', merged['handle'], owners[0])
    cli('join', *quality, blocked='peer review incomplete')
    review('@integration', merged['handle'], owners[1])
    joined = cli('join', *quality)
    require(joined['status'] == 'PASS', 'combined checks failed')
    final = cli('export')
    require(final['state'] == 'READY_FOR_REVIEW', 'missing handoff to human review')
    audit = cli('audit', PROJECT, '--rerun-trusted-code')
    require(audit['agreement_source'] == 'demo_replay' and audit['source'] == joined['candidate']
            and audit['rerun'] == audit['consistency'] == audit['baseline_replay'] == 'PASS',
            'fresh audit disagrees with recorded candidate')
    saved = dialogue.read(run/'evidence.json')
    first, corrected = saved['tasks']['position']['history']
    require(first['status'] == 'CHANGES_REQUESTED' and first['execution'] == 'NOT_TESTED'
            and corrected['status'] == 'PASS', 'rejected source was executed or accepted')
    attempts = {k: v['attempt'] for k, v in saved['tasks'].items()}
    require(attempts == {'position': 2, 'periods': 1}, 'unexpected assignment count')
    decisions = [e['decision'] for e in saved['events'] if e['action'] == 'PEER_REVIEW']
    require(decisions == ['REQUEST_CHANGES'] + ['APPROVE'] * 6, 'unexpected review history')

    # The CLI loads candidate/ relative to its script. Use the actual exported files.
    checker = shutil.copyfile(PROJECT/'check_progress.py', run/'check_progress.py')
    replay = subprocess.run([sys.executable, '-IBS', checker, PROJECT/'trace.json'], **options)
    require(replay.returncode == 0, replay.stderr[:300])
    trace = json.loads(replay.stdout)
    require(trace['frames_advanced'] == 481 and trace['periods_crossed'] == 11
            and [x['periods_crossed'] for x in trace['intervals']] == [1, 0, 1, 8, 1],
            'exported modules disagree with the trace')
    return dict(mode='SCRIPTED_OFFLINE', provider_calls=0, state=final['state'],
                reviewers=owners, verifier=panel['verifier'], attempts=attempts,
                first_position='CHANGES_REQUESTED_WITHOUT_EXECUTION',
                blocked=['stale approval', 'early verification', 'early integration'],
                approvals=decisions.count('APPROVE'), test_methods=audit['test_methods'],
                tests={k: v['ran'] for k, v in joined['suites'].items()},
                fresh_audit=audit['rerun'], candidate=audit['source'],
                frames_advanced=trace['frames_advanced'], periods_crossed=trace['periods_crossed'],
                runtime=dict(os=platform.system(), arch=platform.machine(), python=platform.python_version(),
                             seconds=round(monotonic()-started, 3)))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, help='Keep results in a new directory')
    args = parser.parse_args()
    if args.run:
        result = exercise(args.run.resolve())
    else:
        with TemporaryDirectory(prefix='teamwright-peer-') as tmp:
            result = exercise(Path(tmp)/'run')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
