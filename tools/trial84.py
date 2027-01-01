"""Matched, separately admitted label missions through the existing SQLite queue."""
import ast
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import time

from aura import budget84 as budget, label84 as h, providers, worker, manager
from aura.engineering import digest,require
from aura.queue import Queue, ready
from aura.dialogue import read

def put(p,data):
    p.parent.mkdir(exist_ok=True,parents=True)
    with p.open('xb') as f:f.write(data)
def hashes(code):
    return {name:sha256(body.encode()).hexdigest() for name,body in code.items()}

def plain(role,code):
    for filename,src in code.items():
        tree=ast.parse(src)
        require(len(tree.body)==1 and isinstance(tree.body[0],ast.FunctionDef) and tree.body[0].name+'.py'==filename
                and not tree.body[0].decorator_list and not any(isinstance(n,(ast.Import,ast.ImportFrom)) for n in ast.walk(tree)),
                'one plain function per file')
        compile(tree,filename,'exec')

def public_test(role,code,public):
    payload=dict(role=role,code=code,public=public)
    run=subprocess.run([sys.executable,'-IBS',str(Path(__file__).with_name('public84.py'))],
                       input=h.compact(payload).encode(),capture_output=True,timeout=10,env={})
    require(run.returncode==0 and not run.stderr,'public execution failed')
    errors=providers._decode(run.stdout)['errors']
    require(type(errors) is list,'invalid public response')
    return errors

def check(base,script,*args):
    proc=subprocess.run([sys.executable,'-IBS',str(base/(script+'.py')),*map(str,args)],
                        capture_output=True,timeout=75,env={})
    result=providers._decode(proc.stdout)
    require((proc.returncode,result['status']) in [(0,'PASS'),(2,'REJECT')],'invalid independent result')
    return result

def assemble(role,answer,sources):
    return ({**sources['a'],**sources['b'],**answer} if role=='d' else answer)

