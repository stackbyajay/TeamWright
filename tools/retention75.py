"""Post-trial queue replay using original evidence. No inference, repair or benchmark credit."""
from pathlib import Path
import sys
import json
import tempfile
from aura import investigation75 as h, evidence75 as current
from aura.engineering import require,digest
from tools import trial75 as t
from tools.trace66 import read


def review(main):
    summary=read(main/'summary.json')
    require(digest(summary)==read(main/'closed.json')['summary'],'changed summary')
    base=main.parent/'validation/independent'
    data=t.prepare(main,base)
    report={}
    for d,order in h.ORDER.items():
        rows,probe=data[d]
        first,_=t.ask(main,d+'_initial',h.request(d,'initial',rows),dict(domain=d,public=rows),None)
        for p in order:
            prefix=d+'_'+p
            panel=h.investigate(d,p,rows,lambda x:t.oracle(base,d,inputs=[x])['rows'][0])
            require(digest(panel)==digest(read(main/'investigations'/(prefix+'.json'))),'different measurements')
            prior=first['choice']
            link=dict(domain=d,public=rows,investigation=digest(panel),prior=prior)
            revision,_=t.ask(main,prefix+'_diagnosis',h.request(d,'diagnosis',rows,panel=panel,prior=prior),link,None)
            observed=summary['diagnoses'][prefix+'_diagnosis']
            old=h.adjudicate(d,prior,revision,panel)
            require(digest(old)==digest({k:observed[k] for k in old}),'changed live result')
            revised=current.resolve(d,prior,revision,panel)
            entry=dict(live_status=old['status'],live_verified=old['verified'],
                       replay_status=revised['status'],replay_verified=revised['verified'],handoffs={})
            report[prefix]=entry
            if old==revised:
                continue
            require(not old['verified'] and revised['verified'] and prior==revision['choice']
                    and revised['status']=='CONFIRMED','unearned change')
            for arm in ('ai','hybrid'):
                with tempfile.TemporaryDirectory() as tmp:
                    role=prefix+'_'+arm
                    q,_,ticket=t.new_lane(Path(tmp),d,p,arm,rows,probe)
                    t.handoff(q,role,'investigate',ticket,panel)
                    next_ticket=t.begin(q,role,'diagnose')
                    receipt=current.record(q,d,prior,revision)
                    t.handoff(q,role,'diagnose',next_ticket,receipt)
                    t.begin(q,role,'repair')
                    request=current.repair_request(q,d,arm,rows)
                    entry['handoffs'][arm]=digest(h.providers._decode(request))
                    q.cancel()
    return dict(model_calls=0,repairs=0,decisions=report)


if __name__=='__main__':
    print(json.dumps(review(Path(sys.argv[1])),sort_keys=True,indent=2))
