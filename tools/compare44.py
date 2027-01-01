"""One-shot supervised comparison. The generator cannot run a submitted module."""
from __future__ import annotations
import argparse
from pathlib import Path
import secrets
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from aura import paired_budget as budget, paired_model as model, providers
from aura.dialogue import exclusive, read, timestamp
from aura.engineering import (digest, inspect_proposal, load_project, require, run_suite,
                              same_inventory, skill)
from aura.manager import dump
from tools.ollama_pair import inventory, timed_call

ORDER = ('solo','guided')
PROJECT = ROOT/'tests/fixtures/dma44'


def assignment(project):
    plan = load_project(project)
    require(list(plan['jobs'])==['a'] and not plan['jobs']['a']['needs'],
            'expected one independent module')
    return plan, plan['jobs']['a']


def preview(project):
    plan, job = assignment(project)
    initial = {arm:model.request(job,arm,next(iter(budget.LIMITS[arm])),[])[1] for arm in ORDER}
    # Fingerprint the conditional prompt too. This marker only identifies
    # formatting and is never sent to a model or used as a substitute reply.
    marker = dict(action='guide',message='Template marker',
                  steps=[dict(do='First marker',check=1),dict(do='Second marker',check=1)])
    prior = dict(role='manager',max_output=160,timeout_seconds=180,input_tokens=1,
                 output_tokens=1,elapsed_seconds=1)
    initial['guided_engineer']=model.request(job,'guided','engineer',[prior],marker)[1]
    return dict(version='0.4.4', goal=plan['goal'], contract=job['brief'], public=model.public(job),
                model=model.MODEL, model_manifest=model.MANIFEST, runtime=model.RUNTIME,
                options=model.SETTINGS, call_order=list(ORDER),
                allocations={a:{r:dict(output_tokens=t,seconds=s) for r,(t,s) in calls.items()}
                             for a,calls in budget.LIMITS.items()},
                caps=dict(combined_tokens=budget.COMBINED_TOKENS,output_tokens=budget.OUTPUT_TOKENS,
                          seconds=budget.SECONDS),
                public_id=digest(model.public(job)), plan_id=digest(plan),
                templates={a:digest(body) for a,body in initial.items()},
                guide_instructions=digest(skill('organisation/paired-guide')),
                roles=dict(engineers_per_arm=1,managers=dict(solo=0,guided=1),
                           independent_verifiers=1,adversarial_reviews=2),
                acceptance='All three suites must pass with unchanged test inventories.',
                constraints=['Local Ollama only','One attempt per role','No repairs or hints',
                             'Finish both arms before revealing grades','Inspect before testing',
                             'No deployment or publication'],
                minutes=[20,40],questions=[])


def suites(plan,job):
    return {'public':job['public'],'hidden':job['private'],'integration':plan['final']}


def lock(project, root, expected, reply):
    scope = preview(project)
    require(reply.strip().casefold()=='yes' and expected==digest(scope),
            'need explicit yes to this exact current plan')
    plan,job = assignment(project)
    require(digest(plan)==scope['plan_id'],'inputs changed')
    controls = {}
    for name,tests in suites(plan,job).items():
        before = run_suite(job['files'],tests)
        require(before['status']=='FAIL' and before['failures']>0 and not before['errors']
                and not before['skipped'], 'need a failing teaching baseline for '+name)
        controls[name]={k:before[k] for k in ('suite','source','ran','ids','subtests','failed_ids')}
    root.mkdir(parents=True,exist_ok=False)
    approval = dict(scope=scope,scope_id=expected,source='operator',reply=reply,at=timestamp(),
                    baseline=controls,labels=secrets.SystemRandom().sample(['maple','cedar'],2))
    dump(root/'approval.json',approval)
    dump(root/'lock.json',dict(record=digest(approval)))
    return dict(scope_id=expected,status='LOCKED')


def current(project,root):
    prior=read(root/'approval.json')
    scope=preview(project)
    require(read(root/'lock.json')==dict(record=digest(prior)) and prior['source']=='operator'
            and prior['reply'].strip().casefold()=='yes' and prior['scope_id']==digest(scope)
            and digest(prior['scope'])==digest(scope)
            and sorted(prior['labels'])==['cedar','maple'], 'approval or frozen inputs changed')
    plan,job=assignment(project)
    require(digest(plan)==scope['plan_id'],'inputs changed during read')
    return prior,plan,job


def runtime(*, polls=31, name=model.MODEL, manifest=model.MANIFEST):
    require(inventory('/api/version')==dict(version=model.RUNTIME)
            and [x['digest'] for x in inventory('/api/tags')['models'] if x['name']==name]
            ==[manifest], 'expected pinned local runtime and model')
    # Unloading can finish asynchronously. Wait only for the pinned instance,
    # without consuming another inference request or unloading other models.
    for index in range(polls):
        resident = inventory('/api/ps')['models']
        if not resident:
            return
        require([(x['name'],x['digest']) for x in resident]==[(name,manifest)],
                'unexpected resident model')
        if index+1<polls:
            time.sleep(0.5)
    raise ValueError('expected empty cache before inference')


