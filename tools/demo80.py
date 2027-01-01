"""Offline controls for the WAV project. Trusted fixture names cannot dispatch Ollama."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from aura import dialogue, manager, worker
from aura.engineering import require
from tools import wav80 as w, workflow64

CONFIG = dict(kind='custom',model='fixture80',adapter='tools.demo80:provide')
REFERENCE = {
    w.A:'def channel_samples(samples, channels, channel):\n    return samples[channel::channels]',
    w.B:'def rail_frames(samples):\n    return [i for i, v in enumerate(samples) if v in (-32768,32767)]',
    w.C:'DIAGNOSIS = '+json.dumps(w.GOLD),
    w.D:'def scan_rails(samples, channels):\n    return [rail_frames(channel_samples(samples,channels,k)) for k in range(channels)]'}


def provide(packet,profile):
    require(profile['kind']=='custom' and profile['model']=='fixture80','fixture only')
    home=Path(os.environ['AURA_WORKFORCE']).parent
    if packet['ticket']=='planning-only':
        return dict(ticket=packet['ticket'],files={'plan.json':json.dumps(dict(answers=['PCM16']))})
    name,=packet['files']
    manager.dump(home/(name+'.json'),packet)
    answer=dialogue.read(home/'answers.json')[name[:-3]]
    return dict(ticket=packet['ticket'],files={name:answer})


def trial(home,answers=None):
    w.create_project(home/'project')
    manager.dump(home/'answers.json',REFERENCE if answers is None else answers)
    with workflow64._local(home) as store:
        w.enrol(home,store,CONFIG)
        q=w.begin(home,store,fixture=True)
        for k,n in w.NAMES.items():
            manager.dispatch(home/'run')
            dest=home/'run/proposals'/(k+'-1.json')
            worker.generate(q,q.snapshot(),k,CONFIG,dest,profile=w.PROFILE)
            answer=dialogue.read(dest)
            handle=q.submit(k,answer,worker='provider-'+k)
            res=q.check(k,'quality',handle)
            if res['status']!='PASS':
                return dict(blocked=k,check=res)
        return w.finish(home,q)


if __name__=='__main__':
    with TemporaryDirectory() as tmp:
        home=Path(tmp)
        result=trial(home)
        print('Public packet sizes', [(p.name,p.stat().st_size) for p in home.glob('*.py.json')])
        print(result)
