"""Current queue handoff. Keep the locked experiment's stricter rule in investigation75."""
from . import investigation75 as h
from .engineering import digest, require


def resolve(d,initial,revision,panel):
    """A confirming row can accompany an unchanged diagnosis. A change needs a refutation."""
    require(panel['domain']==d and initial in list('ABCD'),'different task')
    steps=panel['steps']
    require(len(steps)<=2 and len({tuple(x['input']) for x in steps})==len(steps),'bad witness set')
    for step in steps:
        x=step['input']
        require(type(x) is list and all(type(n) is int for n in x) and tuple(x) in h.space(d)
                and x not in h.INPUTS[d] and digest(step['row'][:-2])==digest(x),'wrong witness')
        pred=h.predictions(d,x)
        require(digest(pred)==digest(step['predictions']) and step['row'][-1] is pred[h.CORRECT[d]]
                and step['row'][-2] is h.outputs(d,h.SEEDS[d],[step['row']])[0],'inconsistent observation')
    result=h.adjudicate(d,initial,revision,panel)
    if (type(revision) is dict and set(revision)=={'choice','witness'}
            and revision['choice']==initial and type(revision['witness']) is int
            and 1<=revision['witness']<=len(steps)
            and all(s['predictions'][initial] is s['row'][-1] for s in steps)):
        result.update(status='CONFIRMED',verified=initial==h.CORRECT[d])
    return result


def record(q,d,initial,revision):
    """Prepare only the receipt from this queue's reviewed measurements."""
    panel=h.verified_record(q,'investigate')
    result=resolve(d,initial,revision,panel)
    require(result['verified'],'unverified diagnosis')
    return dict(result,investigation=digest(panel))


def repair_request(q,d,arm,rows):
    """Recheck both predecessor artifacts before a future model request."""
    panel=h.verified_record(q,'investigate')
    recorded=h.verified_record(q,'diagnose')
    require(digest(recorded)==digest(record(q,d,recorded['initial'],recorded['revision'])),
            'changed diagnosis')
    require(arm in ('ai','hybrid') and panel['public']==digest(rows),'wrong worker input')
    return h.request(d,arm,rows,panel=panel,decision=recorded)
