"""Offline commands for freezing, assigning and independently replaying repair trials."""
from pathlib import Path

from . import review_probe, review_study as study
from .engineering import digest, require
from .repair_team import _read
from .repair_team_cli import _load, _save


def add_cli(sub):
    group = sub.add_parser('review-study', help='Evaluate a shared first answer with two independent controls')
    stages = group.add_subparsers(dest='stage', required=True)
    for name in ('freeze', 'issue', 'record', 'seal', 'score', 'challenge', 'probe', 'resolve'):
        p = stages.add_parser(name, allow_abbrev=False)
        p.set_defaults(handler=command)
        p.add_argument('--output', type=Path)
        if name in ('freeze', 'issue', 'score', 'challenge', 'resolve'):
            p.add_argument('projects', type=Path)
        if name in ('freeze', 'score', 'challenge'):
            p.add_argument('plan', type=Path)
        if name in ('probe', 'resolve', 'freeze', 'score', 'challenge'):
            p.add_argument('--trusted-code', action='store_true', required=True)
        if name in ('issue', 'score', 'challenge', 'resolve'):
            p.add_argument('registry', type=Path)
            p.add_argument('--study-id', required=True)
        if name == 'issue':
            p.add_argument('case')
            p.add_argument('arm', choices=study.STAGES)
            p.add_argument('--first', type=Path)
            p.add_argument('--first-id')
        if name == 'resolve':
            p.add_argument('case')
            p.add_argument('arm', choices=study.STAGES[1:])
            for field in ('first', 'probe', 'revision'):
                p.add_argument(field, type=Path)
                p.add_argument('--'+field+'-id', required=True)
        if name == 'record':
            p.add_argument('--probe-id', help='bind this revision to a preceding probe')
        if name in ('record', 'probe'):
            p.add_argument('packet', type=Path)
            p.add_argument('solution' if name == 'record' else 'suite', type=Path)
            p.add_argument('--packet-id', required=True)
            p.add_argument('--worker', required=True)
            p.add_argument('--started-ns', type=int, required=True)
            p.add_argument('--finished-ns', type=int, required=True)
        if name in ('seal', 'score', 'challenge'):
            p.add_argument('submissions', type=Path)
        if name == 'challenge':
            p.add_argument('case')
            p.add_argument('suite', type=Path)
            p.add_argument('--report-id', required=True)
        if name in ('score', 'challenge'):
            p.add_argument('--evidence-id', required=True)


def _run(a):
    if a.stage == 'freeze':
        return study.freeze(a.projects, _load(a.plan), trusted=a.trusted_code)
    if a.stage == 'issue':
        return study.packet(a.projects, _load(a.registry, 4 << 20), a.case, a.arm,
                            expected=a.study_id, first=_load(a.first, 2 << 20) if a.first else None,
                            first_pin=a.first_id)
    if a.stage == 'probe':
        return review_probe.probe(_load(a.packet, 8 << 20), _read(a.suite.parent, a.suite.name),
                                  trusted=a.trusted_code, packet_id=a.packet_id, worker=a.worker,
                                  started_ns=a.started_ns, finished_ns=a.finished_ns)
    if a.stage == 'resolve':
        return review_probe.resolve(a.projects, _load(a.registry, 4 << 20), a.case, a.arm,
                                    _load(a.first, 2 << 20), _load(a.probe, 2 << 20),
                                    _load(a.revision, 2 << 20), trusted=a.trusted_code,
                                    study_id=a.study_id, first_id=a.first_id,
                                    probe_id=a.probe_id, revision_id=a.revision_id)
    if a.stage == 'record':
        task = _load(a.packet, 8 << 20)
        source = _read(a.solution.parent, a.solution.name)
        interval = dict(worker=a.worker, started_ns=a.started_ns, finished_ns=a.finished_ns)
        if a.probe_id is not None:
            return review_probe.record_revision(task, source, packet_id=a.packet_id,
                                                probe_id=a.probe_id, **interval)
        return study.receipt(task, source, expected=a.packet_id, **interval)
    submissions = _load(a.submissions, 64 << 20)
    if a.stage == 'seal':
        return {'evidence_id': digest(submissions)}
    inputs = (a.projects, _load(a.plan), _load(a.registry, 4 << 20), submissions)
    flags = dict(expected=a.study_id, evidence_pin=a.evidence_id, trusted=a.trusted_code)
    if a.stage == 'challenge':
        return study.challenge(*inputs, a.case, _read(a.suite.parent, a.suite.name),
                               report_pin=a.report_id, **flags)
    return study.score(*inputs, **flags)


def command(a):
    if a.output:
        require(not a.output.exists() and not a.output.is_symlink(), 'output already exists')
    result = _run(a)
    if a.output:
        _save(a.output, result)
    return result
