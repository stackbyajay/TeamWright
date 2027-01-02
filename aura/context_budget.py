"""Plan complete, offline handoffs for the paired delivery exercise.

The limit is UTF-8 envelope bytes plus caller-reserved overhead. This is not a
token meter. An adapter that wraps or re-encodes this payload must account for
its actual wire request before dispatching it.
"""
from hashlib import sha256
import json

from . import paired_delivery
from .engineering import require, unique_object


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                      allow_nan=False)


def _suffix(files):
    return '\n\nEarlier files\n' + _json(files)


def decode(payload):
    """Recover the exact legacy prompt and response schema for offline comparison.

    Decoding does not authenticate the files or their visibility. Use replay
    with the independently retained stage, prior submissions and budget first.
    """
    require(type(payload) is str and payload, 'no handoff payload')
    body = json.loads(payload, object_pairs_hook=unique_object)
    require(type(body) is dict and set(body) in ({'prompt', 'schema'}, {'prompt', 'schema', 'files'})
            and type(body['prompt']) is str and type(body['schema']) is dict
            and _json(body) == payload, 'invalid handoff envelope')
    prompt = body['prompt']
    if 'files' in body:
        files = body['files']
        require(type(files) is dict and set(files) in ({'draft'}, {'draft', 'test'}),
                'invalid handoff files')
        for stage, answer in files.items():
            paired_delivery.validate(stage, answer)
        prompt += _suffix(files)
    return prompt, body['schema']


def plan(brief, arm, stage, prior, *, limit, overhead=1024):
    """Produce one complete envelope, or a hold with no sendable payload.

    Prefer the existing prompt. If it cannot fit, encode the visible files
    directly as a JSON object so newlines, quotes and backslashes are escaped
    only once. Never cut a field, drop a test or borrow another stage's limit.
    """
    require(type(limit) is int and limit > 0 and type(overhead) is int and overhead >= 0,
            'expected positive byte limit and nonnegative overhead')
    require(type(brief) is str and type(prior) is dict, 'invalid handoff input')
    prompt, schema = paired_delivery.build(brief, arm, stage, prior)
    inline = _json(dict(prompt=prompt, schema=schema))
    inline_bytes = len(inline.encode())
    payload, form = inline, 'inline'
    # Never consult a hidden draft when choosing a representation. Otherwise
    # even the receipts or a size hold could reveal information to the tester.
    visible = stage == 'final' or (stage == 'test' and arm == 'solo')
    if inline_bytes + overhead > limit and visible:
        suffix = _suffix(prior)
        require(prompt.endswith(suffix), 'unexpected handoff layout')
        compact = _json(dict(prompt=prompt[:-len(suffix)], schema=schema, files=prior))
        if len(compact.encode()) < inline_bytes:
            payload, form = compact, 'files'
    require(decode(payload) == (prompt, schema), 'lossy handoff')
    raw = payload.encode()
    upper = len(raw) + overhead
    ready = upper <= limit
    return dict(arm=arm, stage=stage, status='READY' if ready else 'HOLD_INPUT_SIZE',
                bytes=len(raw), upper=upper, overhead=overhead, limit=limit, format=form,
                inline_bytes=inline_bytes, saved_bytes=inline_bytes - len(raw),
                sha256=sha256(raw).hexdigest(), payload=payload if ready else None,
                provider_calls=0, charge_nusd=0)


def replay(receipt, brief, arm, stage, prior, *, limit, overhead=1024):
    """Recompute from trusted inputs, including withheld payloads and exact types."""
    expected = plan(brief, arm, stage, prior, limit=limit, overhead=overhead)
    require(type(receipt) is dict and _json(receipt) == _json(expected),
            'handoff does not match the agreed request and budget')
    return expected


def pair(brief, stage, prior_by_arm, *, limit, overhead=1024):
    """Keep both outcomes, even when only one request fits the shared ceiling."""
    require(type(prior_by_arm) is dict and set(prior_by_arm) == set(paired_delivery.ARMS),
            'provide both independent submission histories')
    return {arm: plan(brief, arm, stage, prior_by_arm[arm], limit=limit, overhead=overhead)
            for arm in paired_delivery.ARMS}
