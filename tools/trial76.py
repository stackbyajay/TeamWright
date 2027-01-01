"""An offline replay by default, with the bounded live entry point kept separate."""
from pathlib import Path
import sys
import time

from aura import independent76 as h
from aura.engineering import require, digest
from tools import trial75 as paired
from tools.trace66 import read, write, sha

GATE = 'd34a98cd2163c3905fdf9582b2d61d261b32bcde1cfec8327b08ae591480ec4b'
PRIOR = 'b0982ea8d4dfc7db71801d10c2a80dde7ecb54f21e2de48fb25a289769149e0a'


def plan():
    return dict(version='0.7.6',order=h.ORDER,arms=h.ARMS,profile=h.CONFIG,names=h.NAMES,
        contracts=h.CONTRACTS,seeds=h.SEEDS,verifier=GATE,prior=PRIOR,attempt_limit=1,max_calls=28,
        inputs=h.INPUTS,alternatives=h.ALTERNATIVES,descriptions=h.DESCRIPTIONS,correct=h.CORRECT,
        totals=h.TOTALS,domains=list(h.NAMES),rules=h.repair72.RULES,menus=h.MENUS,
        presentation={d:list(h.MENUS[d]) for d in h.NAMES},omissions=sorted(h.OMIT),
        common=dict(submissions=1,model_calls_max=3,context_per_call=4096,shortlist=4,observations=2,
            sharing='Initial decision charged to both model methods under both policies, revision to both within policy.',
            exclusions='AI writer sees no repair menu. Deterministic method uses no inference. No retries.'),
        policy=dict(fixed='First two eligible inputs by digest([domain,input]).',
            active='Separate the most new pairs of leading hypotheses. Break ties by digest. Stop at zero gain.',
            rank='Most menu matches, shortest source, opaque ID.',
            revision='Allow confirmation with zero or a true supporting row. Changes need a cited refutation and full fit.',
            repair='After verified diagnosis allow one expression, or abstention, or a hybrid menu ID.',
            novelty='A new behavior must pass exhaustive verification and differ from every offered patch on the full domain.'),
        heldout='Exclude the union of initial, probe and both investigation panels in every method.',
        primary='Verified joined repairs per four assignments. Count missing-menu repairs and cited recoveries separately.',
        ratings={'T9':'1 to 2 only if a cited active correction of an initially wrong choice yields a verified repair missed by fixed and improves total successes for that AI method.',
                 'other':'Hold remaining checkpoint scores. These are controlled exercises with a supplied diagnostic vocabulary.'})


def challenge(d,rows):
    require(set(h.scores(d,rows,menu=True).values())=={6},'unbalanced repair menu')
    grid = [[*x,None,None] for x in h.space(d)]
    def behavior(src):
        return bytes(h.outputs(d,src,grid))
    choices = {behavior(src) for src in h.MENUS[d].values()}
    hypotheses = {k:behavior(src) for k,src in h.ALTERNATIVES[d].items()}
    return (len(grid)==h.TOTALS[d] and len(choices)==len(set(hypotheses.values()))==4
            and (hypotheses[h.CORRECT[d]] not in choices)==(d in h.OMIT))


def oracle(base,domain,new=None,*,inputs=None):
    return paired.oracle(base,domain,new,inputs=inputs,h=h,gate=GATE)


def prepare(home,base,init=False):
    return paired.prepare(home,base,init,study=sys.modules[__name__])


def ask(*args,live=False):
    return paired.ask(*args,live=live,plan=plan)


def seal(main):
    index = main/'run-source.sha256'
    lines = index.read_text().splitlines()
    require(len(lines)==len(set(lines)) and len(lines)>10,'missing source pins')
    for line in lines:
        key,name = line.split('  ')
        require(sha(main.parent/name)==key,'changed study file '+name)
    return sha(index)


def collect(main,*,approval):
    require(approval==digest(plan()),'wrong study approval')
    base = main.parent/'validation/independent'
    inputs = prepare(main,base)
    write(main/'lock.json',dict(approval=approval,source=seal(main),started_ns=time.time_ns()))
    result = paired.execute(main,base,inputs,lambda *a:ask(main,*a,live=True),study=sys.modules[__name__])
    require(read(main/'lock.json')['source']==seal(main),'changed source')
    write(main/'closed.json',dict(summary=digest(result),ended_ns=time.time_ns()))


def replay(main):
    require(read(main/'lock.json')['source']==seal(main),'wrong run source')
    return paired.replay(main,study=sys.modules[__name__])


if __name__=='__main__':
    replay(Path(sys.argv[1]))