def _interpret(arm, role, call, pair, rows, job):
    if call['state']!='RECEIVED':
        return dict(state=call['state']),None
    try:
        row=model.meter(arm,role,call,pair,rows)
    except (ValueError,KeyError,TypeError):
        return dict(state='UNVERIFIED_METER'),None
    rows.append(row)
    try:
        raw=providers._decode(providers._content(call['response'], 'ollama'))
        if role=='manager':
            result=model.validate_guide(job,raw)
        else:
            inspect_proposal(job,'paired',dict(ticket='paired',files=raw))
            result=raw
    except (ValueError,KeyError,TypeError,AttributeError):
        return dict(state='INVALID_REPLY'),None
    return dict(state='RECORDED',subject=digest(result)),result


def _collect(project,root,arm,*,live):
    """Build the same transcript from immutable local files for replay or generation."""
    approval,plan,job=current(project,root)
    base=root/arm
    roles=list(budget.LIMITS[arm])
    rows,details=[],[]
    guide=None
    files=None
    for role in roles:
        try:
            pair=model.request(job,arm,role,rows,guide)
        except ValueError:
            details.append(dict(role=role,state='PREFLIGHT_REFUSED'))
            break
        profile,body=pair
        identity=dict(arm=arm,role=role,approval=digest(approval),request=digest(body))
        receipt=base/(role+'.json')
        if live:
            runtime()
            require(digest(current(project,root)[0])==digest(approval),'scope changed before dispatch')
            dump(base/(role+'.reserved'),identity)
            print(arm,role,'reserved',flush=True,file=sys.stderr)
            call=timed_call(profile,body,role,time.monotonic()+profile['timeout'])
            dump(receipt,call)
        require(read(base/(role+'.reserved'))==identity,'changed reservation')
        call=read(receipt)
        require(call['name']==role and digest(call['request'])==digest(body)
                and call['state'] in ('RECEIVED','TIMEOUT','REQUEST_FAILED','NOT_STARTED'),
                'unexpected call or model request')
        result,value=_interpret(arm,role,call,pair,rows,job)
        details.append(dict(result,role=role,record=digest(call)))
        if value is None:
            break
        if role=='manager':
            guide=value
        else:
            files=value
    elapsed=sum(read(base/(d['role']+'.json'))['elapsed'] for d in details if 'record' in d)
    measured=budget.charge(arm,rows,complete=False) if rows else None
    outcome=dict(arm=arm,approval=digest(approval),steps=details,elapsed=elapsed,charges=rows,
                 measured=measured,meter_complete=len(rows)==len(roles),
                 state='INSPECTION' if files else details[-1]['state'],
                 candidate=digest(files) if files else None)
    permitted={d['role']+suffix for d in details if 'record' in d for suffix in ('.reserved','.json')}
    if live:
        require(digest(current(project,root)[0])==digest(approval),'scope changed before sealing')
        dump(base/'outcome.json',outcome)
    require({p.name for p in base.iterdir()}==permitted|{'outcome.json'}
            and digest(read(base/'outcome.json'))==digest(outcome),'incomplete or changed arm')
    return outcome,files


def generate(project,root,arm):
    require(arm in ORDER,'unknown arm')
    with exclusive(root):
        current(project,root)
        if arm=='guided':
            _collect(project,root,'solo',live=False)
        else:
            require(not (root/'guided').exists(),'unexpected earlier guided run')
        runtime()
        # A crash leaves the arm reserved. No lost response authorises another call.
        (root/arm).mkdir(exist_ok=False)
        outcome,_=_collect(project,root,arm,live=True)
        return dict(arm=arm,state=outcome['state'],measured=outcome['measured'])


def handoff(project,root):
    prior,_,_=current(project,root)
    reports={}
    pending={}
    for arm,label in zip(ORDER,prior['labels']):
        reports[arm],files=_collect(project,root,arm,live=False)
        if files is not None:
            pending[label]=files
    for label, files in sorted(pending.items()):
        dump(root/'inspection'/(label+'.json'),files)
        require(digest(read(root/'inspection'/(label+'.json')))==digest(files),'changed handoff')
    return prior,reports,dict(sorted(pending.items()))


def review(project,root,label,subject,rationale,accepted):
    with exclusive(root):
        prior,_,files=handoff(project,root)
        require(label in files and subject==digest(files[label]) and rationale.strip()
                and type(accepted) is bool,'inspect the exact submission')
        record=dict(label=label,subject=subject,reviewer='independent-verifier',
                    rationale=rationale,accepted=accepted,approval=digest(prior),at=timestamp())
        dump(root/'reviews'/(label+'.json'),record)
        dump(root/'reviews'/(label+'.seal.json'),dict(record=digest(record)))
        return record


