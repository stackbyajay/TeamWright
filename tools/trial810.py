"""An independent reviewer hands observations to one local developer."""
from hashlib import sha256
import time

from aura.change import compare_sources
from tools.row_campaign import Campaign, experiment, screen
from aura import budget84, manager, row87, row810
from aura.dialogue import read
from aura.engineering import digest, require
from tools.trial85 import BASE
from tools.trial89 import CorrectionTrial


def verify_previous(home,record):
    result=read(home/'result.json')
    raw=(home/'calls/code/reply.json').read_bytes()
    require(sha256(raw).hexdigest()=='a52254f23a25c3fddfe8f21bf8eb9d6b5f78c1b5409eecbe99f10c491818c934'
            and result['status']=='BLOCKED' and result['rows'][0]['decision']=='PUBLIC_REJECT'
            and not (home/'product').exists(),'wrong historical outcome')
    _,_,prior=budget84.decode(raw)
    check=read(home/'inspection/code.json')
    public=read(home/'drafts/code/public.json')
    require(check['allow'] is True and check['source']==digest(prior)
            and (home/'drafts/code/encode_row.py').read_bytes()==record['source'].encode()
            and prior=={row87.ROW:record['source']}
            and digest(public['observed']['calls'])==digest(record['observed'])
            and digest(public['observed']['output'])==digest(record['output']) and public['matched'] is False
            and digest(read(home/'feedback.json'))==digest(record),'prior draft or evidence changed')


def comparison(previous,answer):
    require(type(answer) is dict and set(answer)=={row87.ROW} and type(answer[row87.ROW]) is str,
            'one function required')
    proposed=answer[row87.ROW]
    return dict(kind=compare_sources({row87.ROW: previous}, answer)['kind'],
                previous=sha256(previous.encode()).hexdigest(),
                proposed=sha256(proposed.encode()).hexdigest(),identical=previous==proposed)


