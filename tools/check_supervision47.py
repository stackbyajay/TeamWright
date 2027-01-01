"""Offline qualification with canned sources, real worker processes and an independent rerun."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from aura import dialogue, manager, routing
from aura.engineering import digest, require
from aura.pool import run_wave
from aura.progress import progress
from aura.queue import Queue

FIXTURE = ROOT/'tests/fixtures/delegation'
PIN = '32b56d2695243131b3240ccd84b1078aacb05a418b7577986134d8f3511202f2'
NEEDS = {'capture_frames': ['decode'], 'capture_limits': ['validate'],
         'pcm_clipping': ['audio'], 'sequence_gaps': ['audio'],
         'capture_grade': ['policy'], 'capture_report': ['policy']}


def expected():
    files = {str(k.relative_to(FIXTURE)): k.read_text() for k in sorted(FIXTURE.rglob('*')) if k.is_file()}
    require(digest(files)==PIN, 'inspect the changed exercise before replay')
    return {m+'.py':files['reference/'+m+'.py'] for m in NEEDS}


def offline(packet, profile):
    """Only these exact frozen answers can reach the test execution below."""
    name, = packet['files']
    answer = expected()[name]
    if profile['model']=='broken-validation':
        answer = 'def limits(max_clips, max_missing):\n    return max_clips, max_missing\n'
    return dict(ticket=packet['ticket'], files={name:answer})


def setup(folder, broken=False, records=None):
    p = folder/'exercise'
    shutil.copytree(FIXTURE,p)
    cfg = folder/'profiles.toml'
    choices = {'signals':['decode','audio'], 'validation':['validate'], 'reporting':['policy']}
    rule = dict(needs=NEEDS,profiles={},records=records or [])
    with cfg.open('x') as f:
        for profile, skills in choices.items():
            model = 'broken-validation' if broken and profile=='validation' else profile
            settings = dict(kind='custom',model=model,adapter='tools.check_supervision47:offline')
            rule['profiles'][profile] = routing.describe(settings, [] if records else skills)
            print('[profiles.'+profile+']',file=f)
            for k,v in settings.items():
                print(k,'=',json.dumps(v),file=f)
    spec=dialogue.read(p/'design.json')
    spec['routing']=rule
    (p/'design.json').write_text(json.dumps(spec))
    return p, cfg


def exercise(folder, *, broken=False):
    sources = expected()
    p,cfg = setup(folder, broken)
    root = folder/'run'
    preview = dialogue.begin(root,p)
    require(preview['status']=='AWAITING_CONFIRMATION' and not (root/'run.db').exists(), 'approval gate')
    dialogue.respond(root,'yes',fixture=True)
    waves = []
    for _ in range(len(NEEDS)):
        # Each invocation rereads persisted state.
        outcome = run_wave(root,None,routing_file=cfg)
        if not outcome:
            break
        waves.append(sorted(outcome))
        require(all(s=='AWAITING_INSPECTION' for s in outcome.values()), 'wave failed')
        require(not run_wave(root,None,routing_file=cfg), 'duplicate work on repeated invocation')
        for key in sorted(outcome):
            q = Queue(root/'run.db')
            proposal = dialogue.read(root/'proposals'/(key+'-1.json'))
            name, = proposal['files']
            text = sources[name]
            if broken and name=='capture_limits.py':
                text = 'def limits(max_clips, max_missing):\n    return max_clips, max_missing\n'
            require(proposal['files']=={name:text}, 'unexpected mock proposal, refusing execution')
            handle=q.submit(key,proposal,worker='provider-'+key)
            result=q.check(key,'quality',handle)
            expected_status = 'FAIL' if broken and key=='b' else 'PASS'
            require(result['status']==expected_status,'unexpected '+key+' outcome')
    q=Queue(root/'run.db')
    if not broken:
        require(q.join('quality')['status']=='PASS','join failed')
        manager.export(root)
        records=routing.qualify(p,root,trusted=True)
        require(len(records)==6 and all(r['mode']=='FIXTURE' for r in records),'qualification drift')
        future,_=setup(folder/'follow-up', records=records)
        planned=dialogue.begin(folder/'next-preview',future)['recommendation']['routing']
        require(all(a['mode']=='FIXTURE' and a['evidence'] for a in planned['assignments'].values()),
                'fixture credit drift')
    report=progress(root)['supervision']
    state=q.snapshot()
    pickups=[e['task'] for e in state['events'] if e['action']=='PICKUP']
    require(sorted(pickups)==list('abcd' if broken else 'abcdef'), 'wrong pickup count')
    require(not report['evidence_gaps'], 'unexpected gaps')
    if broken:
        require(state['state']=='BLOCKED' and set(report['preserved'])==set('acd')
                and report['integration']['status']=='NOT_TESTED'
                and report['new_approval_required'] and report['tasks']['b']['hidden']=='NOT_TESTED'
                and any(row.get('task')=='b' and set(row['blocked_descendants'])==set('ef')
                        for row in report['escalations']), 'failure isolation or escalation failed')
    else:
        require(state['state']=='READY_FOR_REVIEW' and len(report['preserved'])==6
                and report['integration']['status']=='PASS','incomplete verification')
    return dict(waves=waves, pick_ups=len(pickups), state=state['state'], preserved=sorted(report['preserved']),
                profiles={k:row['assignment']['profile'] for k,row in report['tasks'].items()},
                blocked_by_b=list('ef') if broken else [], integration=report['integration']['status'],
                qualified_fixture_records=0 if broken else len(records),
                available_handoffs=sum(h['source'] is not None for h in report['handoffs']),
                consumed_handoffs=sum(h['producer'] in dialogue.read(
                    root/'receipts'/(h['consumer']+'-1.json'))['handoffs']
                    for h in report['handoffs'] if h['consumer'] in pickups))


if __name__=='__main__':
    with TemporaryDirectory() as tmp:
        folder=Path(tmp)
        isolated=exercise(folder/'isolated',broken=True)
        complete=exercise(folder/'complete')
        print(json.dumps(dict(result='PASS', transport='offline fixture', live_model_calls=0,
                              exercise=PIN, isolated=isolated, complete=complete),indent=2))