class Trial:
    def __init__(self,root,verifier,arm,*,fixture=None):
        self.root,self.verifier,self.arm=Path(root).absolute(),Path(verifier).absolute(),arm
        self.live=fixture is None
        if self.live:
            require(sys.argv[1:]==['confirmed-local-label84',arm] and self.root==Path(__file__).resolve().parents[2]/'evidence/live'/arm,'explicit local scope required')
        self.fixture=fixture
        self.rows=[]
        self.wait=0
        self.cleared={}
        self.current=None
        self.q=Queue(self.root/'run.db')
        self.plan=h.mission(arm)
        self.mode='LOCAL_OLLAMA' if self.live else 'SCRIPTED'

    def elapsed(self):
        return max(time.monotonic()-self.t0,time.time()-self.started)

    def within(self):
        require(self.elapsed()<1200,'arm deadline exceeded')

    def ask(self,role,turn,deps,previous):
        body=h.request(role,self.public,deps,previous)
        slot=role+str(turn)
        folder=self.root/'calls'/slot
        if self.live:
            from tools import match61
            match61.check_local('7b')
        budget.reserve(self.arm,role,turn,self.rows,self.elapsed(),body,self.live)
        require(body==h.request(role,h.public_panel(),self.deps(self.plan['jobs'][role]['needs']),previous),'changed request')
        put(folder/'request.json',body)
        put(folder/'ticket.txt',self.current['ticket'].encode())
        limit=budget.reserve(self.arm,role,turn,self.rows,self.elapsed()+0.05,body,self.live)
        row=dict(role=role,turn=turn,slot=slot,started=time.time(),timeout=limit,decision='INCOMPLETE',
                 status='INCOMPLETE',request_sha256=sha256(body).hexdigest(),reply_sha256=None,prompt=None,generated=None)
        self.rows.append(row)
        manager.dump(folder/'reserved.json',row)
        print('REQUEST',self.arm,slot,flush=True)
        start=time.monotonic()
        try:
            if self.live:
                with worker.deadline(min(limit,1200-self.elapsed())):
                    raw=providers._request(providers._settings(h.PROFILE),h.PROFILE,None,body)
            else:
                raw=h.compact(self.fixture(self.arm,role,turn)).encode()
            put(folder/'reply.json',raw)
            row['reply_sha256']=sha256(raw).hexdigest()
            if self.live:
                prompt,generated,obj=budget.decode(raw)
            else:
                prompt,generated,obj=None,None,providers._decode(raw)
            elapsed=max(time.monotonic()-start,time.time()-row['started'])
            self.within()
            require(elapsed<=limit,'request exceeded limit')
            row.update(prompt=prompt,generated=generated,status='OK',decision='INDEPENDENT_REJECT')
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
                and item['allow'] is True and item['basis'].strip(),'source not inspected')
        self.within()

    def deps(self,keys):
        s=self.q.snapshot()
        require(s['plan_id']==digest(s['plan'])==digest(self.plan),'plan changed')
        deps={}
        for k in keys:
            t=s['tasks'][k]
            answer=read(self.root/'answers'/(k+'.json'))
            code=h.artifact(k,answer)
            check=read(self.root/'checks'/(k+'.json'))
            pin=read(self.root/'clearance'/(k+'.json'))
            require(t['state']=='VERIFIED' and t['proposal']['files']==code and
                    check['status']=='PASS' and digest(check)==pin['check'] and
                    digest(t['proposal'])==pin['proposal'] and digest(answer)==pin['source']==self.cleared[k] and
                    t['history'][-1]['candidate']==digest(code) and t['history'][-1]['status']=='PASS',
                    'unverified or changed dependency')
            if k=='diagnosis':
                updated=self.review(k,self.root/'answers/diagnosis.json',None)
                require(digest(updated)==pin['check'],'diagnosis proof changed')
                if self.arm=='hybrid':
                    proof=read(self.root/'investigation.json')
                    require(digest(proof)==digest(h.measure()) and digest(answer)==digest(proof['answer']),'changed tool evidence')
            else:
                slot=pin['slot']
                taken=read(self.root/'drafts'/slot/'answer.json')
                require(digest(taken)==pin['source'] and all(
                    (self.root/'drafts'/slot/n).read_bytes()==v.encode() for n,v in code.items()),'changed draft')
            deps[k]=answer
        return deps

    def review(self,role,path,old):
        if role=='diagnosis':return check(self.verifier,'check_diagnosis',path)
        return check(self.verifier,'verify','d' if role=='whole' else role,path,*([old] if old else []))

    def submit(self,role,slot,answer,code,proof):
        require(proof['status']=='PASS','independent rejection')
        self.within()
        require(self.current['deps']==self.deps(self.plan['jobs'][role]['needs']),'dependency changed')
        proposal=dict(ticket=self.current['ticket'],files=code)
        handle=self.q.submit(role,proposal,worker=self.current['actor'])
        checked=self.q.check(role,'queue-verification',handle)
        require(checked['status']=='PASS','queue rejection')
        self.cleared[role]=digest(answer)
        manager.dump(self.root/'answers'/(role+'.json'),answer)
        manager.dump(self.root/'clearance'/(role+'.json'),
                     dict(verified=time.time(),slot=slot,source=digest(answer),check=digest(proof),
                          proposal=digest(proposal),files=hashes(code)))
        print('VERIFIED',self.arm,role,flush=True)

    def run_job(self,role):
        deps=self.deps(self.plan['jobs'][role]['needs'])
        actor='solo-engineer' if self.arm=='solo' else ('deterministic-tool' if role=='diagnosis' else 'engineer-'+role)
        builder='builder-'+actor
        ticket=self.q.claim(role,builder,seconds=1800)['ticket']
        self.q.pickup(role,builder,ticket,actor)
        self.current=dict(ticket=ticket,actor=actor,builder=builder,deps=deps)
        manager.dump(self.root/'bindings'/(role+'.json'),
                     dict(ticket=ticket,actor=actor,sources={k:digest(v) for k,v in deps.items()}))
        tool=self.arm=='hybrid' and role=='diagnosis'
        prior=None
        for turn in (1,2):
            self.within()
            slot='tool' if tool else role+str(turn)
            if tool:
                measured=h.measure()
                manager.dump(self.root/'investigation.json',measured)
                require(measured['status']=='UNIQUE','no unique measurement')
                answer=measured['answer']
            else:
                answer=self.ask(role,turn,deps,prior)
            path=self.root/'drafts'/slot
            manager.dump(path/'answer.json',answer)
            if role=='diagnosis':
                errors=h.public_diagnosis(answer,self.public)
            else:
                code=h.artifact(role,answer)
                plain(role,code)
                self.inspect(slot,answer)
                full=assemble(role,code,deps)
                for name,value in full.items():put(path/name,value.encode())
                errors=public_test(role,full,self.public)
            manager.dump(path/'public.json',dict(errors=errors))
            if errors:
                if tool:raise ValueError('unsupported diagnosis')
                self.rows[-1]['decision']='PUBLIC_REJECT'
                if turn!=1 or (self.arm=='hybrid' and any(r['turn']==2 for r in self.rows)):
                    raise ValueError('public failure, correction allowance exhausted')
                prior=dict(answer=answer,errors=errors)
                continue
            code=h.artifact(role,answer)
            old=self.root/'drafts'/(role+'1') if turn==2 else None
            proof=self.review(role,path/'answer.json' if role=='diagnosis' else path,old)
            manager.dump(self.root/'checks'/(role+'.json'),proof)
            if role!='diagnosis':
                require(proof.get('file_sha256')==hashes(full),'wrong source checked')
                require(proof['counts']['regressions']==0 and
                        (old is None or proof['vs_previous']['regressions']==0),'regression')
                if role=='whole':
                    for key in 'ab':
                        result=self.review(key,path,old)
                        manager.dump(self.root/'checks'/('whole-'+key+'.json'),result)
                        require(result['status']=='PASS' and result['file_sha256']==hashes({n:full[n] for n in h.files(key)})
                                and (old is None or result['vs_previous']['regressions']==0),'solo component rejected')
            self.submit(role,slot,answer,code,proof)
            if not tool:self.rows[-1]['decision']='ACCEPT'
            return

    def finish(self):
        answers=self.deps(self.plan['jobs'])
        all_files={k:v for role,obj in answers.items() for k,v in h.artifact(role,obj).items()}
        self.within()
        joined=self.q.join('integration-reviewer')
        require(joined['status']=='PASS' and joined['candidate']==digest(all_files),'integration rejection')
        # Both arms have identical file names and identical final tests.
        temp=self.root/'staged'
        for k in h.START:put(temp/k,all_files[k].encode())
        put(temp/'printer.py',(h.ROOT/'printer.py').read_bytes())
        self.within()
        cli=check(self.verifier,'check_cli',temp)
        manager.dump(self.root/'cli.json',cli)
        require(cli['status']=='PASS' and cli['file_sha256']==hashes({**{k:all_files[k] for k in h.START},
                'printer.py':(h.ROOT/'printer.py').read_text()}),'CLI evidence mismatch')
        self.within()
        require(self.deps(self.plan['jobs'])==answers and {p.name:sha256(p.read_bytes()).hexdigest()
                for p in temp.iterdir()}==cli['file_sha256'],'export changed')
        self.within()
        temp.rename(self.root/'product')
        self.within()

    def run(self):
        self.root.mkdir(parents=True,exist_ok=False)
        self.t0=time.monotonic()
        self.started=time.time()
        self.public=h.public_panel()
        manager.dump(self.root/'public.json',self.public)
        self.q.create(self.plan,cap=1,attempt_limit=1)
        issues={}
        for role in self.plan['jobs']:
            if role not in ready(self.q.snapshot()):continue
            self.current=None
            try:self.run_job(role)
            except Exception as exc:
                issues[role]=repr(exc)
                print('FLAG',role,repr(exc),flush=True)
                task=self.q.snapshot()['tasks'][role]
                stop=bool((self.rows and self.rows[-1]['status']=='INCOMPLETE') or self.elapsed()>=1200
                          or 'reserve exhausted' in str(exc) or isinstance(exc,TimeoutError))
                if task['state']=='BUILDING':
                    self.q.fail_build(role,task['builder'],task['ticket'],'REQUEST_FAILED' if stop else 'INVALID_PROPOSAL',
                                      worker=task.get('worker'))
                if stop:
                    if self.q.snapshot()['state']=='OPEN':self.q.cancel()
                    break
        if not issues:
            try:self.finish()
            except Exception as exc:issues['integration']=repr(exc)
        end=time.time()
        elapsed=self.elapsed()
        if elapsed>1200:issues['elapsed']='deadline exceeded'
        if issues and (self.root/'product').exists(): (self.root/'product').rename(self.root/'staged')
        s=self.q.snapshot()
        manager.dump(self.root/'snapshot.json',s)
        for row in self.rows:manager.dump(self.root/'calls'/row['slot']/'meter.json',row)
        report=dict(arm=self.arm,mode=self.mode,status='BLOCKED' if issues else 'PASS',rows=self.rows,
                    started=self.started,ended=end,elapsed=elapsed,inspection_seconds=self.wait,
                    states={k:v['state'] for k,v in s['tasks'].items()},reason=issues,
                    usage=budget.usage(self.rows,self.live))
        manager.dump(self.root/'accounting.json',budget.rollup(self.rows,self.live))
        manager.dump(self.root/'result.json',report)
        print('END',self.arm,report['status'],issues,report['usage'],flush=True)
        return report
