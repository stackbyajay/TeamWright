"""Replay reviewed period-report sources using only the public command examples."""
import argparse
import json
from pathlib import Path
from shutil import copy2, copytree

from aura import application, dialogue, manager
from aura.engineering import require
from aura.queue import Queue

PROJECT = Path(__file__).resolve().parents[1] / 'examples/period_report'


def prepare_examples(destination):
    """Build a disposable project from public inputs, with no held-out evaluation data."""
    destination.mkdir(mode=0o700)
    copy2(PROJECT / 'design.json', destination)
    for path in PROJECT.glob('brief_*.md'):
        copy2(path, destination)
    for name in ('base', 'public'):
        copytree(PROJECT / name, destination / name)
    # The queue requires a second check suite per task. These are public examples only.
    checks = destination / 'private'
    checks.mkdir()
    cases = dialogue.read(destination / 'design.json')['application']['cases']
    rows = []
    for case in cases:
        if case['output'] is None:
            continue
        records = [json.loads(line) for line in case['input'].splitlines() if line.strip()]
        pairs = [(r['stream'], r['seq']) for r in records]
        rows.append((case['name'], case['input'], pairs, case['output']))
    require(rows, 'at least one public success example is required')
    for name in ('period_log', 'period_stats', 'period_report', 'integrated'):
        template = PROJECT / 'public_examples' / (name + '.py.in')
        # Embed quoted public literals. No evaluation files go into worker packets.
        program = template.read_text(encoding='utf-8') + '\nEXAMPLES = ' + repr(rows) + '\n'
        (checks / ('test_' + name + '.py')).write_text(program, encoding='utf-8')
    return destination


def replay(run):
    """Fixture consent and recorded code exercise the queue. No model is dispatched."""
    run.mkdir(mode=0o700, parents=True, exist_ok=False)
    project = prepare_examples(run / 'example')
    plan = dialogue.begin(run, project)
    require(plan['status'] == 'AWAITING_CONFIRMATION', 'unexpected planning blocker')
    dialogue.respond(run, 'yes', fixture=True)
    queue = Queue(run / 'run.db')
    for key in ('a', 'b', 'c'):
        state = queue.snapshot()
        packet = dialogue.read(run / 'outbox' / (key + '-1.json'))
        require(packet == manager.assignment(state, key), 'assignment changed')
        filename, = packet['files']
        worker = 'replay-' + key
        queue.pickup(key, state['tasks'][key]['builder'], packet['ticket'], worker)
        code = (PROJECT / 'solution' / filename).read_text(encoding='utf-8')
        reply = dict(ticket=packet['ticket'], files={filename: code})
        handle = queue.submit(key, reply, worker=worker)
        check = queue.check(key, 'quality', handle)
        require(check['status'] == 'PASS', 'component verification failed for ' + filename)
        manager.dispatch(run)
    require(queue.join('quality')['status'] == 'PASS', 'integration failed')
    manager.export(run)
    return project


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path, help='new directory for this run')
    parser.add_argument('archive', type=Path, help='new ZIP path outside the run')
    parser.add_argument('--trusted-code', action='store_true', required=True,
                        help='execute the reviewed fixture code and tests locally')
    args = parser.parse_args()
    project = replay(args.run)
    print(json.dumps(application.package(project, args.run, args.archive,
                                         trusted=args.trusted_code), indent=2))


if __name__ == '__main__':
    main()
