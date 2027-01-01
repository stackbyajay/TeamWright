"""Paired diagnosis and unassisted or menu-assisted repair for bounded predicates."""
import ast
import json
from itertools import combinations, product

from . import hybrid73, providers, repair72, tools70, feedback71
from .engineering import digest, require
from .investigation75 import verified_record, artifact, record_job
from .trace66 import CONFIG

NAMES = dict(slew=['old','target','step','reading'], lanes=['lane','count','mapped'],
             crop=['width','keep','start'], planar=['index','channels','frames','slot'])
TOTALS = dict(slew=8640, lanes=4323, crop=22139, planar=27270)
CONTRACTS = {
    'slew': 'A motor controller updates old toward target on one tick. Infer the step limiter from traces. True iff reading is the updated value. old, target and reading 0..11, step 1..5.',
    'lanes': 'A bridge rewires numbered lanes in pairs. Infer its edge behavior. True iff lane is routed to mapped. count 2..23, lane and mapped 0..count-1.',
    'crop': 'A camera keeps a centered window of keep pixels from a line of width pixels. Infer how its firmware handles a spare pixel. True iff start is the first kept zero-based index. width 2..40, keep 1..width, start 0..width-1.',
    'planar': 'An audio converter remaps interleaved samples, input in frame order then channel order. Infer the output layout. True iff the input index is stored in output slot. channels 2..5, frames 2..11, index and slot 0..channels*frames-1.'
}
SEEDS = dict(slew='reading == old', lanes='mapped == lane', crop='start == width - keep',
             planar='slot == index')
INPUTS = {
    'slew': [[2,4,2,4],[4,2,2,2],[3,6,3,3],[5,2,3,6],[6,7,1,4],[7,5,2,5],[1,8,2,3]],
    'lanes': [[0,4,1],[1,4,0],[2,6,3],[5,8,5],[3,10,5],[6,10,0],[7,9,6]],
    'crop': [[8,4,2],[12,6,3],[7,3,2],[8,6,2],[9,5,3],[4,4,0],[8,5,2]],
    'planar': [[0,2,2,0],[1,3,3,3],[2,3,3,6],[5,4,4,5],[2,4,4,1],[4,3,3,6],[1,2,5,5]]
}
# The behavior labels below are private to the instrument. Only descriptions are shown.
FAMILIES = {
    'slew': [
        ('Move by at most step toward target in either direction and stop at target.',
         'reading == (old + step if target > old + step else old - step if target < old - step else target)'),
        ('Always jump to target.', 'reading == target'),
        ('Limit upward motion to step but allow an immediate drop to target.',
         'reading == (old + step if target > old + step else target)'),
        ('Limit downward motion to step but allow an immediate rise to target.',
         'reading == (old - step if target < old - step else target)')],
    'lanes': [
        ('Swap adjacent pairs starting at zero and leave an unpaired last lane unchanged.',
         'mapped == (lane - 1 if lane % 2 else lane + 1 if lane + 1 < count else lane)'),
        ('Swap adjacent pairs starting at zero and drop an unpaired last lane.',
         'mapped == (lane - 1 if lane % 2 else lane + 1)'),
        ('Swap adjacent pairs starting at zero and send an unpaired last lane to lane zero.',
         'mapped == (lane - 1 if lane % 2 else (lane + 1) % count)'),
        ('Swap pairs only for even counts, otherwise pass every lane through unchanged.',
         'mapped == (lane if count % 2 else lane - 1 if lane % 2 else lane + 1)')],
    'crop': [
        ('Discard any extra pixel from the left margin.', 'start == (width - keep + 1) // 2'),
        ('Discard any extra pixel from the right margin.', 'start == (width - keep) // 2'),
        ('For an odd discarded count, use the larger left margin only if width is odd.',
         'start == (width - keep + width % 2) // 2'),
        ('For an odd discarded count, use the larger left margin only if keep is odd.',
         'start == (width - keep + keep % 2) // 2')],
    'planar': [
        ('Group by channel in ascending order, then increasing frame within each channel.',
         'slot == (index % channels) * frames + index // channels'),
        ('Treat frames as the channel count and channels as the frame count when transposing.',
         'slot == (index % frames) * channels + index // frames'),
        ('Use channel number times channels plus the frame number.',
         'slot == (index % channels) * channels + index // channels'),
        ('Use channel number times frames plus index divided by frames rounded down.',
         'slot == (index % channels) * frames + index // frames')]
}
# Extra decoys, used only in the code menus. No answer key in the worker request.
OMIT = {'lanes':'mapped == (lane - 1 if lane % 2 or lane + 1 == count else lane + 1)',
        'planar':'slot == (index % frames) * channels + index // channels'}
ORDER = {d:(['fixed','active'] if i%2==0 else ['active','fixed']) for i,d in enumerate(NAMES)}
ARMS = dict(slew=['ai','det','hybrid'], lanes=['hybrid','det','ai'],
            crop=['det','ai','hybrid'], planar=['hybrid','ai','det'])


def permutation(d, purpose):
    return sorted(range(4),key=lambda i: digest(['TW076',d,purpose,i]))


