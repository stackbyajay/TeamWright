"""Prepare a separate repair for a blocked, previously reviewed workforce item.

Keep the original ticket closed. A correction is a proposal for fresh review,
never a replacement worker receipt, approval, deployment or retry of that job.
"""
import argparse
import json
from pathlib import Path

from . import live_worker57, mission57, progress, repair_lab58, remediation58, session57
from .engineering import digest, require, unique_object
from .queue import Queue


def _snapshot(run):
    """A trusted verifier separates public facts from the original private suite."""
    state = Queue(run/'run.db').snapshot()
    require(state['state']=='BLOCKED' and live_worker57.opted_in(state),
            'expected a blocked workforce mission with verified handoffs')
    board = progress.progress(run,state=state)['supervision']
    require(board['approval_current'] and not board['evidence_gaps'] and
            board['integration']['status']!='UNVERIFIED','original evidence is incomplete')
    raw = state['plan']['final'].get('test_integrated.py','')
    require(raw.startswith(mission57.MARKER),'expected a marked component contract')
    case = json.loads(raw.splitlines()[0][len(mission57.MARKER):],object_pairs_hook=unique_object)
    require(set(case)=={'level','title','parts','public_checks','checks'},
            'unsupported contract or additional checks')
    public = session57.public_only(case)
    parts = [p['name'] for p in public['parts']]
    tasks = state['tasks']
    require(len(tasks)==len(parts)==3,'expected three modules')
    owners = {}
    for ticket,job in state['plan']['jobs'].items():
        filename, = job['files']
        owners[filename.removesuffix('.py')] = ticket
    require(owners.keys()==set(parts),'module ownership changed')
    consumer = owners[parts[-1]]
    require(set(state['plan']['jobs'][consumer]['needs'])=={owners[n] for n in parts[:2]}
            and 'verified_source' in state.get('coaching',{}).get(consumer,{}),
            'missing verified delivery')
    require(all(owners[n] in board['preserved'] for n in parts[:2]),
            'missing approved helper')
    drafts = {}
    for name, task in owners.items():
        info = tasks[task]
        review, = info['history']
        saved = info.get('proposal') or review.get('returned')
        require(saved and board['tasks'][task]['candidate']==digest(saved['files'])
                and board['tasks'][task]['receipt_id'], 'missing proposal evidence')
        drafts[name] = saved['files'][name+'.py']
    remediation58.validate(public,drafts)
    before,target,evidence = remediation58._measure(public,drafts)
    require(target==parts[-1] and evidence['status'] in ('FAIL','UNSUPPORTED')
            and all(before[n]['status']=='PASS' for n in parts[:2]),
            'only a reproduced public consumer failure can enter a repair')
    # The bundle identifier commits to the source mission and event history.
    key = 'mission_'+digest([state['id'],state['plan_id'],board['event_id']])
    return {key:public},{key:drafts},{key:case['checks']}


def prepare(run,job):
    public,drafts,private = _snapshot(run)
    return repair_lab58.prepare(job,public,drafts,digest(private))


def review(run,job,closure):
    # Verify the complete public collection before loading any private oracle.
    receipt,rows,public,manifest = repair_lab58.verify(job,closure)
    originals,drafts,private = _snapshot(run)
    require(not manifest['paired'] and len(rows)==1 and digest(public)==digest(originals)
            and digest(drafts)==manifest['drafts'] and digest(private)==manifest['private_sha256'],
            'repair is for a different mission')
    report = repair_lab58._score(receipt,rows,public,private)
    report.update(original='BLOCKED',ordinary_suites='NOT_RERUN',promoted=False)
    result, = report['results']
    row, = rows
    contract, = public.values()
    approved = contract['parts'][-1]['name']
    require(row['target']==approved and all(row['first'][k]==row['final'][k]
            for k in row['first'] if k!=approved),'correction exceeds the approved scope')
    if result['status'] in ('VERIFIED_REPAIR','PUBLIC_ONLY_RECOVERY'):
        filename = row['target']+'.py'
        report['for_inspection'] = dict(files={filename:row['proposal']},
                                        previous=digest(row['first']),candidate=digest(row['final']))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('prepare','review'))
    parser.add_argument('run',type=Path)
    parser.add_argument('job',type=Path)
    parser.add_argument('--closure')
    args = parser.parse_args()
    if args.action=='prepare':
        result = prepare(args.run,args.job)
    else:
        result = review(args.run,args.job,args.closure)
    print(json.dumps(result,indent=2,sort_keys=True))


if __name__=='__main__':
    main()
