"""Offline replay by default. Only collect() can start the bounded local experiment."""
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from aura import feedback71 as f, providers, allocate, worker, tools70 as lang
from aura.queue import Queue
from aura.engineering import digest, require
from tools.trace66 import read, write, sha, meter_for
from tools.trial70 import create,decode

GATE='d38e29d1f9fff6b45ffa53fcd231c704cb2961b84628a3cdafd55a4b9a0884e4'
PRIOR='f9348189297b5fcf645593ae9a21f85ee85eaeab1b20fb3e8406b6aced7e5875'
REPLY='e5730de4ca2754fe1f7e0872516a98f895d17fbad48b3a165207cf369cff5996'
FOLDERS=('candidates','normalized','checks','feedback','accepted','queues','calls')


def original(main):
    prior=main/'prior'
    source=(prior/'tool.txt').read_text()
    require(sha(prior/'reply.json')==REPLY and lang.fingerprint(source)==PRIOR
            and decode('tool',read(prior/'reply.json'))==source,'wrong historical failure')
    return source


def plan():
    return dict(version='0.7.1',profile=f.CONFIG,order=f.ORDER,verifier=GATE,parent=PRIOR,
                max_calls=7,contracts=f.CONTRACTS,names=f.NAMES,clock_bug=f.CLOCK_BUG,
                observations=f.OBSERVATIONS,feedback_limit=6,cycle_feedback_size=5,
                coverage_feedback_capacity=41,contexts='fresh',no_transport_retries=True,
                main='cycle_create, then cycle_guided only on verified behavioral failure with feedback',
                comparison='same contracts and parents, paired guidance on failure, source transfer after admission',
                scoring=dict(T9='1 to 2 only if a model corrects a failed source with counterexamples and retains every passing check. Report ties.',
                             T7='3 to 4 only with verified clock source delivery plus successful native join, independent replay and failed-delivery controls.',
                             other='hold, no credit for comparative advantage from single examples'))


def gate(base, domain, source, *, feedback=False):
    table=base/'ADMISSION.sha256'
    require(sha(table)==GATE,'verifier pin changed')
    for row in table.read_text().splitlines():
        pin,name=row.split()
        require(sha(base/name)==pin,'verifier changed')
    command=('feedback-' if feedback else '')+domain
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'proposal.txt'
        create(path,source)
        p=subprocess.run([sys.executable,'-IBS',str(base/'verify.py'),command,str(path)],
                         capture_output=True,timeout=45,check=False)
    require(p.returncode in (0,1) and p.stdout,'verifier unavailable')
    r=providers._decode(p.stdout)
    if feedback:
        require(p.returncode==0 and r['source_sha256']==lang.fingerprint(source),'feedback identity')
    else:
        require((p.returncode==0)==f.guard(domain,source,r),'verifier status mismatch')
    return r


def send(folder, record, body, ticket):
    allocate.check_transport(f.CONFIG)
    folder.mkdir()
    write(folder/'request.json',dict(record,ticket=ticket,started_ns=time.time_ns()))
    mark=dict(status='INCOMPLETE',request_sha256=sha(folder/'request.json'),reply_sha256=None)
    start=time.monotonic()
    try:
        with worker.deadline(300):
            data=providers._request(providers._settings(f.CONFIG),f.CONFIG,None,body)
        with (folder/'reply.json').open('xb') as stream:
            stream.write(data)
        mark['reply_sha256']=sha(folder/'reply.json')
        mark.update(meter_for(read(folder/'reply.json')))
    except (TimeoutError,providers.ProviderTimeout):
        mark['status']='TIMEOUT'
    except (OSError,ValueError,TypeError,AttributeError,RecursionError) as exc:
        mark.update(status='INCOMPLETE',error=type(exc).__name__)
    mark['elapsed_seconds']=round(time.monotonic()-start,4)
    if mark['elapsed_seconds']>=300:
        mark['status']='TIMEOUT'
    write(folder/'meter.json',mark)


def ask(main,role,body,link,ticket,live=False):
    folder=main/'calls'/role
    record=dict(role=role,plan=digest(plan()),request=providers._decode(body),profile=f.CONFIG,
                handoff=digest(link) if link is not None else None)
    if live:
        send(folder,record,body,ticket)
    saved=read(folder/'request.json')
    require(digest({k:v for k,v in saved.items() if k not in ('ticket','started_ns')})==digest(record),
            'request changed')
    meter=read(folder/'meter.json')
    require(meter['request_sha256']==sha(folder/'request.json'),'request hash')
    if meter['status']!='OK':
        return None,meter['status']
    require(0<=meter['elapsed_seconds']<300 and meter['reply_sha256']==sha(folder/'reply.json'),'bad receipt')
    reply=read(folder/'reply.json')
    require(all(meter[k]==v for k,v in meter_for(reply).items()),'meter changed')
    return decode('tool',reply),'OK'


