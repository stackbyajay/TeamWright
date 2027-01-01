"""Check a worker prediction before requesting source, then verify the assembled output."""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import time

from aura import budget84, feedback85, label84, manager, providers, row87
from aura.dialogue import read
from aura.engineering import digest, require
from tools.trial84 import hashes, put, public_test
from tools.trial85 import Trial, evidence


def trace_matches(observed,plan):
    target=dict(ink_calls=[[row,row87.CUTOFF] for row in row87.PUBLIC],
                **row87.validate_prediction(plan),output=plan['returns'],unchanged=True)
    return digest(observed)==digest(target)


class RowTrial(Trial):
    lease = 600
    policy = row87
    live_flag = 'confirmed-local-row87'

    def payload(self,slot,plan):
        return row87.request(slot,plan)

    def reserve(self,slot,elapsed,body,plan):
        rows=self.rows
        if not self.live and rows:
            # Scripted runs never claim usage. Reserve their worst case instead.
            rows=[dict(r,prompt=row87.token_bound(row87.request('plan')),generated=128) for r in rows]
        return row87.reserve(slot,rows,elapsed,body,plan)

    def phase(self,slot,plan=None):
        body=self.payload(slot,plan)
        settings=row87.profile(slot)
        answer=self.dispatch(slot,1,slot,settings,body,
                             lambda t:self.reserve(slot,t,body,plan))
        manager.dump(self.root/'drafts'/slot/'answer.json',answer)
        if self.live:
            last=self.rows[-1]
            require(last['prompt']<=row87.token_bound(body),'input reservation exceeded')
            require(sum(r['prompt']+r['generated'] for r in self.rows)<=4096,'combined ceiling')
        return answer

    def confirm(self,slot,answer,plan=None):
        folder=self.root/'calls'/slot
        record, = [r for r in self.rows if r['slot']==slot]
        require(record['slot']==slot,'wrong receipt')
        raw=(folder/'reply.json').read_bytes()
        body=(folder/'request.json').read_bytes()
        require(body==self.payload(slot,plan) and record['request_sha256']==sha256(body).hexdigest()
                and record['reply_sha256']==sha256(raw).hexdigest()
                and (folder/'ticket.txt').read_bytes()==self.ticket.encode()
                and digest(read(self.root/'drafts'/slot/'answer.json'))==digest(answer),
                'changed request or answer')
        if self.live:
            p,g,obj=budget84.decode(raw)
            require((p,g)==(record['prompt'],record['generated']) and digest(obj)==digest(answer),
                    'source or usage mismatch')
        else:
            require(digest(providers._decode(raw))==digest(answer),'changed fixture')

    def reference(self):
        plan=self.phase('plan')
        first=self.rows[0]
        first['decision']='PLAN_REJECT'
        row87.validate_prediction(plan)
        self.confirm('plan',plan)
        first.update(decision='VERIFIED',prediction_sha256=digest(plan),verified_at=time.time())
        manager.dump(self.root/'calls/plan/meter.json',first)
        self.within()
        print('PLAN VERIFIED',label84.compact(plan),flush=True)
        return plan

    def check_reference(self,plan):
        self.confirm('plan',plan)
        require(digest(self.rows[0])==digest(read(self.root/'calls/plan/meter.json')),
                'prediction receipt changed')

    def repair(self):
        initial=evidence(self.prior)
        manager.dump(self.root/'measurements.json',initial)
        self.ticket=self.q.claim('whole','repair-lead',seconds=self.lease)['ticket']
        self.q.pickup('whole','repair-lead',self.ticket,'integration-worker')
        plan=self.reference()
        answer=self.phase('code',plan)
        row=self.rows[-1]
        require(type(answer) is dict and set(answer)=={row87.ROW},'wrong source scope')
        raw=answer[row87.ROW]
        assembled=row87.assemble(raw)
        safety=self.inspect('code',answer)
        self.check_reference(plan)
        self.confirm('code',answer,plan)
        folder=self.root/'drafts/code'
        put(folder/row87.ROW,raw.encode())
        source={**feedback85.baseline(),'encode_rows.py':assembled}
        stage=folder/'files'
        for name,text in source.items():
            put(stage/name,text.encode())
        code={k:source[k] for k in label84.START}
        row['decision']='PUBLIC_REJECT'
        result=subprocess.run([sys.executable,'-IBS',str(Path(__file__).with_name('trace87.py'))],
                              input=label84.compact(answer).encode(),env={},capture_output=True,timeout=10)
        require(result.returncode==0 and not result.stderr,'public instrumentation failed')
        observed=providers._decode(result.stdout)
        errors=public_test('whole',code,label84.public_panel())
        record=dict(errors=errors,observed=observed,matched=trace_matches(observed,plan),
                    worker_sha256=sha256(raw.encode()).hexdigest(),file_sha256=hashes(source))
        manager.dump(folder/'public.json',record)
        require(record['matched'] and not errors,'prediction, call or public output mismatch')
        row['decision']='INDEPENDENT_REJECT'
        self.within()
        proof=self.verify_join(stage,code,source)
        self.check_reference(plan)
        self.confirm('code',answer,plan)
        require(digest(initial)==digest(evidence(self.prior))==digest(read(self.root/'measurements.json'))
                and digest(proof)==digest(read(self.root/'check.json'))
                and digest(read(self.root/'inspection/code.json'))==safety
                and digest(read(folder/'public.json'))==digest(record)
                and (folder/row87.ROW).read_bytes()==raw.encode()
                and row87.assemble(raw)==assembled
                and {p.name:sha256(p.read_bytes()).hexdigest() for p in stage.iterdir()}==hashes(source),
                'assembly or evidence changed')
        self.export(source,proof,row)
