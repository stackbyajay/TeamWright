"""Explain an index failure from public PCM inputs without correcting the answer."""
import json

from . import diagnosis65
from .engineering import require


def explain(case, answer):
    """Post-run diagnostics. A clean result is not an approval to repair."""
    diagnosis65.parse(diagnosis65.PREFIX + json.dumps(answer))
    rows=case['trace']
    block=answer['block']
    issues=[]
    if block >= len(rows):
        issues.append('BLOCK_OUT_OF_RANGE')
    else:
        row=rows[block]
        if row['observed']==row['required']:
            issues.append('BLOCK_NOT_WRONG')
        if any(r['observed']!=r['required'] for r in rows[:block]):
            issues.append('EARLIER_MISMATCH')
        if row['local']!=answer['local']:
            issues.append('WRONG_LOCAL')
        if row['start']+answer['local']!=answer['expected']:
            issues.append('INCONSISTENT_OFFSET')
    samples,width,limit=case['probe']
    require(samples and width>0 and limit>0,'invalid recording')
    start=(len(samples)-1)//width*width
    hit=answer['probe']
    if hit>=len(samples):
        issues.append('PROBE_OUTSIDE_RECORDING')
    elif hit<start:
        issues.append('PROBE_OUTSIDE_FINAL_PERIOD')
    elif abs(samples[hit])<limit:
        issues.append('PROBE_NOT_CLIPPED')
    elif any(abs(v)>=limit for v in samples[start:hit]):
        issues.append('EARLIER_CLIP_IN_FINAL_PERIOD')
    return issues