class Campaign:
    def __init__(self,home,base,prior,transport):
        self.home,self.base,self.prior,self.transport=home,base,prior,transport
        self.queues={}
        self.results={}
        self.used=[]
        for part in FOLDERS:
            (home/part).mkdir()

    def lane(self,name):
        if name not in self.queues:
            root=self.home/'queues'/name
            root.mkdir()
            q=self.queues[name]=Queue(root/'run.db')
            q.create(f.jobs(name,self.prior),cap=1,attempt_limit=2 if name=='main' else 1)
        return self.queues[name]

    def path(self,part,role,suffix='.txt'):
        return self.home/part/(role+suffix)

    def verify(self,domain,source,role):
        record=gate(self.base,domain,source)
        write(self.path('checks',role,'.json'),record)
        return record

    def feedback(self,domain,source,proof):
        data=gate(self.base,domain,source,feedback=True)
        write(self.path('feedback',domain,'.json'),data)
        if data['rows']:
            return f.coaching(domain,source,proof,data)
        return None

    def attempt(self,role,parent=None,link=None):
        kind=role.split('_')[0]
        lane='main' if role in ('cycle_create','cycle_guided','clock_guided') else role
        require(role in f.ORDER and role not in self.used and len(self.used)<7 and
                (not self.used or f.ORDER.index(role)>f.ORDER.index(self.used[-1])),'unexpected call')
        if kind in ('cycle','coverage') and parent is not None:
            prior_role='prior' if kind=='coverage' else 'cycle_create'
            ref=PRIOR if kind=='coverage' else self.results[prior_role]['source_sha256']
            require(lang.fingerprint(parent)==ref,'changed rejected parent')
            if link is not None:
                proof=gate(self.base,kind,parent)
                lesson=gate(self.base,kind,parent,feedback=True)
                require(digest(proof)==digest(read(self.path('checks',prior_role,'.json')))
                        and digest(lesson)==digest(read(self.path('feedback',kind,'.json')))
                        and digest(f.coaching(kind,parent,proof,lesson))==digest(link),'changed coaching packet')
        q=self.lane(lane)
        actor='worker-'+role
        owner='builder-'+role
        packet=q.claim(kind,owner,seconds=900)
        ticket=packet['ticket']
        q.pickup(kind,owner,ticket,actor)
        rec=self.results[role]=dict(lane=lane,outcome='HELD',parent=lang.fingerprint(parent) if parent else None,
                                    handoff=digest(link) if link is not None else None)
        require(packet['brief']==f.CONTRACTS[kind] and packet['instructions']==f.RULES,'changed task')
        body=f.payload(role,parent=parent,evidence=link)
        self.used.append(role)
        failure='INVALID_PROPOSAL'
        try:
            raw,status=self.transport(role,body,link,ticket)
            rec['transport']=status
            if status!='OK':
                failure='TIMEOUT' if status=='TIMEOUT' else 'REQUEST_FAILED'
                raise ValueError(status)
            norm=f.canonical(kind,raw)
            create(self.path('candidates',role),raw)
            create(self.path('normalized',role),norm)
            domain='cycle' if kind=='clock' else kind
            report=self.verify(domain,norm,role)
            rec.update(passed=report['passed'],total=report['total'],source_sha256=lang.fingerprint(raw))
            require(f.guard(domain,norm,report),'independent rejection')
            code=f.routine(kind,raw)
            require(packet['files']!={kind+'.py':code},'no change')
        except (ValueError,TypeError,ArithmeticError,RecursionError,SyntaxError) as exc:
            q.fail_build(kind,owner,ticket,failure,worker=actor)
            rec['reason']=str(exc)[:100]
            print(role,rec['outcome'],rec['reason'],flush=True)
            return False
        handle=q.submit(kind,dict(ticket=ticket,files={kind+'.py':code}),worker=actor)
        verdict=q.check(kind,'independent-qa',handle)
        rec.update(outcome=verdict['status'],candidate=verdict['candidate'],baseline=verdict['baseline']['status'])
        if verdict['status']=='PASS':
            create(self.path('accepted',role),raw)
        print(role,rec['outcome'],flush=True)
        return verdict['status']=='PASS'

    def handoff(self,role):
        state=self.lane('main').snapshot()
        task=state['tasks']['cycle']
        raw=self.path('accepted',role).read_text()
        proof=read(self.path('checks',role,'.json'))
        require(task['state']=='VERIFIED' and task['worker']=='worker-'+role
                and task['proposal']['files']=={'cycle.py':f.routine('cycle',raw)}
                and task['history'][-1]['candidate']==self.results[role]['candidate']
                and raw==self.path('candidates',role).read_text(),'wrong accepted source')
        return f.release(raw,proof,lambda source:gate(self.base,'cycle',source))

    def run(self):
        old=self.verify('coverage',self.prior,'prior')
        require(old['status']=='FAIL','missing historical failure')
        coach=self.feedback('coverage',self.prior,old)
        require(coach is not None,'no historical counterexamples')
        donor='cycle_create' if self.attempt('cycle_create') else None
        self.attempt('coverage_control',self.prior)
        self.attempt('coverage_guided',self.prior,coach)
        first=self.results['cycle_create']
        if donor is None and first.get('reason')=='independent rejection':
            initial=self.path('candidates','cycle_create').read_text()
            proof=read(self.path('checks','cycle_create','.json'))
            require(lang.fingerprint(initial)==first['source_sha256'] and
                    digest(proof)==digest(gate(self.base,'cycle',initial)),'changed rejected parent')
            lesson=self.feedback('cycle',initial,proof)
            if lesson:
                donor='cycle_guided' if self.attempt('cycle_guided',initial,lesson) else None
                self.attempt('cycle_control',initial)
        if donor:
            delivery=self.handoff(donor)
            write(self.home/'handoff.json',delivery)
            observations={k:delivery[k] for k in ('consumer','rows')}
            self.attempt('clock_control',link=observations)
            confirmed=self.handoff(donor)
            require(digest(read(self.home/'handoff.json'))==digest(confirmed),'delivery changed')
            self.attempt('clock_guided',link=confirmed)
        queues={}
        for lane,q in self.queues.items():
            state=q.snapshot()
            if all(t['state']=='VERIFIED' for t in state['tasks'].values()):
                q.join('integration')
            elif state['state']=='OPEN':
                q.cancel()
            state=q.snapshot()
            write(self.home/'queues'/lane/'events.json',dict(events=state['events']))
            queues[lane]=dict(state=state['state'],integration=state.get('integration',{}).get('status','NOT_TESTED'),
                              plan=state['plan_id'],attempts={k:v['attempt'] for k,v in state['tasks'].items()})
        summary=dict(plan=digest(plan()),calls=self.used,results=self.results,donor=donor,queues=queues,
                     unissued=[name for name in f.ORDER if name not in self.used])
        write(self.home/'summary.json',summary)
        print(queues['main']['state'],flush=True)
        return summary