class ReviewTrial(CorrectionTrial):
    policy=row810
    live_flag='confirmed-local-row810'
    seconds=row810.SECONDS
    lease=900
    previous=BASE/'evidence/rejected89'

    def __init__(self, root, verifier, arm, *, fixture=None, prior=None, campaign=None):
        # The old two-call authorization was spent. This branch is offline only.
        require(callable(fixture), 'live trial on hold pending separate approval')
        super().__init__(root, verifier, arm, fixture=fixture, prior=prior)
        require(campaign is not None, 'shared campaign store required')
        self.campaign = Campaign(campaign, self.root)

    def export(self, source, result, row):
        # A scripted control can complete verification but has no deliverable.
        require(not self.live and result['status'] == 'PASS', 'unexpected trial mode')
        row['decision'] = 'FIXTURE_PASS'

    def finalize(self, report):
        self.campaign.finish(report)

    def _feedback(self):
        item=read(self.root/'feedback.json')
        verify_previous(self.previous,item)
        return item

    def context(self):
        """Require the original measurement on every request, reservation and handoff."""
        item = self._feedback()
        path = self.root/'review_evidence.json'
        require(path.is_file(), 'missing review evidence')
        saved = read(path)
        require(digest(saved) == self.review_evidence_sha256 == digest(row810.review_evidence(item))
                and all(r.get('review_evidence_sha256') == self.review_evidence_sha256
                        for r in self.rows), 'review evidence changed')
        return item

    def handoff(self,plan):
        answer=read(self.root/'drafts/review/answer.json')
        self.confirm('review',answer,plan)
        gate=read(self.root/'inspection/review.json')
        self.campaign.check()
        keys=gate['keys'] if self.live else list(row810.FIELDS[:2])
        selected=row810.select(self.context(),answer,keys)
        first=self.rows[0]
        require(gate['source']==digest(answer) and gate['allow'] is True
                and first['decision']=='VERIFIED' and digest(answer)==first['diagnosis_sha256']
                and digest(read(self.root/'diagnosis.json'))==digest(row810.validate(self.context(),answer))
                and digest(gate)==first['inspection_sha256']
                and digest(selected)==first['handoff_sha256']==digest(read(self.root/'handoff.json'))
                and digest(first)==digest(read(self.root/'calls/review/meter.json')),'review evidence changed')
        return answer

    def reference(self):
        plan=super().reference()
        self.campaign.start(experiment())
        evidence = row810.review_evidence(self._feedback())
        self.review_evidence_sha256 = digest(evidence)
        manager.dump(self.root/'review_evidence.json', evidence)
        review=self.phase('review',plan)
        first=self.rows[0]
        first['decision']='REVIEW_REJECT'
        self.confirm('review',review,plan)
        proof=row810.validate(self.context(),review)
        require(proof['review_evidence_sha256'] == self.review_evidence_sha256,
                'diagnosis used different evidence')
        manager.dump(self.root/'diagnosis.json',proof)
        approval=self.inspect('review',review)
        gate=read(self.root/'inspection/review.json')
        require(digest(gate)==approval,'inspection changed')
        keys=gate['keys'] if self.live else list(row810.FIELDS[:2])
        notes=row810.select(self.context(),review,keys)
        manager.dump(self.root/'handoff.json',notes)
        first.update(decision='VERIFIED',diagnosis_sha256=digest(review),inspection_sha256=approval,
                     handoff_sha256=digest(notes),reviewed_at=time.time())
        manager.dump(self.root/'calls/review/meter.json',first)
        self.handoff(plan)
        self.within()
        return plan

    def payload(self,slot,plan):
        super().check_reference(plan)
        notes=self.handoff(plan) if slot=='code' else None
        return row810.request(slot,self.context(),notes)

    def reserve(self,slot,elapsed,body,plan):
        rows=self.rows
        notes=self.handoff(plan) if slot=='code' else None
        if not self.live and rows:
            rows=[dict(r,prompt=row87.token_bound(row810.request('review',self.context())),
                       generated=128) for r in rows]
        self.campaign.check()
        return row810.reserve(slot,rows,elapsed,body,self.context(),notes)

    def phase(self,slot,plan=None):
        body=self.payload(slot,plan)
        try:
            answer=self.dispatch(row810.ROLES[slot],1,slot,row810.profile(slot),body,
                                 lambda t:self.reserve(slot,t,body,plan))
        finally:
            if self.rows and self.rows[-1]['slot'] == slot:
                self.rows[-1]['review_evidence_sha256'] = self.review_evidence_sha256
        manager.dump(self.root/'drafts'/slot/'answer.json',answer)
        if self.live:
            require(self.rows[-1]['prompt']<=row87.token_bound(body)
                    and sum(r['prompt']+r['generated'] for r in self.rows)<=4096,'token ceiling')
        self.confirm(slot,answer,plan)
        if slot=='code':
            state=comparison(self.context()['source'],answer)
            manager.dump(self.root/'equality.json',state)
            if state['kind']!='CHANGED':
                self.rows[-1]['decision']='UNCHANGED_REJECT' if state['identical'] else state['kind']+'_REJECT'
                raise ValueError('unchanged, cosmetic or invalid resubmission')
        return answer

    def inspect(self,slot,answer):
        approval=super().inspect(slot,answer)
        if slot=='code':
            self.handoff(read(self.root/'trace.json'))
            self.confirm('code',answer,read(self.root/'trace.json'))
            row=self.rows[-1]
            row['decision']='BEHAVIOR_REJECT'
            result=screen(self.context()['source'], answer[row87.ROW])
            manager.dump(self.root/'behavior.json',result)
            row['behavior_sha256']=digest(result)
            if result['action']!='INDEPENDENT_REVIEW':
                row['decision']=result['outcome']+'_REJECT'
                raise ValueError('escalate '+result['outcome'])
        return approval

    def check_reference(self,plan):
        super().check_reference(plan)
        if len(self.rows)==2:
            self.handoff(plan)
            if 'behavior_sha256' in self.rows[-1]:
                require(digest(read(self.root/'behavior.json'))==self.rows[-1]['behavior_sha256'],
                        'behavior evidence changed')
            answer=read(self.root/'drafts/code/answer.json')
            require(digest(comparison(self.context()['source'],answer))==digest(read(self.root/'equality.json')),
                    'source comparison changed')
