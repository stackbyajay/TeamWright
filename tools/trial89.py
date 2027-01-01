"""Bind a single correction to the original inspected model response and rejection."""
from hashlib import sha256
from pathlib import Path
from aura import budget84, manager, row87, row88, row89
from aura.dialogue import read
from aura.engineering import digest, require
from tools.trial85 import BASE
from tools.trial88 import MeasuredRowTrial

PINS = {
    'calls/code/reply.json':'9af569d88ba5cafc304a1a81a72d8ca4f1c1ccbafd5b0f3c280d2bd3a881dd19',
    'drafts/code/public.json':'918f54414ec0af528cbbcae5f3dd16d47c2400742d82ceed37f96c88e7922206',
    'result.json':'6d937628858c85ad60461b0073cee5da491bc8e02a969606c71c3d5875c33bba',
}


def rejection(folder):
    folder=Path(folder)
    saved={k:(folder/k).read_bytes() for k in PINS}
    require({k:sha256(raw).hexdigest() for k,raw in saved.items()}==PINS, 'changed prior evidence')
    result=read(folder/'result.json')
    prompt,generated,answer=budget84.decode(saved['calls/code/reply.json'])
    meter=read(folder/'calls/code/meter.json')
    approval=read(folder/'inspection/code.json')
    require(result['status']=='BLOCKED' and result['rows']==[meter] and meter['decision']=='PUBLIC_REJECT'
            and (prompt,generated)==(meter['prompt'],meter['generated'])
            and meter['reply_sha256']==PINS['calls/code/reply.json']
            and (folder/'calls/code/request.json').read_bytes()==row88.request()
            and approval['allow'] is True and approval['source']==digest(answer)
            and answer==read(folder/'drafts/code/answer.json')
            and (folder/'drafts/code/encode_row.py').read_bytes()==answer[row87.ROW].encode()
            and not (folder/'product').exists(), 'wrong preceding attempt')
    item=row89.feedback(answer[row87.ROW],read(folder/'trace.json'),read(folder/'drafts/code/public.json'))
    require(sha256(row89.request(item)).hexdigest()==row89.REQUEST, 'changed correction context')
    return item


class CorrectionTrial(MeasuredRowTrial):
    policy=row89
    live_flag='confirmed-local-row89'
    archive=BASE/'evidence/rejected88'

    def reference(self):
        manager.dump(self.root/'feedback.json',rejection(self.archive))
        return super().reference()

    def check_reference(self,plan):
        super().check_reference(plan)
        require(digest(read(self.root/'feedback.json'))==digest(rejection(self.archive)),
                'correction context changed')

    def payload(self,slot,plan):
        require(slot=='code','code only')
        self.check_reference(plan)
        return row89.request(read(self.root/'feedback.json'))

    def reserve(self,slot,elapsed,body,plan):
        require(slot=='code','code only')
        self.check_reference(plan)
        return row89.reserve(self.rows,elapsed,body,read(self.root/'feedback.json'))
