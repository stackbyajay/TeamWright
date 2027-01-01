"""Offline supervision exercise using two distinct missions and inspected PCM fixtures."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from aura import design, dialogue, manager, routing
from aura.engineering import digest, require
from aura.pool import run_wave
from aura.progress import progress
from aura.queue import Queue
from tools.check_supervision47 import NEEDS, expected, setup


def scenario():
    spec = dialogue.read(ROOT/'docs/capacity/vibration.json')
    result = design.preview(spec)
    capacity = result['recommendation']['capacity']
    rows = {name:row['comparisons']['local_coder'] for name,row in capacity['tasks'].items()}
    require(result['status']=='NEEDS_REVISION' and not result['dispatched']
            and [k for k,v in rows.items() if v['status']=='FIT']==['b'], 'timing scenario changed')
    return dict(status=result['status'], loaded_model=False,
                estimated_ms={k:v['forecast_ms'] for k,v in rows.items()},
                feasible_output={k:v['feasible_output_tokens'] for k,v in rows.items()})


def fixture(folder):
    project, cfg = setup(folder, broken=True)
    spec = dialogue.read(project/'design.json')
    profiles = spec['routing']['profiles']
    # The first assignment uses the faster validation worker with a known defect.
    # A second worker returns the reviewed reference. A third cannot fit the deadline.
    with cfg.open('a') as stream:
        for name in ('alternate','too_slow'):
            config = dict(kind='custom',model=name,adapter='tools.check_supervision47:offline')
            profiles[name] = routing.describe(config, ['validate'])
            print('[profiles.'+name+']',file=stream)
            for k,v in config.items():
                print(k,'=',json.dumps(v),file=stream)
    speeds = dict(validation=20000, alternate=15000, too_slow=1000)
    records = {k:dict(fingerprint=v['fingerprint'],source='fixture',startup_ms=1000,
                      prompt_milli_tps=100000,output_milli_tps=speeds.get(k,20000),
                      timeout_seconds=60,max_output_tokens=512)
               for k,v in profiles.items()}
    spec['limits']['total_output_tokens'] = 6*512
    spec['capacity'] = dict(max_parallel_calls=2, reserve_ms=2000, profiles=records,
                            demand={m:dict(prompt_tokens=500,output_tokens=200) for m in NEEDS})
    (project/'design.json').write_text(json.dumps(spec))
    return project, cfg


def execute(run, cfg, *, broken):
    trusted = expected()
    if broken:
        trusted['capture_limits.py'] = 'def limits(max_clips, max_missing):\n    return max_clips, max_missing\n'
    queue = Queue(run/'run.db')
    waves = []
    for _ in NEEDS:
        result = run_wave(run,None,routing_file=cfg)
        if not result:
            break
        waves.append(sorted(result))
        require(all(v=='AWAITING_INSPECTION' for v in result.values()), 'unexpected worker outcome')
        for key in sorted(result):
            proposed = dialogue.read(run/'proposals'/(key+'-1.json'))
            name, = proposed['files']
            require(proposed['files']=={name:trusted[name]}, 'refusing unreviewed proposal')
            handle = queue.submit(key,proposed,worker='provider-'+key)
            verdict = queue.check(key,'quality',handle)
            require(verdict['status']==('FAIL' if broken and key=='b' else 'PASS'),'unexpected verdict')
    state = queue.snapshot()
    calls = [row['task'] for row in state['events'] if row['action']=='PICKUP']
    require(sorted(calls)==list('abcd' if broken else 'abcdef'),'missing or repeated work')
    return waves, progress(run)['supervision']['recovery']


def exercise(folder):
    project, cfg = fixture(folder)
    first = folder/'first'
    initial = dialogue.begin(first, project)
    require(initial['status']=='AWAITING_CONFIRMATION' and not (first/'run.db').exists(), 'initial approval')
    dialogue.respond(first,'yes',fixture=True)
    before, issue = execute(first,cfg,broken=True)
    case, = issue['cases']
    require(issue['integration_gate']=='WITHHELD' and issue['retained']==list('acd')
            and case['cause']=='IMPLEMENTATION_FAILED' and case['task']=='b'
            and case['blocked']==['e','f'] and case['alternatives']==['alternate'], 'wrong recovery proposal')
    old = Queue(first/'run.db')
    stopped = digest(old.snapshot())
    require(not run_wave(first,None,routing_file=cfg), 'spent job reissued')
    revised = shutil.copytree(project,folder/'revised')
    spec = dialogue.read(revised/'design.json')
    # A separate offer removes the failed profile. It does not change the original approval.
    del spec['routing']['profiles']['validation']
    del spec['capacity']['profiles']['validation']
    spec['capacity']['max_parallel_calls'] = 1
    (revised/'design.json').write_text(json.dumps(spec))
    second = folder/'second'
    offer = dialogue.replan(first,second,project=revised)
    require(offer['status']=='AWAITING_CONFIRMATION' and not (second/'run.db').exists()
            and offer['staffing']['cap']==1 and offer['revision']['previous_attempts']==4
            and offer['recommendation']['routing']['assignments']['b']['profile']=='alternate',
            'approval or reassignment changed')
    dialogue.respond(second,'yes',fixture=True)
    after, ready = execute(second,cfg,broken=False)
    require(ready['integration_gate']=='READY' and all(len(w)==1 for w in after),'unsafe readiness')
    q = Queue(second/'run.db')
    require(q.join('quality')['status']=='PASS','combined checks failed')
    manager.export(second)
    records = routing.qualify(revised,second,trusted=True)
    complete = progress(second)['supervision']['recovery']
    require(complete['integration_gate']=='COMPLETE' and len(records)==6
            and all(r['mode']=='FIXTURE' for r in records) and digest(old.snapshot())==stopped,
            'failed replay, changed original, or false live credit')
    return dict(result='PASS', live_calls=0, archived_scenario=scenario(),
                first=dict(waves=before,gate=issue['integration_gate'],preserved=issue['retained'],
                           incident=case,original_unchanged=True),
                new_offer=dict(approval='separate simulated decision',prior_approvals_inherited=0,
                               profile='alternate',waves=after,before_join=ready['integration_gate'],
                               after_join=complete['integration_gate'],fixture_qualifications=len(records)))


if __name__ == '__main__':
    with TemporaryDirectory() as tmp:
        print(json.dumps(exercise(Path(tmp)),indent=2))