def layout(d):
    ids = list('ABCD')
    hypotheses = permutation(d,'diagnostic')
    options = permutation(d,'code')
    # Precommit to different positions for every corresponding behavior.
    for attempt in range(1,100):
        if all(i!=j for i,j in zip(hypotheses,options)):
            break
        options = permutation(d,'code'+str(attempt))
    require(all(i!=j for i,j in zip(hypotheses,options)),'overlapping order')
    labels = ['R'+'KPUY'[i] for i in permutation(d,'identifiers')]
    family = FAMILIES[d]
    hypotheses_by_id = {k:family[i][1] for k,i in zip(ids,hypotheses)}
    menu = {k:(OMIT[d] if i==0 and d in OMIT else family[i][1]) for k,i in zip(labels,options)}
    return hypotheses_by_id,[family[i][0] for i in hypotheses],ids[hypotheses.index(0)],menu


ALTERNATIVES, DESCRIPTIONS, CORRECT, MENUS = (
    {d:layout(d)[index] for d in NAMES} for index in range(4))


def space(d):
    if d=='slew':
        yield from product(range(12),range(12),range(1,6),range(12))
    elif d=='lanes':
        for n in range(2,24):
            yield from product(range(n),[n],range(n))
    elif d=='crop':
        for w in range(2,41):
            yield from product([w],range(1,w+1),range(w))
    else:
        require(d=='planar','unknown task')
        for c,f in product(range(2,6),range(2,12)):
            yield from product(range(c*f),[c],[f],range(c*f))


def tree(d,raw):
    return hybrid73.tree(d,raw,names=NAMES)


def outputs(d,source,rows):
    return hybrid73.run_rows(d,source,rows,names=NAMES)


def scores(d,rows,*,menu=False):
    choices = MENUS[d] if menu else ALTERNATIVES[d]
    return {k:sum(y is r[-1] for y,r in zip(outputs(d,src,rows),rows))
            for k,src in choices.items()}


def rank(d,counts):
    return min(counts,key=lambda k:(-counts[k],len(MENUS[d][k]),k))


def predictions(d,x):
    return {k:outputs(d,src,[x+[None,None]])[0] for k,src in ALTERNATIVES[d].items()}


def investigate(d,policy,public,measure):
    require(policy in ORDER[d] and [r[:-2] for r in public]==INPUTS[d][:6],'wrong panel')
    initial = scores(d,public)
    require(set(initial.values())=={6},'unbalanced hypotheses')
    exclude = set(map(tuple,INPUTS[d]))
    grid = sorted((x for x in space(d) if x not in exclude),key=lambda x:digest([d,x]))
    blanks = [[*x,None,None] for x in grid]
    matrix = {k:outputs(d,src,blanks) for k,src in ALTERNATIVES[d].items()}
    steps,rows = [],list(public)
    used, split = set(),set()
    for _ in range(2):
        counts = scores(d,rows)
        leaders = [k for k,v in counts.items() if v==max(counts.values())]
        fresh = [p for p in combinations(leaders,2) if p not in split]

        def gain(i):
            return sum(matrix[a][i]!=matrix[b][i] for a,b in fresh)

        candidates = (i for i in range(len(grid)) if i not in used)
        idx = next(candidates) if policy=='fixed' else max(candidates,key=gain)
        if policy=='active' and not gain(idx):
            break
        x = list(grid[idx])
        pred = {k:v[idx] for k,v in matrix.items()}
        row = measure(x)
        require(digest(row[:-2])==digest(x) and type(row[-1]) is bool and type(row[-2]) is bool
                and outputs(d,SEEDS[d],[row])[0] is row[-2],'bad measurement')
        steps.append(dict(input=x,predictions=pred,leaders=leaders,novel=gain(idx),row=row))
        rows.append(row)
        used.add(idx)
        split.update((a,b) for a,b in combinations(pred,2) if pred[a]!=pred[b])
    hits = scores(d,rows,menu=True)
    return dict(domain=d,policy=policy,public=digest(public),initial=rank(d,scores(d,public,menu=True)),
                steps=steps,scores=hits,selected=rank(d,hits))


def adjudicate(d,initial,revision,panel):
    require(initial in list('ABCD') and panel['domain']==d and panel['policy'] in ORDER[d],'bad identity')
    seen = set(map(tuple,INPUTS[d]))
    steps = panel['steps']
    require(1<=len(steps)<=2,'bad observation count')
    for s in steps:
        x,r = s['input'],s['row']
        require(type(x) is list and all(type(i) is int for i in x) and tuple(x) in space(d)
                and tuple(x) not in seen and digest(r[:-2])==digest(x),'invalid cited input')
        seen.add(tuple(x))
        pred = predictions(d,x)
        require(digest(pred)==digest(s['predictions']) and pred[CORRECT[d]] is r[-1]
                and outputs(d,SEEDS[d],[r])[0] is r[-2],'invalid observation')
    status,proof,effective = 'INVALID_REVISION',None,initial
    if (type(revision) is dict and set(revision)=={'choice','witness'}
            and revision['choice'] in list('ABCD') and type(revision['witness']) is int
            and 0<=revision['witness']<=len(steps)):
        k,i = revision['choice'],revision['witness']
        fits = all(s['predictions'][k] is s['row'][-1] for s in steps)
        if k==initial:
            status = ('CONFIRMED' if i else 'KEPT') if fits else 'CONTRADICTED'
        else:
            status = 'UNSUPPORTED_CHANGE'
            if i and fits:
                s = steps[i-1]
                pred,want = s['predictions'],s['row'][-1]
                if pred[initial] is not want:
                    status,effective = 'SUPPORTED_CHANGE',k
                    proof = dict(witness=i,input=s['input'],previous=pred[initial],replacement=pred[k],required=want)
    verified = effective==CORRECT[d] and status in ('CONFIRMED','KEPT','SUPPORTED_CHANGE')
    return dict(initial=initial,revision=revision,effective=effective,status=status,proof=proof,
                investigation=digest(panel),verified=verified)


