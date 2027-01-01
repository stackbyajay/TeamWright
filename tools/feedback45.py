"""Inspect every draft, measure public failures and allow at most one bounded repair."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from aura import feedback as fb, paired_budget as budget, paired_model as model
from aura.dialogue import exclusive, read, timestamp
from aura.engineering import digest, require, run_suite, skill
from aura.manager import dump
from tools.compare44 import assignment as _assignment, suites, runtime
from aura import targeted as edit
from aura.targeted import Study
from tools.ollama_pair import timed_call

PROJECT = ROOT/'tests/fixtures/pulse45'
ORDER = tuple(fb.LIMITS[fb.ARM])


def assignment(project):
    return _assignment(project.folder if isinstance(project,Study) else project)


def _origin(project):
    """Reconstruct a closed, reviewed v0.4.5 draft. No new draft reservation."""
    old = project.baseline
    state, _ = _at(project.folder,old,'CLOSE')
    closed = _read(old,'closed')
    require(digest(closed)==digest(_closure(state)), 'baseline closure changed')
    step = state['steps']['draft']
    require(step['state']=='TESTED' and step['status'] in ('FAIL','ERROR'),
            'expected a reviewed draft with public failures')
    call = _read(old,'draft')
    require(digest(call)==step['receipt'],'baseline changed')
    evidence = _read(old,'draft-public')
    require(digest(evidence)==step['public'],'changed origin measurement')
    return dict(measurement=digest(evidence['result']), closure=digest(closed),
                receipt=step['receipt'], subject=step['subject'],
                public=step['public'], charge=state['charges'][0])


def _target_scope(project,plan,job):
    origin = _origin(project) if project.baseline is not None else None
    seconds = edit.allocation([origin['charge']])[fb.ARM]['repair'][1] if origin else None
    modules = [Path(__file__),*(Path(module.__file__) for module in
               (edit,edit.edits,edit.compact,fb,budget,model))]
    return dict(version='0.4.6', goal=plan['goal'], public=model.public(job), plan_id=digest(plan),
                model=model.MODEL, model_manifest=model.MANIFEST, runtime=model.RUNTIME,
                settings=model.SETTINGS, draft=digest(fb.request(job,'draft',[])[1]),
                repair=skill('engineering/targeted-repair'), protocol={p.name:digest(p.read_text()) for p in modules},
                origin=origin, specialist=edit.policy(project.route,job),
                allocations=dict(draft=352,repair=416,draft_seconds=280,repair_seconds=seconds,
                                 rule='Whole seconds remaining after the metered draft'),
                caps=dict(combined_tokens=3072,output_tokens=768,seconds=600),
                roles=dict(lead=1,engineers=1,independent_verifiers=1,adversarial_reviews=2),
                acceptance='All frozen public, hidden and integration methods pass with full inventories.',
                constraints=['Local Ollama only','One targeted repair after a reproduced public failure',
                             'No manual fixes, hidden hints, retries, publication or deployment',
                             'Independent inspection before execution', 'No unapproved model switches'],
                minutes=[10,20] if origin else [15,30], questions=[])


def preview(project):
    plan, job = assignment(project)
    if isinstance(project,Study):
        return _target_scope(project,plan,job)
    return dict(version='0.4.5', goal=plan['goal'], public=model.public(job), plan_id=digest(plan),
                model=model.MODEL, model_manifest=model.MANIFEST, runtime=model.RUNTIME,
                settings=model.SETTINGS, draft=digest(fb.request(job, 'draft', [])[1]),
                repair=skill('engineering/public-feedback'), protocol=digest(Path(fb.__file__).read_text()),
                allocations={k:dict(output_tokens=t, seconds=s) for k,(t,s) in fb.LIMITS[fb.ARM].items()},
                caps=dict(combined_tokens=budget.COMBINED_TOKENS, output_tokens=budget.OUTPUT_TOKENS,
                          seconds=budget.SECONDS),
                roles=dict(lead=1, engineers=1, independent_verifiers=1, adversarial_reviews=2),
                acceptance='All public, hidden and integration checks must pass. No missing checks.',
                constraints=['Local Ollama only', 'One inspected draft and at most one inspected repair',
                             'Only a measured public failure permits diagnosis and repair',
                             'Reserve prompt bytes conservatively. Shrink repair output if necessary.',
                             'No manual fixes, hidden hints, publication or deployment'],
                minutes=[20,40], questions=[])


def _guard(root):
    require((root/'approval.seal').is_file(), 'expected a locked run')
    return exclusive(root)


def _write(root, name, record):
    dump(root/(name+'.json'), record)
    dump(root/(name+'.seal'), dict(record=digest(record)))


def _read(root, name):
    record = read(root/(name+'.json'))
    require(read(root/(name+'.seal')) == dict(record=digest(record)), 'changed '+name)
    return record


def lock(project, root, expected, reply):
    scope = preview(project)
    require(reply.strip().casefold()=='yes' and digest(scope)==expected,
            'explicit yes required for the current scope')
    plan, job = assignment(project)
    require(digest(plan)==scope['plan_id'], 'changed task')
    controls = {}
    for name, tests in suites(plan,job).items():
        row = run_suite(job['files'], tests)
        require(row['status']=='FAIL' and row['failures']>0 and not row['errors']
                and not row['skipped'], 'invalid starter control')
        controls[name] = {k:row[k] for k in ('source','suite','ran','ids','subtests')}
    require(digest(preview(project))==expected, 'changed scope during lock')
    root.mkdir(parents=True, exist_ok=False)
    _write(root, 'approval', dict(scope=scope, scope_id=expected, source='operator',
                                reply=reply, at=timestamp(), baseline=controls))
    return dict(scope_id=expected, state='LOCKED')


def _measure(job, approval, files):
    require(digest(job['public'])==approval['baseline']['public']['suite'],
            'changed public tests before measurement')
    result = run_suite(files, job['public'], public_details=True)
    return fb.checked(result, files, job['public'], approval['baseline']['public'], public=True)


def _history(project, root):
    """Derive the next action by replaying sealed facts, without inference or candidate execution."""
    approved = _read(root, 'approval')
    scope = preview(project)
    plan, job = assignment(project)
    require(approved['source']=='operator' and approved['reply'].strip().casefold()=='yes'
            and digest(approved['scope'])==approved['scope_id']==digest(scope)
            and digest(plan)==scope['plan_id'], 'approval or scope changed')
    targeted = isinstance(project,Study)
    rows, steps, sources = [], {}, {}
    prior = evidence = None
    seen = {'intake.lock', 'approval.json', 'approval.seal'}

    def point(action, stage, payload=None):
        allowed = seen | ({'closed.json','closed.seal','grade.json','grade.seal'} if action=='CLOSE' else set())
        require({p.name for p in root.iterdir()} <= allowed, 'unexpected or incomplete history')
        state = dict(action=action, stage=stage, approval=digest(approved), steps=steps, charges=rows)
        if targeted:
            state['targeted'] = True
            if action=='CLOSE':
                for name in ('closed','grade'):
                    require((root/(name+'.json')).exists()==(root/(name+'.seal')).exists(),
                            'incomplete '+name+' record')
                require(not (root/'grade.json').exists() or (root/'closed.json').exists(),
                        'grade without closure')
        return state, payload

    def recorded(name):
        seen.update([name+'.json', name+'.seal'])
        return _read(root, name)

    for stage in ORDER:
        targeted_repair = targeted and stage=='repair'
        carried = targeted and stage=='draft' and scope['origin'] is not None
        if targeted_repair:
            selected = edit.route(scope['specialist'], evidence)
            try:
                pair = edit.request(job, rows, prior, evidence, selected)
            except edit.NoRoom:
                steps[stage] = dict(state='BUDGET_BLOCKED',route=selected)
                break
        else:
            try:
                pair = fb.request(job, stage, rows, prior, evidence)
            except ValueError as exc:
                if stage!='repair' or str(exc)!='insufficient room for repair request':
                    raise
                steps[stage] = dict(state='BUDGET_BLOCKED')
                break
        identity = dict(approval=digest(approved), previous=digest(steps), stage=stage, request=digest(pair[1]))
        if targeted_repair:
            identity.update(route=selected, timeout=pair[0]['timeout'])
        ticket = root/(stage+'.reserved')
        if carried:
            call = _read(project.baseline,'draft')
            require(digest(call)==scope['origin']['receipt'],'wrong carried source')
        else:
            if not ticket.exists():
                return point('GENERATE', stage, (pair, identity, sources))
            seen.add(ticket.name)
            require(digest(read(ticket))==digest(identity), 'wrong reservation')
            if targeted and not (root/(stage+'.seal')).exists():
                partial = root/(stage+'.json')
                proof = dict(reservation=digest(identity),partial=None)
                if partial.exists():
                    seen.add(partial.name)
                    proof['partial'] = digest(partial.read_bytes().hex())
                name = stage+'-interruption'
                if not (root/(name+'.json')).exists():
                    return point('INTERRUPTED',stage,proof)
                event = recorded(name)
                require(digest(event['proof'])==digest(proof) and event['reason'].strip(),
                        'changed interrupted call')
                steps[stage] = dict(state='INTERRUPTED', reservation=digest(identity), recovery=digest(event))
                break
            call = recorded(stage)
        if targeted_repair:
            candidate = edit.interpret(job,pair,call,rows,prior,evidence,selected)
        else:
            candidate = fb.interpret(job,stage,pair,call,rows,prior)
        step = steps[stage] = dict(state=candidate['state'], receipt=digest(call))
        if carried:
            step['carried_from'] = scope['origin']['closure']
        else:
            step['reservation'] = digest(identity)
        if targeted_repair:
            step.update(route=selected,timeout=pair[0]['timeout'],max_tokens=pair[0]['max_tokens'])
            if 'changes' in candidate:
                step['changes'] = candidate['changes']
        if candidate['state']!='INSPECTION':
            break
        prior = sources[stage] = candidate['files']
        step.update(subject=digest(prior), cause=candidate['cause'])
        label = stage+'-review'
        if not (root/(label+'.json')).exists():
            return point('REVIEW', stage, prior)
        review = recorded(label)
        require(review['approval']==digest(approved) and review['stage']==stage
                and review['subject']==step['subject'] and review['receipt']==step['receipt']
                and review['reviewer']=='independent-verifier' and review['rationale'].strip()
                and type(review['allow']) is bool, 'invalid inspection')
        step['inspection'] = digest(review)
        if not review['allow']:
            step['state'] = 'REFUSED'
            break
        name = stage+'-public'
        if not (root/(name+'.json')).exists():
            return point('PUBLIC', stage, prior)
        measured = recorded(name)
        require(measured['inspection']==step['inspection'], 'mismatched public check')
        evidence = measured['result']
        if carried:
            require(digest(evidence)==scope['origin']['measurement'],'carried observation changed')
        require(evidence['source']==digest(prior) and evidence['suite']==digest(job['public'])
                and evidence['status'] in ('FAIL','ERROR','PASS'), 'invalid public result')
        step.update(state='TESTED', public=digest(measured), status=evidence['status'])
        if evidence['status']=='PASS':
            break
    return point('CLOSE', stage, (approved, plan, job, sources))


def _at(project, root, action, stage=None):
    state, data = _history(project,root)
    require(state['action']==action and (stage is None or state['stage']==stage), 'wrong stage or action')
    return state, data


def generate(project, root, stage):
    with _guard(root):
        state, (pair, identity, sources) = _at(project,root,'GENERATE',stage)
        if stage=='repair':
            # Reproduce the measured public failure before spending the final allocation.
            _, job = assignment(project)
            observed = _measure(job, _read(root,'approval'), sources['draft'])
            require(digest(observed)==digest(_read(root,'draft-public')['result']), 'public failure changed')
        if 'route' in identity:
            choice=identity['route']
            runtime(name=choice['model'],manifest=choice['manifest'])
        else:
            runtime()
        fresh = _at(project,root,'GENERATE',stage)
        require(digest(fresh)==digest((state,(pair,identity,sources))), 'history or request changed at dispatch')
        profile, body = pair
        dump(root/(stage+'.reserved'), identity)
        call = timed_call(profile, body, stage, time.monotonic()+profile['timeout'])
        _write(root,stage,call)
        result, _ = _history(project,root)
        require(result['approval']==state['approval']
                and result['steps'][stage]['receipt']==digest(call), 'state changed during inference')
        return result


def inspect(project,root):
    with _guard(root):
        state, files = _at(project,root,'REVIEW')
        result = dict(stage=state['stage'], subject=digest(files), files=files)
        if 'changes' in state['steps'][state['stage']]:
            result['changes'] = state['steps'][state['stage']]['changes']
        return result


def review(project,root,stage,subject,allow,rationale):
    with _guard(root):
        state, files = _at(project,root,'REVIEW',stage)
        require(subject==digest(files) and rationale.strip() and type(allow) is bool,
                'review the exact source')
        row = dict(approval=state['approval'], stage=stage, subject=subject,
                   receipt=state['steps'][stage]['receipt'], reviewer='independent-verifier',
                   rationale=rationale, at=timestamp(), allow=allow)
        _write(root, stage+'-review', row)
        return row


def public(project,root,stage,*,trusted=False):
    require(trusted is True, 'trusted inspected code only')
    with _guard(root):
        state, files = _at(project,root,'PUBLIC',stage)
        _, job = assignment(project)
        approval = _read(root,'approval')
        result = _measure(job, approval, files)
        if 'carried_from' in state['steps'][stage]:
            require(digest(result)==approval['scope']['origin']['measurement'],
                    'public replay differs from original measurement')
        require(digest(_at(project,root,'PUBLIC',stage)[0])==digest(state), 'history changed during test')
        _write(root, stage+'-public', dict(inspection=state['steps'][stage]['inspection'], result=result))
        after, _ = _history(project,root)
        return dict(action=after['action'],stage=after['stage'],result=result)


def _closure(state):
    rows = state['charges']
    recorded = sum('receipt' in step or step['state']=='INTERRUPTED' for step in state['steps'].values())
    require(recorded,'no recorded draft')
    totals = None
    if rows and len(rows)==recorded:
        plan = fb.LIMITS
        if len(rows)>1:
            cap = rows[-1]['max_output']
            plan = edit.allocation(rows[:1],cap) if state.get('targeted') else fb.limits(dict(max_tokens=cap))
        totals = budget.charge(fb.ARM,rows,complete=False,limits=plan)
    return dict(state=state, measured=totals, meter_complete=totals is not None)


def close(project,root):
    with _guard(root):
        state, _ = _at(project,root,'CLOSE')
        record = _closure(state)
        _write(root,'closed',record)
        return record


def _failed(result):
    affected = result['failed_ids'] + result['error_ids']
    names = {name.split(' ')[0] for name in affected}
    require(names <= set(result['ids']), 'unknown failing test')
    return names


def grade(project,root,*,trusted=False):
    require(trusted is True, 'trusted inspected code only')
    with _guard(root):
        state, (approval, plan, job, sources) = _at(project,root,'CLOSE')
        seal = _read(root,'closed')
        require(digest(seal)==digest(_closure(state)), 'close the final outputs first')
        tests, broken = {}, {}
        for stage, step in state['steps'].items():
            if step['state']!='TESTED':
                continue
            files = sources[stage]
            result = _measure(job, approval, files)
            require(digest(result)==digest(_read(root,stage+'-public')['result']), 'public replay changed')
            tests[stage] = {'public':result}
        for stage in tests:
            files = sources[stage]
            for key, cases in suites(plan,job).items():
                if key!='public':
                    tests[stage][key] = fb.checked(run_suite(files,cases), files, cases, approval['baseline'][key])
            broken[stage] = {key+'/'+name for key,r in tests[stage].items() for name in _failed(r)}
        last = state['stage']
        verdict = 'INCONCLUSIVE'
        if last in tests and seal['meter_complete']:
            verdict = 'FAIL' if broken[last] else 'PASS'
        common = len(tests)==2
        diagnosis = 'NOT_REQUESTED'
        if 'repair' in state['steps']:
            cause = state['steps']['repair'].get('cause')
            diagnosis = 'RECORDED_UNVERIFIED' if cause and cause.strip() else 'MISSING'
        report = dict(diagnosis=diagnosis, scope_id=approval['scope_id'], closed=digest(seal), measured=seal['measured'],
                      tests=tests, result=verdict,
                      restored=sorted(broken['draft']-broken['repair']) if common else [],
                      regressions=sorted(broken['repair']-broken['draft']) if common else [])
        require(digest(_at(project,root,'CLOSE')[0])==digest(state)
                and digest(_read(root,'closed'))==digest(seal), 'history changed during grading')
        if state.get('targeted'):
            report['comparable']=common
            if not common:
                report['restored']=report['regressions']=None
            report['terminal_state']=state['steps'][last]['state']
        _write(root,'grade',report)
        return report


def interrupt(project,root,stage,reason):
    """The cooperative lock prevents closing an active call."""
    require(isinstance(project,Study) and reason.strip(), 'state why recovery is needed')
    with _guard(root):
        _, proof = _at(project,root,'INTERRUPTED',stage)
        _write(root,stage+'-interruption',dict(at=timestamp(),proof=proof,reason=reason))
        return _at(project,root,'CLOSE')[0]


def status(project,root):
    with _guard(root):
        state, payload = _history(project,root)
        if state['action']=='GENERATE':
            profile,body = payload[0]
            state.update(model=profile['model'], seconds=profile['timeout'],
                         max_output=profile['max_tokens'], prompt_bound=model.bound(body),
                         route=payload[1].get('route'))
        if state['action']=='CLOSE' and (root/'closed.json').exists():
            record=_read(root,'closed')
            require(digest(record)==digest(_closure(state)), 'changed closure')
            state['action']='GRADE'
            if (root/'grade.json').exists():
                grade_record=_read(root,'grade')
                require(grade_record['closed']==digest(record), 'wrong grade')
                state.update(action='FINISHED', result=grade_record['result'])
        return state


def main(argv=None, *, targeted=False):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, default=PROJECT)
    if targeted:
        parser.add_argument('--baseline',type=Path,help='closed 0.4.5 evidence to charge as the draft')
        parser.add_argument('--route',type=Path,help='optional approved local specialist rule')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('preview')
    for cmd in ('lock','generate','inspect','review','public','close','grade'):
        p = sub.add_parser(cmd)
        p.add_argument('root',type=Path)
        if cmd=='lock':
            p.add_argument('--scope-id',required=True)
            p.add_argument('--reply',required=True)
            p.add_argument('--trusted-fixture',action='store_true',required=True)
        if cmd in ('generate','review','public'):
            p.add_argument('stage',choices=ORDER)
        if cmd=='generate':
            p.add_argument('--live-local',action='store_true',required=True)
        if cmd=='review':
            p.add_argument('subject')
            p.add_argument('decision',choices=('allow','refuse'))
            p.add_argument('--rationale',required=True)
        if cmd in ('public','grade'):
            p.add_argument('--trusted-code',action='store_true',required=True)
    if targeted:
        sub.add_parser('status').add_argument('root',type=Path)
        p=sub.add_parser('interrupt')
        p.add_argument('root',type=Path)
        p.add_argument('stage',choices=ORDER)
        p.add_argument('--reason',required=True)
    a = parser.parse_args(argv)
    if targeted:
        a.project=Study(a.project,a.baseline,a.route)
    try:
        if a.command=='preview':
            scope = preview(a.project)
            result = dict(scope=scope,scope_id=digest(scope),status='AWAITING_CONFIRMATION')
        else:
            where = (a.project, a.root)
            commands = dict(lock=lambda:lock(*where,a.scope_id,a.reply),
                            generate=lambda:generate(*where,a.stage), inspect=lambda:inspect(*where),
                            review=lambda:review(*where,a.stage,a.subject,a.decision=='allow',a.rationale),
                            public=lambda:public(*where,a.stage,trusted=a.trusted_code),
                            close=lambda:close(*where), grade=lambda:grade(*where,trusted=a.trusted_code))
            if targeted:
                commands.update(status=lambda:status(*where),
                                interrupt=lambda:interrupt(*where,a.stage,a.reason))
            result = commands[a.command]()
        print(json.dumps(result,indent=2))
        return int((a.command=='grade' and result['result']!='PASS')
                   or (a.command=='generate' and result['action']!='REVIEW'))
    except (KeyError,IndexError,ValueError,TypeError,AttributeError,OSError) as exc:
        print('Feedback stopped', str(exc), file=sys.stderr)
        return 2


if __name__=='__main__':
    raise SystemExit(main())
