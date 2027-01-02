"""Command line for offline diagnosis, verification and independent review."""
import json
from pathlib import Path

from . import repair_team
from .engineering import MAX_BYTES, require, unique_object


def add_cli(sub):
    parser = sub.add_parser('debug-project', help='Diagnose and review a trusted two-module repair')
    stages = parser.add_subparsers(dest='stage', required=True)
    for name, helptext in (
        ('inspect', 'Rank lines reached by failing public tests'),
        ('handoff', 'Record a diagnosis and assign an independent reviewer'),
        ('verify', 'Replay a pinned handoff against a proposed repair'),
        ('review', 'Repeat verification and record the assigned reviewer’s decision'),
    ):
        cmd = stages.add_parser(name, help=helptext, allow_abbrev=False)
        cmd.set_defaults(handler=command)
        cmd.add_argument('--output', type=Path, help='Also save the JSON result to a new file')
        if name != 'handoff':
            cmd.add_argument('project', type=Path)
            cmd.add_argument('--trusted-code', action='store_true', required=True,
                             help='Execute reviewed local code and tests in the trial sandbox')
        if name != 'inspect':
            cmd.add_argument('--lesson', type=Path, help='Prior lesson used in this handoff')
        if name == 'handoff':
            cmd.add_argument('inspection', type=Path)
            cmd.add_argument('diagnosis', type=Path)
            cmd.add_argument('--lesson-id', help='Retained pin required with --lesson')
            for field in ('inspection-id', 'analyst', 'engineer', 'reviewer', 'topic'):
                cmd.add_argument('--' + field, required=True)
        if name in ('verify', 'review'):
            cmd.add_argument('handoff', type=Path)
            cmd.add_argument('proposal', type=Path, help='Directory containing core.py and pipeline.py')
            cmd.add_argument('--handoff-id', required=True)
        if name == 'review':
            cmd.add_argument('--result-id', required=True)
            cmd.add_argument('--reviewer', required=True)
            cmd.add_argument('--decision', choices=('ACCEPT', 'REJECT'), required=True)
            cmd.add_argument('--note', required=True)
            cmd.add_argument('--export', type=Path, help='New directory for approved ZIP, lesson and review')


def _load(path, limit=MAX_BYTES):
    require(not path.is_symlink() and path.is_file(), 'expected a regular JSON file')
    with path.open('rb') as stream:
        data = stream.read(limit + 1)
    require(len(data) <= limit, 'oversized JSON record')
    try:
        record = json.loads(data.decode('utf-8'), object_pairs_hook=unique_object)
        require(type(record) is dict, 'expected a JSON object')
        # Reject non-finite numbers (including overflowing exponents) and lone surrogates.
        json.dumps(record, allow_nan=False, ensure_ascii=False).encode()
    except RecursionError as exc:
        raise ValueError('excessive JSON nesting') from exc
    return record


def _save(path, record):
    with path.open('x', encoding='utf-8') as stream:
        json.dump(record, stream, indent=2, allow_nan=False)
        stream.write('\n')


def _run(a):
    if a.stage == 'inspect':
        return repair_team.inspect(a.project, trusted=a.trusted_code)
    lesson = _load(a.lesson) if a.lesson else None
    if a.stage == 'handoff':
        return repair_team.handoff(_load(a.inspection, 4 << 20), _load(a.diagnosis),
                                   analyst=a.analyst, engineer=a.engineer, reviewer=a.reviewer,
                                   topic=a.topic, expected=a.inspection_id,
                                   lesson=lesson, lesson_pin=a.lesson_id)
    packet = _load(a.handoff)
    if a.stage == 'verify':
        return repair_team.verify(a.project, packet, a.proposal, expected=a.handoff_id,
                                  trusted=a.trusted_code, lesson=lesson)
    repair_team._check(packet, 'handoff_id', a.handoff_id)
    require(not a.export or a.decision == 'ACCEPT', 'only accepted repairs can be exported')
    result, archive = repair_team.review(a.project, packet, a.proposal, expected=a.result_id,
                                         trusted=a.trusted_code, reviewer=a.reviewer,
                                         decision=a.decision, note=a.note, lesson=lesson)
    if a.export:
        require(archive and result['lesson'], 'missing approved repair')
        a.export.mkdir()
        _save(a.export / 'review.json', result['review'])
        _save(a.export / 'lesson.json', result['lesson'])
        with (a.export / 'project.zip').open('xb') as stream:
            stream.write(archive)
    return result


def command(args):
    if args.output:
        require(not args.output.exists() and not args.output.is_symlink(), 'output already exists')
    record = _run(args)
    if args.output:
        _save(args.output, record)
    return record
