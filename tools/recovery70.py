"""Separate follow-up after the rejected checker. No second tool request."""
from pathlib import Path
import sys
import subprocess
import tempfile
import time
from aura import minimality70, tools70 as t
from aura.engineering import digest,require
from tools import trial70 as trial
from tools.trace66 import read,write,sha

BASE='d25adf405bedbe48ec795ef444c94593c4992b6f3a22d967e02cdad2fa29e2e8'
EXTRA='62bf863f99b62a34851b4f9ce70acb50cb74159cda00c893b1809d995bfab609'


def contract():
    return dict(parent=BASE, profile=trial.CONFIG, workflow=digest(trial.plan()), roles=trial.CALLS[1:],
                tool='deterministic, exact coverage and infeasible predecessor', tool_model_requests=0,
                max_new_requests=4, max_combined_requests=5, auxiliary_verifier=EXTRA,
                mode='post_failure_recovery', no_retries=True,
                scoring='No autonomous tool credit. Retain E9 and T4 thresholds for joined outputs and transfer.')


def seed(main):
    previous=read(main/'summary.json')
    require(digest(previous)==BASE==read(main/'closed.json')['summary']
            and previous['state']=='BLOCKED' and not any((main/x).exists() for x in trial.CALLS[1:]),
            'expected the closed one-request failure')
    packet=trial.manifest(trial.plan())['jobs']['tool']
    value,status=trial.ask(None,'tool',packet,None,main)
    require(status=='OK' and value==(main/'proposed/tool.txt').read_text() and
            read(main/'checks/tool.json')['status']=='FAIL','wrong diagnostic provenance')
    return minimality70.recover(t.SCHEMA,value)


def extra(base, path):
    table=base/'ADMISSION.sha256'
    require(sha(table)==EXTRA, 'unrecognized auxiliary checker')
    for row in table.read_text().splitlines():
        h,name=row.split()
        require(sha(base/name)==h,'grade inputs changed')
    raw=subprocess.check_output([sys.executable,'-IBS',str(base/'admit.py'),'--tool',str(path)],timeout=30)
    report=trial.providers._decode(raw)
    require(report['status']=='PASS' and report['passed']==report['total']==28190,'second check failed')
    return report


def run(main, home, replay=None):
    require(digest(read(main/'plan.json'))==digest(trial.plan()),'plan mismatch')
    base=main.parent/'validation'
    write(home/'protocol.json',contract())
    write(home/'plan.json',trial.plan())
    recovery=seed(main)
    write(home/'derivation.json',recovery)
    trial.create(home/'derived.txt',recovery['result'])
    write(home/'secondary.json',extra(base/'reviewB',home/'derived.txt'))
    used=[]
    def dispatch(role,packet,release):
        if role=='tool':
            # The queue records OK for a successful local builder. The provider
            # journal and derivation identify this role as deterministic.
            return recovery['result'],'OK'
        require(role in contract()['roles'] and role not in used and len(used)<4,'unreserved repair')
        used.append(role)
        return trial.ask(home,role,packet,release,replay)
    result=trial.execute(home,base/'independent',dispatch)
    write(home/'counts.json',dict(roles=used, new_requests=len(used), combined_requests=len(used)+1,
                                  tool_model_requests_here=0))
    return result


def collect(main,*,approval):
    require(approval==digest(contract()),'wrong recovery scope')
    home=main/'recovery'
    home.mkdir()
    write(home/'lock.json',dict(approval=approval,started_ns=time.time_ns()))
    result=run(main,home)
    write(home/'closed.json',dict(summary=digest(result),ended_ns=time.time_ns()))
    print(result['state'])


def replay(main):
    recorded=main/'recovery'
    require(read(recorded/'lock.json')['approval']==digest(contract()),'wrong approval')
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        result=run(main,root,recorded)
        require(read(recorded/'closed.json')['summary']==digest(result),'summary mismatch')
        def artifacts(path):
            omit={'events.json','run.db','lock.json','closed.json'}
            return {str(f.relative_to(path)):sha(f) for f in path.rglob('*') if f.is_file()
                    and f.name not in omit and f.relative_to(path).parts[0] not in trial.CALLS}
        require(artifacts(root)==artifacts(recorded),'recovery changed')
        print(result['state'])


if __name__=='__main__':
    replay(Path(sys.argv[1]))
