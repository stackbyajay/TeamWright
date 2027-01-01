"""Choose informative PCM experiments and produce a bounded, data-only diagnosis."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import re

from . import pcm_trace80, predict81, trace82
from .engineering import digest, require

CONSENT = 'Use a deterministic PCM investigation for diagnosis only. Require a unique measured result, independent withheld validation and a separate repair worker.'
TOOL = 'pcm_investigation83'
WIDTHS = (6,3)
# Only this defect has a repair contract in the frozen WAV project.
CONTRACT = {'sample_offset':('C','i * channels + channel')}


def predictions(samples, channels):
    f = pcm_trace80.rail_positions(samples,channels)
    offsets = [[i*channels+c for i in hits] for c,hits in enumerate(f)]
    return dict(sample_offset=offsets, sample_rate_unchanged=f,
                fixed_stride_two=[[2*i+c for i in hits] for c,hits in enumerate(f)],
                byte_offset=[[2*i for i in row] for row in offsets],
                skip_first=[[i for i in row if i] for row in f],
                skip_renumber=[[i-1 for i in row if i] for row in f], swapped=f[::-1])


def survivors(traces):
    """Match exact reports including empty channels and event order."""
    require(type(traces) in (list,tuple) and traces,'measurements required')
    viable = None
    for record in traces:
        n, observed = record['channels'],record['observed']
        options = predictions(record['samples'],n)
        require(type(observed) is list and len(observed)==n and all(
            type(row) is list and len(row)<=4096 and all(type(v) is int and 0<=v<2**63 for v in row)
            for row in observed),'invalid observed channel positions')
        hits = {key for key,rows in options.items() if rows==observed}
        viable = hits if viable is None else viable & hits
    return sorted(viable)


def decide(traces):
    matches=survivors(traces)
    if 'sample_rate_unchanged' in matches:
        status='NO_FAILURE'
    elif not matches:
        status='UNKNOWN'
    else:
        status='UNIQUE' if len(matches)==1 else 'AMBIGUOUS'
    return dict(status=status,matches=matches,mechanism=matches[0] if status=='UNIQUE' else None)


def rank(samples,names,widths=WIDTHS):
    """Group hypotheses with identical predictions before seeing the actual result."""
    require(names and len(set(names))==len(names),'expected distinct explanations')
    require(len(widths)==len(set(widths)), 'duplicate widths')
    result=[]
    for width in widths:
        options=predictions(samples,width)
        require(set(names)<=set(options),'unknown hypothesis')
        groups=Counter(tuple(tuple(row) for row in options[k]) for k in names)
        result.append(dict(width=width,worst=max(groups.values())))
    return result


def select(samples,names,widths=WIDTHS):
    if len(names)<2:
        return None
    choices=rank(samples,names,widths)
    if choices:
        best=min(choices,key=lambda c:(c['worst'],c['width']))
        if best['worst']<len(names):
            return best['width']
    return None


def next_width(first):
    start=decide([first])
    require(start['status']=='AMBIGUOUS','expected an ambiguous failed stereo trace')
    width=select(first['samples'],start['matches'])
    require(width is not None,'no distinguishing probe available')
    return width


def build(traces):
    """Construct a diagnosis from measurements without consulting the private answer."""
    require(type(traces) is list and len(traces)==2,'expected exactly two traces')
    first,second=traces
    samples=first['samples']
    require(first['channels']==2 and samples==predict81.SAMPLES,'wrong trial input')
    chosen=next_width(first)
    require(second['channels']==chosen,'unplanned experiment')
    for t in traces:
        n=t['channels']
        frames=pcm_trace80.rail_positions(samples,n)
        expected=dict(version=2,source_sha256=first['source_sha256'],samples=samples,channels=n,
                      signals=[samples[k::n] for k in range(n)],frames=frames,observed=t['observed'],
                      events=trace82.make_events(frames,t['observed'],frames))
        require(digest(t)==digest(expected),'inconsistent observed evidence')
    before=survivors([first])
    conclusion=decide(traces)
    name=conclusion['mechanism']
    require(name in CONTRACT,'unsupported or unverified failure mechanism')
    cause,rule=CONTRACT[name]
    mismatch=next((e for e in first['events'] if e['actual']!=e['required']),None)
    require(mismatch is not None,'no confirmed mismatch')
    probe,=pcm_trace80.rail_positions(predict81.PROBE,2)[1]
    answer=dict(cause=cause,rule=rule,prediction=first['observed'],block=mismatch['channel'],
                local=mismatch['actual'],expected=mismatch['required'],probe=probe)
    return dict(version=3,traces=traces,matches=[before,conclusion['matches']],choices=rank(samples,before),
                selected=chosen,mechanism=name,answer=answer)


def load(home,deps,faulty,receipt,*,create=False):
    """Reconstruct the conclusion and check the separately supplied held-out proof."""
    from .dialogue import read
    home=Path(home)
    first=trace82.load(home,deps,faulty,receipt,create=create)
    path,check=home/'investigation.json',home/'checks/investigation.json'
    require(not path.is_symlink() and not check.is_symlink(),'linked investigation')
    record,proof=read(path),read(check)
    require(digest(build(record['traces']))==digest(record)
            and digest(record['traces'][0])==digest(first),'changed diagnosis or measured source')
    held=proof.get('heldout_sha256')
    require(type(held) is str and re.fullmatch('[0-9a-f]{64}',held) and
            digest(proof)==digest(dict(status='PASS',role='investigation',unique=True,width=5,
                investigation_sha256=sha256(path.read_bytes()).hexdigest(),heldout_sha256=held)),
            'independent held-out check missing')
    pins=dict(investigation_id=digest(record),investigation_check=digest(proof))
    if create:
        receipt.update(pins)
    require(all(receipt.get(k)==v for k,v in pins.items()),'unbound investigation proof')
    return record['answer']


def explains(obj):
    """Only this public projection reaches the model. Never include the held-out case."""
    require(trace82.assess(obj)['status']=='CONSISTENT','unverified diagnosis')
    return ('Verified diagnosis: the original scanner reports interleaved sample offsets '
            f"({obj['rule']}) instead of per-channel frame numbers. "
            f"At channel {obj['block']} it reports {obj['local']} where the required frame is {obj['expected']}.")


def tool_task(limits,name):
    return name=='c' and limits.get('wav_prediction')=='v3' and limits.get('tool_tasks')==['c']


def check_tool_receipt(receipt):
    expected=dict(provider='tool',requested_model=None,max_output=0,input_tokens=0,output_tokens=0,
                  prediction_mode='deterministic',tool=TOOL,turns=[],prediction_records=[])
    require(all(k in receipt and digest(receipt[k])==digest(v) for k,v in expected.items())
            and 'reported_model' not in receipt,'invalid deterministic receipt')


def delivery(home,dependencies,receipt,*,create=False):
    """Reopen the independently checked explanation for the model consumer."""
    from .dialogue import read
    answer=read(home/'reviewed/diagnosis.json')
    require(dependencies['c']=={'diagnosis.py':predict81.assignment(trace82.original(answer))}
            and trace82.assess(answer)['status']=='CONSISTENT','inconsistent tool output')
    if create:
        receipt['diagnosis_id']=digest(answer)
    require(receipt.get('diagnosis_id')==digest(answer),'unbound explanation')
    return answer
