"""CLI for locally operated comparisons. No provider or queue actions."""
from pathlib import Path

from . import arena
from .engineering import digest, require
from .repair_team import _read
from .repair_team_cli import _load, _save


def add_cli(sub):
    parser = sub.add_parser('arena', help='Compare solo, split and cross-reviewed implementations offline')
    stages = parser.add_subparsers(dest='stage', required=True)
    for name in ('freeze','issue','record','seal','select','score'):
        p = stages.add_parser(name, allow_abbrev=False)
        p.set_defaults(handler=command)
        p.add_argument('--output', type=Path)
        if name in ('freeze','issue','select','score'):
            p.add_argument('projects', type=Path)
        if name in ('freeze','score'):
            p.add_argument('plan', type=Path)
        if name in ('issue','select','score'):
            p.add_argument('registry', type=Path)
            p.add_argument('--study-id', required=True)
        if name == 'issue':
            p.add_argument('case')
            p.add_argument('role', choices=arena.STAGES)
            p.add_argument('--parents', type=Path, help='JSON object of parent role to receipt')
            p.add_argument('--parents-id')
        if name == 'record':
            p.add_argument('packet', type=Path)
            p.add_argument('submission', type=Path)
            p.add_argument('--packet-id', required=True)
            p.add_argument('--worker', required=True)
            p.add_argument('--start-ns', type=int, required=True)
            p.add_argument('--end-ns', type=int, required=True)
        if name in ('seal','select','score'):
            p.add_argument('records', type=Path)
        if name in ('select','score'):
            p.add_argument('--evidence-id', required=True)
        if name == 'score':
            p.add_argument('--selection-id', required=True)
        if name in ('freeze','select','score'):
            p.add_argument('--trusted-code', action='store_true', required=True)


def _run(a):
    if a.stage == 'freeze':
        return arena.freeze(a.projects,_load(a.plan),trusted=a.trusted_code)
    if a.stage == 'record':
        return arena.receipt(_load(a.packet,8 << 20),_read(a.submission.parent,a.submission.name),
                             expected=a.packet_id, worker=a.worker, start_ns=a.start_ns, end_ns=a.end_ns)
    if a.stage == 'issue':
        parents = _load(a.parents, 8 << 20) if a.parents else {}
        require((not a.parents and a.parents_id is None) or
                (a.parents and digest(parents)==a.parents_id), 'pin the parent set before issuing')
        return arena.issue(a.projects,_load(a.registry,4 << 20),a.case,a.role,
                           expected=a.study_id, parents=parents)
    records = _load(a.records,64 << 20)
    if a.stage == 'seal':
        return dict(evidence_id=digest(records))
    registry = _load(a.registry,4 << 20)
    options = dict(study_id=a.study_id,evidence_id=a.evidence_id,trusted=a.trusted_code)
    if a.stage == 'select':
        return arena.select(a.projects,registry,records,**options)
    return arena.score(a.projects,_load(a.plan),registry,records,
                       selection_id=a.selection_id,**options)


def command(a):
    if a.output:
        require(not a.output.exists() and not a.output.is_symlink(), 'output already exists')
    result = _run(a)
    if a.output:
        _save(a.output, result)
    return result