def grade(project,root,*,trusted=False):
    require(trusted is True,'inspect the submitted code before trusted execution')
    with exclusive(root):
        prior,outcomes,files=handoff(project,root)
        fresh,plan,job=current(project,root)
        require(prior==fresh,'different approved mission')
        reviews={}
        for label,source in files.items():
            row=read(root/'reviews'/(label+'.json'))
            require(read(root/'reviews'/(label+'.seal.json'))==dict(record=digest(row))
                    and row['subject']==digest(source) and row['approval']==digest(prior)
                    and row['label']==label and type(row['accepted']) is bool
                    and row['reviewer']=='independent-verifier' and row['rationale'].strip(),
                    'missing or mismatched source inspection')
            reviews[label]=row
        for arm,label in zip(ORDER,prior['labels']):
            outcome=outcomes[arm]
            outcome.update(grade='NOT_TESTED',tests={})
            if label not in files:
                continue
            review_row=reviews[label]
            outcome['inspection']=digest(review_row)
            if not review_row['accepted']:
                outcome['state']='REVIEW_REFUSED'
                continue
            # Diagnostic coverage is measured even when public examples fail.
            # It cannot convert a failing assignment into an accepted one.
            for key,tests in suites(plan,job).items():
                result=run_suite(files[label],tests)
                baseline=prior['baseline'][key]
                checked=same_inventory(result,baseline)
                require(result['suite']==baseline['suite'] and result['source']==digest(files[label]),
                        'unexpected test suite or candidate source')
                row={k:result[k] for k in ('status','ran','failed_ids','error_ids','failures',
                     'errors','ids','subtests','source','suite') if k in result}
                row['inventory_matches']=checked
                row['complete']=(result.get('runner_exit')==0 and checked and
                                 result.get('ran')==baseline['ran'] and
                                 (result['status'] in ('PASS','FAIL') or
                                  (result['status']=='ERROR' and result.get('errors',0)>0)))
                outcome['tests'][key]=row
            if not all(r['complete'] for r in outcome['tests'].values()):
                outcome['state']='INCOMPLETE_EVIDENCE'
                continue
            passed=all(r['status']=='PASS' and r['inventory_matches'] for r in outcome['tests'].values())
            outcome.update(grade='PASS' if passed else 'FAIL', state='GRADED')
        pair=all(o['state']=='GRADED' and o['meter_complete'] for o in outcomes.values())
        verdict='INCONCLUSIVE'
        if pair:
            winners=[arm for arm,o in outcomes.items() if o['grade']=='PASS']
            verdict=winners[0].upper() if len(winners)==1 else ('BOTH_PASS' if winners else 'NEITHER_PASS')
        report=dict(scope_id=prior['scope_id'],arms=outcomes,result=verdict)
        dump(root/'grade.json',report)
        return report


def main(argv=None):
    import json
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project',type=Path,default=PROJECT)
    sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('preview')
    for command in ('lock','generate','inspect','review','grade'):
        item=sub.add_parser(command)
        item.add_argument('root',type=Path)
        if command=='lock':
            item.add_argument('--reply',required=True)
            item.add_argument('--scope-id',required=True)
            item.add_argument('--trusted-fixture',required=True,action='store_true')
        elif command=='generate':
            item.add_argument('arm',choices=ORDER)
            item.add_argument('--live-local',required=True,action='store_true')
        elif command=='review':
            item.add_argument('label',choices=['maple','cedar'])
            item.add_argument('subject')
            item.add_argument('decision',choices=['allow','refuse'])
            item.add_argument('--rationale',required=True)
        elif command=='grade':
            item.add_argument('--trusted-code',required=True,action='store_true')
    a=parser.parse_args(argv)
    try:
        project=a.project
        if a.command=='preview':
            scope=preview(project)
            result=dict(scope=scope,scope_id=digest(scope),status='AWAITING_CONFIRMATION',
                        prompt='Confirm this plan with yes, pause with no, or describe a correction.')
        elif a.command=='lock':
            result=lock(project,a.root,a.scope_id,a.reply)
        elif a.command=='generate':
            result=generate(project,a.root,a.arm)
        elif a.command=='inspect':
            _,_,files=handoff(project,a.root)
            result={k:digest(files[k]) for k in sorted(files)}
        elif a.command=='review':
            result=review(project,a.root,a.label,a.subject,a.rationale,a.decision=='allow')
        else:
            result=grade(project,a.root,trusted=a.trusted_code)
        print(json.dumps(result,indent=2))
        if (a.command=='generate' and result['state']!='INSPECTION'
                or a.command=='grade' and result['result'] in ('INCONCLUSIVE','NEITHER_PASS')):
            return 1
        return 0
    except (KeyError,ValueError,OSError,TypeError,IndexError) as exc:
        print('Comparison stopped:',str(exc),file=sys.stderr)
        return 2


if __name__=='__main__':
    raise SystemExit(main())