def collect(main, *, approval):
    require(digest(plan())==approval==digest(read(main/'plan.json')),'scope changed')
    write(main/'lock.json',dict(approval=approval,started_ns=time.time_ns()))
    campaign=Campaign(main,main.parent/'validation/independent',original(main),
                      lambda *args:ask(main,*args,live=True))
    result=campaign.run()
    write(main/'closed.json',dict(summary=digest(result),ended_ns=time.time_ns()))


def replay(main):
    require(digest(plan())==digest(read(main/'plan.json'))==read(main/'lock.json')['approval'],'scope changed')
    with tempfile.TemporaryDirectory() as tmp:
        home=Path(tmp)
        campaign=Campaign(home,main.parent/'validation/independent',original(main),lambda *args:ask(main,*args))
        summary=campaign.run()
        require(digest(summary)==digest(read(main/'summary.json'))==read(main/'closed.json')['summary'],
                'replay changed')
        require(set(summary['calls'])=={x.name for x in (main/'calls').iterdir()},'unexpected receipt')
        for part in ('candidates','normalized','checks','feedback','accepted'):
            def files(folder):
                return {p.name:sha(p) for p in (folder/part).iterdir()}
            require(files(main)==files(home),'changed artifacts')
        for folder in (main,home):
            require((folder/'handoff.json').exists()==bool(summary['donor']),'unexpected handoff')
        if summary['donor']:
            require(sha(main/'handoff.json')==sha(home/'handoff.json'),'changed handoff')


if __name__=='__main__':
    replay(Path(sys.argv[1]))
