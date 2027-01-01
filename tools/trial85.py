"""One metered local request per arm, no retries or coordinator changes."""
from hashlib import sha256
from pathlib import Path
import sys
import time

from aura import budget84 as budget, feedback85 as f, label84 as h, manager, providers, worker
from aura.dialogue import read
from aura.engineering import digest, require
from aura.queue import Queue
from tools.trial84 import check, hashes, plain, public_test, put

BASE = Path(__file__).resolve().parents[2]
NAME = 'encode_rows.py'
SLOT = 'd1'


def evidence(prior):
    """Recover only the verified inputs and measured failure, never a later answer."""
    src = f.baseline()
    bound = read(prior/'bindings/d.json')['sources']
    snapshot = read(prior/'snapshot.json')
    for key in ['diagnosis','a','b']:
        item = read(prior/'answers'/(key+'.json'))
        task = snapshot['tasks'][key]
        check_result = read(prior/'checks'/(key+'.json'))
        pin = read(prior/'clearance'/(key+'.json'))
        expected = h.measure()['answer'] if key == 'diagnosis' else {n:src[n] for n in h.files(key)}
        require(digest(item) == digest(expected) == bound[key] == pin['source'] and
                task['state'] == 'VERIFIED' and digest(task['proposal']) == pin['proposal'] and
                task['proposal']['files'] == h.artifact(key,item) and
                digest(check_result) == pin['check'] and check_result['status'] == 'PASS' and
                check_result['file_sha256'] == (hashes(h.START) if key=='diagnosis' else hashes(item)),
                'unverified helper or diagnosis')
    folder = prior/'drafts/d1'
    trace = f.measure()
    require(all((folder/name).read_bytes() == src[name].encode() for name in h.START) and
            digest(read(folder/'public.json')) == digest(dict(errors=[f.mismatch(trace)])) and
            read(folder/'answer.json') == {NAME:src[NAME]} and
            read(prior/'calls/d1/meter.json')['decision'] == 'PUBLIC_REJECT' and
            (prior/'calls/d2/request.json').read_bytes() == f.request('standard'), 'baseline mismatch')
    return dict(bound=bound, files=f.PINS, trace=trace, mismatch=f.mismatch(trace))


