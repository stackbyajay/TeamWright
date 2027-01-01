"""Summarise local request telemetry separately from acceptance and task estimates."""
from collections import Counter
from pathlib import Path

from .dialogue import read
from .engineering import digest, require
from .retrospective import report


def _rate(receipt, tokens, duration):
    count, ns = receipt.get(tokens), receipt.get(duration)
    if type(count) is int and type(ns) is int and count>0 and ns>0:
        return count*10**12//ns  # thousandths of a token per second
    return None


def measure(receipt):
    """One complete measurement. Never infer generation speed from total latency."""
    if receipt.get('provider')!='ollama' or receipt.get('status')!='AWAITING_INSPECTION':
        return None
    prompt = _rate(receipt,'input_tokens','prompt_eval_ns')
    output = _rate(receipt,'output_tokens','generation_ns')
    load = receipt.get('load_ns')
    if not prompt or not output or type(load) is not int or load<0:
        return None
    return dict(startup_ms=(load+999999)//1000000, prompt_milli_tps=prompt, output_milli_tps=output)


def calibrate(run):
    """Do not launch a benchmark. Use completed, reconciled Ollama responses only."""
    root = Path(run)
    data = report(root)
    require(data['overall']['outcome'] != 'UNVERIFIED', 'restore evidence before calibration')
    scope = read(root/'requirements.json')
    require(scope['agreement']['source']==data['source'] and
            scope['recommendation'].get('project_id')==data['project_id'],
            'calibrate an approved project with a named team')
    plan = scope['recommendation']
    result, skipped = {}, Counter()
    for k,row in data['tasks'].items():
        if not row.get('receipt_id'):
            skipped['no_receipt'] += 1
            continue
        rec = read(root/'receipts'/(k+'-1.json'))
        route = plan['routing']['assignments'][k]
        require(digest(rec)==row['receipt_id'] and rec['route']==route, 'unmatched calibration input')
        observed = measure(rec)
        if data['source']!='operator' or route['kind']!='ollama':
            skipped['fixture_or_other_provider'] += 1
        elif not observed:
            skipped['incomplete_or_timed_out'] += 1
        else:
            label = route['profile']
            item = result.setdefault(label, dict(fingerprint=route['fingerprint'], samples=[]))
            item['samples'].append(dict(task=k,receipt=row['receipt_id'],**observed))
    for item in result.values():
        samples = item['samples']
        item.update(startup_ms=max(s['startup_ms'] for s in samples),
                    prompt_milli_tps=min(s['prompt_milli_tps'] for s in samples),
                    output_milli_tps=min(s['output_milli_tps'] for s in samples))
    return dict(project_id=data['project_id'], mission=data['mission'], profiles=result,
                declared_resource=plan['management'].get('resource'), skipped=dict(skipped), calls_started=0,
                policy='Compare on the same host. These are observed speeds only. No skill, budget or estimate changed.')
