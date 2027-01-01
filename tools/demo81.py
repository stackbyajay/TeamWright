"""Explicit offline fixtures exercise the prediction gate without impersonating Ollama."""
from aura import wav_worker81 as adapter
from aura.engineering import require
from tools import demo80, wav80 as w

def provide(packet,profile):
    require(profile==(dict(adapter.FIXTURE,timeout=120) if packet.get('ticket')=='planning-only' else adapter.FIXTURE),'only the offline fixture is supported')
    if packet.get('ticket')=='planning-only':
        return dict(ticket='planning-only',files={'plan.json':'{"answers":["PCM16"]}'})
    key=packet['role']
    n=w.NAMES[key]
    if key=='c':
        if packet.get('measured'):
            if packet['turn']==1:
                return dict(w.GOLD,cause='A',prediction=[[2],[0,2]],rule='i')
            return dict(w.GOLD,prediction=[[2],[1,5]],rule='channel + channels * i')
        if packet['turn']==1:
            return dict(block=1,local=2,expected=0,cause='B',probe=1,prediction=[[0,2],[1]])
        return dict(w.GOLD,prediction=[[2],[1,5]])
    if key=='a' and packet['turn']==1:
        return {n+'.py':'def channel_samples(samples, channels, channel):\n    return samples[channel::(channels * 2)]'}
    return {n+'.py':demo80.REFERENCE[n]}