def request(d,stage,public,*,panel=None,prior=None,decision=None):
    text = (CONTRACTS[d]+'\nFaulty predicate: '+SEEDS[d]+'\nMeasured ['+
            ', '.join(NAMES[d]+['current','required'])+']:\n'+json.dumps(public,separators=(',',':')))
    labels = list('ABCD')
    fields = dict(choice=dict(type='string',enum=labels))
    if stage!='initial':
        require(panel['domain']==d and panel['public']==digest(public),'foreign observations')
        text += '\nNew observations:'
        for i,s in enumerate(panel['steps'],1):
            text += f"\nRow {i}: "+json.dumps(s['row'],separators=(',',':'))
    if stage in ('initial','diagnosis'):
        require(decision is None,'private decision')
        text += '\nWhich behavior best explains the REQUIRED column?\n'
        text += '\n'.join(k+'. '+name for k,name in zip(labels,DESCRIPTIONS[d]))
        if stage=='initial':
            require(panel is None and prior is None,'blind first answer')
            text += '\nGive one provisional choice, even if several fit.'
        else:
            require(prior in labels,'missing initial decision')
            fields['witness'] = dict(type='integer',enum=list(range(len(panel['steps'])+1)))
            text += '\nPredictions for the new observations:'
            for i,s in enumerate(panel['steps'],1):
                text += f"\nRow {i}: "+json.dumps(s['predictions'])+' required='+json.dumps(s['row'][-1])
            text += (f'\nYour previous choice was {prior}. Keep it with witness 0 if it fits all rows. '
                     'Otherwise choose the one matching ALL rows and cite a new row number where your '
                     'PREVIOUS choice disagrees with required. Return choice and witness.')
    else:
        require(stage in ('ai','hybrid') and decision['verified'] is True and
                digest(decision)==digest(adjudicate(d,decision['initial'],decision['revision'],panel)),
                'unverified diagnosis')
        text += '\nVerified behavior: '+DESCRIPTIONS[d][labels.index(decision['effective'])]
        text += '\nRepair the predicate for all legal inputs. '+repair72.RULES.split('Return JSON')[0]
        if stage=='hybrid':
            text += ('\nThese optional patches may ALL be wrong. Select a patch by its R identifier '
                     'only if correct for every input. Otherwise write your own expression.\n')
            text += '\n'.join(k+' '+src for k,src in MENUS[d].items())
        text += ('\nReturn a JSON object with only the string field answer. It holds your Boolean expression'
                 +(' or the selected R identifier' if stage=='hybrid' else '')+
                 '. If unsure, answer ABSTAIN. No prose or markdown.')
        fields = dict(answer=dict(type='string'))
    schema = dict(type='object',required=list(fields),properties=fields,additionalProperties=False)
    return providers._chat_payload(CONFIG,'You are a Python engineer. Return only the requested JSON object.',text,schema)


def select(d,arm,reply,panel):
    require(panel['domain']==d,'foreign task')
    if arm=='det':
        require(reply is None,'unexpected inference')
        choice = rank(d,panel['scores'])
        return MENUS[d][choice],choice
    require(arm in ('ai','hybrid') and type(reply) is dict and set(reply)=={'answer'}
            and type(reply['answer']) is str,'bad response')
    raw = reply['answer']
    if raw=='ABSTAIN':
        return None,'ABSTAIN'
    if arm=='hybrid' and raw in MENUS[d]:
        return MENUS[d][raw],raw
    tree(d,raw)
    return raw,'WRITE'


def decision(d,new,grade,exposed):
    require(9<=len(exposed)<=11 and len(set(map(tuple,exposed)))==len(exposed)
            and set(map(tuple,INPUTS[d]))<=set(map(tuple,exposed)),'wrong exposure')
    return repair72.decision(d,SEEDS[d],new,grade,totals={d:(TOTALS[d],TOTALS[d]-len(exposed))})


def routine(d,raw):
    return 'def test_value('+', '.join(NAMES[d])+'):\n    return '+ast.unparse(tree(d,raw))+'\n'


def manifest(d,policy,arm,rows,probe):
    import sys
    from .investigation75 import manifest as queue_manifest
    return queue_manifest(d,policy,arm,rows,probe,study=sys.modules[__name__])
