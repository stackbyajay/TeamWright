"""Exercise real queue transitions with two existing, trusted offline test adapters."""
import json
import shutil

from aura import allocate, delegate, dialogue, manager, onboarding, routing, worker, workforce
from aura.engineering import require
from aura.queue import Queue
from tests import test_workforce50 as demo


def study():
    case = demo.Workforce()
    try:
        case.setUp()
        case.switch('incorrect')
        case.induct()
        configs = {demo.MEMBER:case.config, 'second':dict(case.config, model='reference')}
        with workforce.connection(case.store, write=True) as db:
            workforce.enrol(db,demo.PROJECT,'second',routing.describe(configs['second'],['counting']))
        proof = onboarding.check(case.store,demo.PROJECT,'second',configs['second'],approved=True)
        require(proof['status']=='PASS','fixture induction failed')

        def stage(label, parent=None):
            project = shutil.copytree(demo.SOURCE, case.home/(label+'-project'))
            run = case.home/label
            spec = dialogue.read(project/'design.json')
            spec['routing'] = dict(needs={c['module']:['counting'] for c in spec['contracts']})
            with workforce.connection(case.store) as db:
                planned = allocate.prepare(db,demo.PROJECT,spec)
            (project/'design.json').write_text(json.dumps(planned))
            offer = (dialogue.begin(run,project) if parent is None else
                     dialogue.replan(parent,run,project=project))
            require(offer['status']=='AWAITING_CONFIRMATION' and not (run/'run.db').exists(),
                    'expected a fresh discussion without an execution ticket')
            evidence = offer['recommendation']['delegation']
            dialogue.respond(run,'yes',fixture=True)
            q = Queue(run/'run.db')
            traces = []
            for _ in range(len(spec['contracts'])+1):
                board = delegate.step(run)
                names = board['awaiting_pickup']
                if not names:
                    break
                wave = {}
                for task in names:
                    employee = board['tasks'][task]['profile']
                    path = run/'proposals'/(task+'-1.json')
                    worker.generate(q,q.snapshot(),task,configs[employee],path,profile=employee)
                    handle = q.submit(task,dialogue.read(path),worker='provider-'+task)
                    wave[task] = dict(profile=employee,review=q.check(task,'quality',handle)['status'])
                traces.append(wave)
            if board['recovery']['integration_gate']=='READY':
                require(q.join('quality')['status']=='PASS','failed fixture integration')
                manager.export(run)
                board = delegate.step(run)
            return q,dict(state=board['state'], stages=traces, policy=evidence,
                          integration=board['integration'], recovered=board['recovery']['retained'],
                          cases=board['recovery']['cases'], scope=offer['status'],
                          approval_source=q.snapshot()['plan']['scope']['agreement']['source'])

        old, failed = stage('first')
        require(failed['state']=='BLOCKED' and failed['recovered']==['b'], 'expected isolated failure')
        frozen = old.snapshot()
        case.capture(old)
        new, revised = stage('second', old.path.parent)
        require(old.snapshot()==frozen and revised['state']=='READY_FOR_REVIEW'
                and new.snapshot()['plan']['scope']['revision']['parent_mission']==frozen['id'],
                'the old plan must remain closed and the revised mission must integrate')
        return dict(mode='OFFLINE_FIXTURE', live_model_calls=0, initial=failed, revised=revised,
                    original_unchanged=True, fresh_confirmation=True)
    finally:
        case.doCleanups()


if __name__=='__main__':
    print(json.dumps(study(),indent=2))