class Trial:
    seconds = f.SECONDS
    policy = f
    live_flag = 'confirmed-local-feedback85'

    def __init__(self, root, verifier, arm, *, fixture=None, prior=None):
        require(arm in self.policy.ARMS, 'unknown arm')
        self.root = Path(root).resolve()
        self.verifier = Path(verifier).resolve()
        self.prior = Path(prior or BASE/'evidence/prior').resolve()
        self.arm = arm
        self.fixture = fixture
        self.live = fixture is None
        if self.live:
            require(sys.argv[1:] == [self.live_flag,arm] and
                    self.root == BASE/'evidence/live'/arm and self.verifier == BASE/'validation/independent'
                    and self.prior == BASE/'evidence/prior', 'local scope only')
        self.rows = []
        self.wait = 0
        self.q = Queue(self.root/'run.db')

    def elapsed(self):
        return max(time.monotonic()-self.t0, time.time()-self.started)

    def within(self):
        require(0 <= self.elapsed() < self.seconds, 'arm deadline')

    def ask(self):
        role,turn,slot='d',1,SLOT
        profile=f.profile()
        body=self.policy.request(self.arm)
        return self.dispatch(role,turn,slot,profile,body,
                             lambda t:self.policy.reserve(self.arm,self.rows,t,body))

    def dispatch(self,role,turn,slot,profile,body,reserve):
        folder=self.root/'calls'/slot
        if self.live:
            from tools import match61
            match61.check_local('7b')
        reserve(self.elapsed())
        put(folder/'request.json',body)
        put(folder/'ticket.txt',self.ticket.encode())
        limit=reserve(self.elapsed()+0.05)
        row=dict(role=role,turn=turn,slot=slot,started=time.time(),timeout=limit,decision='INCOMPLETE',
                 status='INCOMPLETE',request_sha256=sha256(body).hexdigest(),reply_sha256=None,prompt=None,generated=None)
        self.rows.append(row)
        manager.dump(folder/'reserved.json',row)
        print('REQUEST',self.arm,slot,flush=True)
        start=time.monotonic()
        try:
            if self.live:
                with worker.deadline(min(limit,self.seconds-self.elapsed())):
                    raw=providers._request(providers._settings(profile),profile,None,body)
            else:
                raw=h.compact(self.fixture(self.arm,role,turn)).encode()
            put(folder/'reply.json',raw)
            row['reply_sha256']=sha256(raw).hexdigest()
            if self.live:
                prompt,generated,obj=budget.decode(raw)
                require(generated<=profile['max_tokens'],'excessive completion')
            else:
                prompt,generated,obj=None,None,providers._decode(raw)
            elapsed=max(time.monotonic()-start,time.time()-row['started'])
            self.within()
            require(elapsed<=limit,'request exceeded limit')
            row.update(prompt=prompt,generated=generated,status='OK',decision='INVALID_PROPOSAL')
            return obj
        finally:
            row.update(ended=time.time())
            row['seconds']=row['ended']-row['started']
            print('RESPONSE',self.arm,slot,row['status'],row['prompt'],row['generated'],flush=True)

    def inspect(self,slot,answer):
        key=digest(answer)
        dest=self.root/'inspection'/(slot+'.json')
        if self.live:
            print('INSPECT',self.arm,slot,key,h.compact(answer),flush=True)
            at=time.monotonic()
            try:
                while not dest.exists():
                    self.within()
                    time.sleep(0.4)
            finally:self.wait+=time.monotonic()-at
        else:
            manager.dump(dest,dict(source=key,allow=True,reviewer='scripted',basis='Reviewed fixture',reviewed=time.time()))
        item=read(dest)
        require(item['source']==key and item['reviewer']==('coordinator' if self.live else 'scripted')
                and item['allow'] is True and item['basis'].strip() and self.rows[-1]['ended']<=item['reviewed']<=time.time(),'source not inspected')
        self.within()

        return digest(item)

    def repair(self):
        initial = evidence(self.prior)
        manager.dump(self.root/'measurements.json',initial)
        self.ticket = self.q.claim('whole','repair-lead',seconds=600)['ticket']
        self.q.pickup('whole','repair-lead',self.ticket,'integration-worker')
        answer = self.ask()
        folder = self.root/'drafts'/SLOT
        manager.dump(folder/'answer.json', answer)
        plain('d', h.artifact('d',answer))
        safety = self.inspect(SLOT,answer)
        source = {**f.baseline(),**answer}
        stage = folder/'files'
        for name,text in source.items():
            put(stage/name,text.encode())
        code = {k:source[k] for k in h.START}
        errors = public_test('whole',code,h.public_panel())
        manager.dump(folder/'public.json',dict(errors=errors,unchanged=source[NAME]==f.baseline()[NAME]))
        row = self.rows[0]
        if errors:
            row['decision'] = 'PUBLIC_REJECT'
            raise ValueError('public mismatch')
        row['decision'] = 'INDEPENDENT_REJECT'
        self.within()
        result = self.verify_join(stage,code,source)
        require(digest(initial)==digest(evidence(self.prior))==digest(read(self.root/'measurements.json'))
                and digest(result)==digest(read(self.root/'check.json')) and
                read(folder/'answer.json')==answer and digest(read(self.root/'inspection/d1.json'))==safety and
                (self.root/'calls/d1/request.json').read_bytes()==self.policy.request(self.arm) and
                {p.name:sha256(p.read_bytes()).hexdigest() for p in stage.iterdir()}==hashes(source),
                'evidence changed')
        if self.live:
            raw = (self.root/'calls/d1/reply.json').read_bytes()
            require(sha256(raw).hexdigest()==row['reply_sha256'] and
                    budget.decode(raw)==(row['prompt'],row['generated'],answer), 'response changed')
        self.export(source,result,row)

    def verify_join(self,stage,code,source):
        result = check(self.verifier,'verify85',stage,f.ROOT)
        manager.dump(self.root/'check.json',result)
        f.verify_acceptance(result,hashes(source))
        self.within()
        proposal = dict(ticket=self.ticket,files=code)
        handle = self.q.submit('whole',proposal,worker='integration-worker')
        require(self.q.check('whole','queue-verifier',handle)['status']=='PASS','queue rejection')
        joined = self.q.join('integration-reviewer')
        require(joined['status']=='PASS' and joined['candidate']==digest(code),'join rejection')
        self.within()
        return result

    def export(self,source,result,row):
        for name,text in source.items():
            put(self.root/'staged'/name,text.encode())
        require({p.name:sha256(p.read_bytes()).hexdigest() for p in (self.root/'staged').iterdir()}
                ==result['file_sha256'], 'changed export')
        self.within()
        (self.root/'staged').rename(self.root/'product')
        row['decision'] = 'ACCEPT'

    def finalize(self, report):
        """Optional campaign receipt before publishing the job result."""

    def run(self):
        self.root.mkdir(parents=True,exist_ok=False)
        self.t0,self.started = time.monotonic(),time.time()
        self.q.create(f.mission(),cap=1,attempt_limit=1)
        issues = {}
        try:
            self.repair()
            self.within()
        except Exception as exc:
            issues['repair'] = repr(exc)
            state = self.q.snapshot()['tasks']['whole']
            if state['state']=='BUILDING':
                self.q.fail_build('whole',state['builder'],state['ticket'],
                                  'REQUEST_FAILED' if self.rows and self.rows[-1]['status']=='INCOMPLETE'
                                  else 'INVALID_PROPOSAL',worker=state.get('worker'))
            if self.q.snapshot()['state']=='OPEN':
                self.q.cancel()
        snapshot = self.q.snapshot()
        manager.dump(self.root/'snapshot.json',snapshot)
        end,elapsed = time.time(),self.elapsed()
        if elapsed>=self.seconds:
            issues['elapsed']='deadline exceeded'
        if issues and (self.root/'product').exists():
            (self.root/'product').rename(self.root/'staged')
            self.rows[-1]['decision']='LATE_REJECT'
        for row in self.rows:
            manager.dump(self.root/'calls'/row['slot']/'meter.json',row)
        report = dict(arm=self.arm,mode='LOCAL_OLLAMA' if self.live else 'SCRIPTED',
                      status='BLOCKED' if issues else 'PASS',rows=self.rows,
                      started=self.started,ended=end,elapsed=elapsed,inspection_seconds=self.wait,
                      states={k:v['state'] for k,v in snapshot['tasks'].items()},reason=issues,
                      usage=budget.usage(self.rows,self.live))
        manager.dump(self.root/'accounting.json',budget.rollup(self.rows,self.live))
        self.finalize(report)
        manager.dump(self.root/'result.json',report)
        print('END',self.arm,report['status'],issues,report['usage'],flush=True)
        return report
