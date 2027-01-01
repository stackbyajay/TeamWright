"""Recheck Digest #001 against fresh assignments, using controlled failures only."""
from hashlib import sha256
import json
from unittest.mock import patch

from aura import oracles813 as grade, protocol813 as gate
from aura.engineering import require, digest
from tests.test_protocol813 import exercise
from tools.qualify813 import tasks, pins, private_plan, LINES, packet


def challenge_reference(tag):
    """Break only one hidden answer. Leave the public example and probes unchanged."""
    reference = grade._EXPECT[tag]
    args, expected = grade._CONTROLS[tag][0]

    def corrupt(*inputs):
        if list(inputs) != args:
            return reference(*inputs)
        return expected + [0] if type(expected) is list else expected + 1

    with patch.dict(grade._EXPECT,{tag:corrupt}):
        try:
            grade.compare(tag,corrupt)
        except ValueError as exc:
            require(str(exc)=='control mismatch '+tag,'unexpected rejection')
            return True
    raise ValueError('bad reference accepted')


def reject_bad_submission(task,row):
    """Even after two scripted positive readings, the original broken source must fail."""
    tag=task['id']
    keys=pins()
    plan=private_plan(task,row,keys)
    roles=plan['roles']
    current=gate.context(packet(task,'diagnose')['task'],**keys)
    events=[]
    def add(role,kind,payload):
        events.append(gate.event(plan,roles[role],kind,payload))
    add('diagnostician','reserve_diagnosis',plan['context']['task'])
    answer=dict(grade.probe_key(tag),line=LINES[tag][0],distinguishing=grade.distinguishing_probe(tag),
                cause='Synthetic branch exercise only.')
    add('diagnostician','diagnose',answer)
    votes={}
    for actor in ('reader1','reader2'):
        reading=dict(answer=digest(answer),mechanism=True,accurate=True,no_fix=True,
                     why='Offline fixture only.',nonce=digest(['fixture',actor,tag]))
        votes[actor]=reading
        add(actor,'commit',gate.commitment(plan,roles[actor],reading))
    for actor in ('reader2','reader1'):
        add(actor,'reveal',votes[actor])
    add('developer','reserve_repair',dict(request=plan['repair_input'],approvals=digest(events[1:6])))
    add('developer','submit',task['starter'])
    require(gate.replay(plan,events,current=current)['status']=='AWAIT_VERIFIER','unexpected gate')
    observed=grade.compare(tag,grade._starter(tag))
    require(observed['candidate_failures']==row['original_failures']>0 and observed['status']=='FAIL',
            'starter must reproduce the defect')
    measured=dict(plan=digest(plan),source=sha256(task['starter'].encode()).hexdigest(),result=observed)
    add('verifier','verify',digest(measured))
    try:
        gate.replay(plan,events,current=current,measured=measured)
    except ValueError as exc:
        require('unsuccessful independent comparison' in str(exc),'wrong rejection reason')
        return True
    raise ValueError('broken starter reached sign-off')


def run():
    panel=tasks.public_tasks()
    data={r['id']:r for r in grade.audit()}
    rejected=sum(reject_bad_submission(t,data[t['id']]) for t in panel)
    caught=sum(challenge_reference(t['id']) for t in panel)
    cases=exercise()
    require(len(data)==len(panel)==rejected==caught==20 and not cases['missed']
            and cases['valid']=='OWNER_REVIEW' and 'OWNER_REVIEW' not in cases['incomplete']
            and cases['uncertain']==['UNCERTAIN_SPENT']*2,'unexpected acceptance')
    return dict(mode='OFFLINE_NEGATIVE_CONTROLS',bad_starters_rejected=rejected,
                bad_references_rejected=caught,protocol=cases,provider_calls=0)


if __name__=='__main__':
    print(json.dumps(run(),sort_keys=True,indent=2))
