"""Build sealed, offline TeamWright assessment packets. No model or network adapter."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from aura import assignments813 as tasks, oracles813 as checks, protocol813 as gate
from aura.engineering import digest, require
from aura.reference812 import MODEL, INPUT, OUTPUT, INPUT_PRICE, OUTPUT_PRICE, MAX_STAGE

ROOT = Path(__file__).resolve().parents[1]
# Keep these scoring anchors outside the worker packet. For a multi-line fault the alternate entry is a
# valid location only if the predictions and both causal readings also pass.
LINES = {
    'audio-01': (2,), 'audio-02': (2,), 'audio-03': (2,), 'audio-04': (2,),
    'state-01': (8,), 'state-02': (2,), 'state-03': (2,), 'state-04': (2,),
    'bitmasks-01': (2,), 'bitmasks-02': (2,), 'bitmasks-03': (2,), 'bitmasks-04': (2,),
    'timing-01': (2,), 'timing-02': (2,), 'timing-03': (2,), 'timing-04': (2,),
    'boundaries-01': (2,), 'boundaries-02': (2,), 'boundaries-03': (2,), 'boundaries-04': (2,),
}
CATEGORIES = ('audio','state','bitmasks','timing','boundaries')
PROFILE = dict(model=MODEL, thinking='medium', tier='standard', max_input=INPUT,
               max_output_with_thinking=OUTPUT, retries=0, tools=[], history=False,
               timeout_seconds=600, input_usd_per_million=INPUT_PRICE,
               output_usd_per_million=OUTPUT_PRICE, calls_per_stage=1)
# Distinct roles are slots, not identities or evidence of staffing.
SLOTS = {k:'slot-'+k for k in ('lead','diagnostician','reader1','reader2','developer','verifier')}
DIAGNOSE = ('Diagnose only. No corrections, hints or code. Return JSON with line (1-based faulty '
            'statement, or the action with missing state update), actual and expected (two '
            'complete results in A then B order under the code and the contract respectively), '
            'distinguishing (A or B, where the supplied program contradicts the rival), '
            'and cause (mechanism and consequence).')
REPAIR = ('Return JSON with a single source string containing the complete minimally repaired '
          'Python solve function. Keep the original signature. Use only plain Python operations '
          'and built-ins. No imports, I/O, external dependencies or additional top-level statements.')


def pins():
    files = ('aura/assignments813.py','aura/protocol813.py','aura/reference812.py',
             'aura/engineering.py','tools/qualify813.py')
    return dict(revision=digest({name:sha256((ROOT/name).read_bytes()).hexdigest() for name in files}),
                oracle=sha256(Path(checks.__file__).read_bytes()).hexdigest(),
                environment=digest(dict(profile=PROFILE,runtime='offline-preparation-only')))


def packet(task, stage):
    """Only public fields. A caller must never send the operator plan or the private key."""
    data = gate.developer_input(task)
    if stage == 'diagnose':
        data['probes'] = task['probes']
        data['rival'] = checks.rival_description(task['id'])
        return dict(instruction=DIAGNOSE,task=data)
    require(stage=='repair','unknown stage')
    return dict(instruction=REPAIR,task=data)


def private_plan(task, row, keys):
    tag=task['id']
    lines=LINES[tag]
    probes=dict(checks.probe_key(tag),line=lines[0],distinguishing=checks.distinguishing_probe(tag))
    # The exact diagnostic task includes the rival, present only in this role's input.
    diagnostic=packet(task,'diagnose')['task']
    return gate.freeze(diagnostic,row,probes,roles=SLOTS,also_lines=lines[1:],**keys)


def cost_policy(count):
    require(type(count) is int and count in (10,20), 'invalid panel')
    return dict(currency='USD before tax', authorized_microusd=0, calls_at_most=2*count,
                first_stage_limit_microusd=MAX_STAGE, maximum_microusd=2*count*MAX_STAGE,
                example_projection_microusd=count*(2000*INPUT_PRICE+3600*OUTPUT_PRICE),
                double_output_scenario_microusd=count*(2000*INPUT_PRICE+7200*OUTPUT_PRICE))


def prepare():
    tasks_by_id={t['id']:t for t in tasks.public_tasks()}
    baselines=checks.audit()
    rows={r['id']:r for r in baselines}
    require(len(rows)==len(baselines)==len(tasks.public_tasks())==20 and
            set(tasks_by_id)==set(rows)==set(LINES),'task set mismatch')
    keys=pins()
    panels=[]
    for number,indices in enumerate(((1,2),(3,4)),1):
        entries=[]
        for index in indices:
            for name in CATEGORIES:
                tag=f'{name}-{index:02d}'
                task=tasks_by_id[tag]
                plan=private_plan(task,rows[tag],keys)
                diag=packet(task,'diagnose')
                repair=packet(task,'repair')
                current=gate.context(diag['task'],**keys)
                require(plan['repair_input']==digest(repair['task']) and
                        gate.replay(plan,[],current=current)['status']=='NEW','unready task')
                entries.append(dict(id=tag,category=task['category'],baseline=rows[tag],
                                    diagnosis_packet=digest(diag),repair_packet=digest(repair),
                                    plan=digest(plan)))
        require(Counter(r['category'] for r in entries)=={c:2 for c in CATEGORIES},'unbalanced panel')
        panels.append(dict(panel=number,assignments=entries,commitment=digest(entries)))
    totals={k:sum(r[k] for r in baselines) for k in
            ('total','original_passes','original_failures','independent_controls')}
    return dict(version='0.8.13',date='2027-01-01',mode='OFFLINE_ONLY',live_status='NOT_RUN',
                live_attempts=0,live_success_rate=None,paid_calls=0,profile=PROFILE,components=keys,
                milestones=dict(assignments=20,minimum_diagnoses=17,minimum_repairs=16,
                                accepted_regressions=0,false_approvals=0,duplicates=0,premature=0),
                ten_task_budget=cost_policy(10),twenty_task_budget=cost_policy(20),
                totals=totals,panels=panels)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task',choices=sorted(LINES))
    parser.add_argument('--stage',choices=('diagnose','repair'))
    args=parser.parse_args()
    if bool(args.task)!=bool(args.stage):
        parser.error('select both a task and one stage')
    result=(packet(next(t for t in tasks.public_tasks() if t['id']==args.task),args.stage)
            if args.task else prepare())
    print(json.dumps(result,sort_keys=True,indent=2,allow_nan=False))


if __name__=='__main__':
    main()
