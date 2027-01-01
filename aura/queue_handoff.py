"""Local, opt-in source handoffs for already-approved workforce assignments.

Create and consume a receipt-bound read-only context. This never starts a
worker, expands file ownership, changes an existing outbox or calls a model.
"""
import argparse
import json
import os
import sqlite3
from pathlib import Path

from . import manager, worker
from .engineering import check_sources, digest, require
from .queue import Queue
from .coaching import pending


def _ready(root, state, name):
    scope = state['plan'].get('scope', {})
    require(scope.get('status') == 'ACCEPTED' and scope.get('approval') == 'explicit'
            and 'workforce' in scope.get('recommendation', {}).get('management', {})
            and scope['agreement'].get('delegation_version') == 1,
            'a confirmed workforce assignment is required')
    task = state['tasks'][name]
    require(state['state']=='OPEN' and task['state']=='BUILDING'
            and task['attempt']==1 and 'worker' not in task and not task['history'],
            'consumer is not awaiting first pickup')
    require(not pending(state.get('coaching', {}).get(name, {})), 'pending question')
    require(not any(os.path.lexists(root/folder/(name+'-1.json'))
                    for folder in ('proposals', 'receipts')), 'consumer output already exists')
    route = worker.assigned(state, name)
    needs = state['plan']['jobs'][name]['needs']
    require(route and needs and all(worker.assigned(state, n) for n in needs),
            'require a routed consumer with routed prerequisites')
    claims = [e for e in state['events'] if e['action']=='CLAIM' and e['task']==name]
    require(len(claims)==1 and claims[0]['ticket']==task['ticket'] and
            claims[0]['builder']==task['builder'] and claims[0]['until']==task['until'],
            'assignment claim changed')
    packet = manager.assignment(state, name)
    out = root/'outbox'/(name+'-1.json')
    require(out.is_file() and not out.is_symlink() and out.read_bytes()==manager.encoded(packet),
            'consumer packet differs from the active assignment')
    worker.recheck(root, state, needs)
    proof = _proof(state, name, packet, task['ticket'], task['builder'])
    from .diagnosis65 import check_delivery
    check_delivery(state['plan'], proof, _sources(state, proof))
    return proof, packet


def _proof(state, name, packet, ticket, builder):
    route = worker.assigned(state, name)
    needs = state['plan']['jobs'][name]['needs']
    proofs = worker.handoffs(state, name)
    seen = set(packet['files'])
    for producer in needs:
        files = state['tasks'][producer]['proposal']['files']
        check_sources(files)
        require(set(files)==set(state['plan']['jobs'][producer]['files']) and not seen.intersection(files)
                and digest(files)==proofs[producer]['candidate'], 'invalid dependency files')
        seen.update(files)
    data = dict(version=1, mission=state['id'], plan=state['plan_id'], consumer=name,
                ticket=ticket, role=builder, route=digest(route),
                packet=digest(packet), dependencies=proofs)
    return dict(data, id=digest(data))


def _store(root, saved, *, publish):
    folder = root/'handoffs'
    require(not folder.is_symlink(), 'invalid handoff directory')
    path = folder/(saved['id']+'.json')
    require(not path.is_symlink(), 'invalid handoff path')
    if publish:
        manager.dump(path, saved)
    require(path.is_file() and path.read_bytes()==manager.encoded(saved),
            'handoff missing or changed')


def _sources(state, saved):
    return {k:state['tasks'][k]['proposal']['files'] for k in saved['dependencies']}


def _augment(packet, context):
    brief = (packet['brief']+'\nRead-only implementations from verified direct dependencies. '
             'Reuse them without redefining them. Only edit your original files.\n'
             +json.dumps(context,sort_keys=True,ensure_ascii=True))
    return dict(packet, brief=brief)


def _current(run, name, expected):
    root = Path(run)
    # Only live, current missions may disclose producer source. Recheck
    # workforce admission, claim, outbox and producer lineage at consumption.
    queue = Queue(root/'run.db')
    with queue.transaction(check_inputs=True, admission=name) as (state, _):
        saved, packet = _ready(root, state, name)
        until = state['tasks'][name]['until']
        require(queue.clock()<until, 'consumer lease expired')
        if expected is not None:
            require(expected == saved['id'], 'handoff does not belong to this live ticket')
        _store(root, saved, publish=expected is None)
        require(queue.clock()<until, 'consumer lease expired')
        if expected is None:
            return dict(id=saved['id'],consumer=name,inputs=list(saved['dependencies']))
        packet = _augment(packet, _sources(state, saved))
        require(queue.clock()<until, 'consumer lease expired')
        return packet


def prepare(run, name):
    return _current(run, name, None)


def consume(run, name, handoff_id):
    require(isinstance(handoff_id, str) and len(handoff_id)==64, 'handoff ID required')
    return _current(run, name, handoff_id)


def main(argv=None):
    cli=argparse.ArgumentParser(description=__doc__)
    modes=cli.add_subparsers(dest='mode',required=True)
    for mode in ('prepare','consume'):
        cmd=modes.add_parser(mode)
        cmd.add_argument('run',type=Path)
        cmd.add_argument('task')
        if mode=='consume':
            cmd.add_argument('handoff_id')
    args=cli.parse_args(argv)
    try:
        result=(prepare(args.run,args.task) if args.mode=='prepare'
                else consume(args.run,args.task,args.handoff_id))
    except (ValueError,KeyError,IndexError,TypeError,AttributeError,OSError,sqlite3.Error):
        print(json.dumps(dict(status='WITHHELD', reason='Check active assignment and verified dependencies.')))
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
