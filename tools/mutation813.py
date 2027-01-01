"""Two regression cases for the public practice bank."""
import json
from aura import oracles813 as grade


def check():
    output=[]
    def same_list(*args):
        output[:]=grade._EXPECT['audio-01'](*args)
        return output
    result=grade.compare('audio-01',same_list)
    _,_,_,probe_b=grade._RIVALS['boundaries-01']
    _,offset=grade._TASKS['boundaries-01']['probes'][1]
    return dict(reused_output=dict(verdict=result['status'],passes=result['candidate_passes'],
                                   cases=result['total'],controls=result['controls_passed']),
                capped_offset=dict(recorded=probe_b,computed=min(2,offset)))
if __name__=='__main__':
    print(json.dumps(check(),sort_keys=True,indent=2))
