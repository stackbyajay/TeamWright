"""Operator-side adapters for the frozen v0.8.13 qualification protocol.

This replays the evidence supplied by a trusted caller. It does not send a
request, sign a vote, execute a submission or confer spending authority.
The caller authenticates actors and records both commitments before obtaining
either reveal. On resume compare the original plan digest to plan_for() with
a freshly measured environment. Persist all attempts in the operator journal.
"""
from functools import lru_cache
from hashlib import sha256
import re

from tools import qualify813 as bank
from . import protocol813 as gate
from .engineering import digest, require

# These are the canonical JSON digests of the original offline manifest and
# its component pins. A new bank requires its own reviewed qualification plan.
_MANIFEST = 'b8b085024dc1827f88a3656699dcb50afae94f084c9a45304e5f729e406f5ef8'
_COMPONENTS = '9f4dd6219151b8dec3f64fdf9a98d771b84ced09888da28c7b776709e3ea9ecd'
_READERS = ('muse', 'chatgpt')
_ROLES = dict(diagnostician='carbon-diagnostician', reader1=_READERS[0],
              reader2=_READERS[1], developer='carbon-developer',
              verifier='independent-verifier', lead='lead')
_CRITERIA = ('mechanism', 'accurate', 'no_fix')


@lru_cache(maxsize=1)
def _sealed_rows():
    manifest = bank.prepare()
    require(digest(manifest) == _MANIFEST, 'qualification manifest changed')
    return {row['id']: row for panel in manifest['panels'] for row in panel['assignments']}


def plan_for(task_id, environment):
    """Bind one frozen assignment to a measured environment digest and the six roles."""
    pins = bank.pins()
    require(digest(pins) == _COMPONENTS, 'qualification components changed')
    require(type(environment) is str and re.fullmatch('[0-9a-f]{64}', environment)
            and environment != pins['environment'], 'operator environment digest required')
    require(type(task_id) is str and task_id in bank.LINES, 'unknown task')
    row = _sealed_rows()[task_id]
    task = next(t for t in bank.tasks.public_tasks() if t['id'] == task_id)
    plan = bank.private_plan(task, row['baseline'], pins)
    require(digest(plan) == row['plan']
            and digest(bank.packet(task, 'diagnose')) == row['diagnosis_packet']
            and digest(bank.packet(task, 'repair')) == row['repair_packet'],
            'frozen assignment changed')
    plan['roles'] = _ROLES.copy()
    plan['context']['environment'] = environment
    return plan


def _diagnosed(plan, diagnosis):
    require(type(plan) is dict and type(plan.get('context')) is dict, 'missing plan')
    current = plan_for(plan.get('id'), plan['context'].get('environment'))
    require(digest(current) == digest(plan), 'wrong operator plan')
    actor = _ROLES['diagnostician']
    events = [gate.event(plan, actor, 'reserve_diagnosis', current['context']['task']),
              gate.event(plan, actor, 'diagnose', diagnosis)]
    gate.replay(plan, events, current=current['context'])
    return events


def reading(plan, diagnosis, actor, *, why, mechanism, accurate, no_fix, nonce):
    """Record one reader's explicit findings, including dissent. Never infer a vote."""
    _diagnosed(plan, diagnosis)
    result = dict(actor=actor, answer=digest(diagnosis), why=why, mechanism=mechanism,
                  accurate=accurate, no_fix=no_fix, nonce=nonce)
    _payload(diagnosis, result)
    return result


def _payload(diagnosis, reveal):
    keys = {'actor', 'answer', 'why', 'nonce', *_CRITERIA}
    require(type(reveal) is dict and set(reveal) == keys and reveal['actor'] in _READERS
            and reveal['answer'] == digest(diagnosis), 'unbound reading')
    require(type(reveal['why']) is str and reveal['why'].strip(), 'reader rationale required')
    require(all(type(reveal[k]) is bool for k in _CRITERIA), 'explicit votes required')
    nonce = reveal['nonce']
    require(type(nonce) is str and re.fullmatch('[0-9a-f]{64}', nonce), '32-byte hex nonce required')
    return {k: v for k, v in reveal.items() if k != 'actor'}


def commitment(plan, diagnosis, reading):
    """Share only the returned commitment until both readers have committed."""
    _diagnosed(plan, diagnosis)
    data = _payload(diagnosis, reading)
    return gate.commitment(plan, reading['actor'], data)


def _history(plan, diagnosis, commits, readings):
    rows = _diagnosed(plan, diagnosis)
    for record in (commits, readings):
        require(type(record) is dict and set(record) == set(_READERS), 'both readers required')
    for actor in _READERS:
        rows.append(gate.event(plan, actor, 'commit', commits[actor]))
    for actor in _READERS:
        data = _payload(diagnosis, readings[actor])
        require(readings[actor]['actor'] == actor, 'reader identity changed')
        rows.append(gate.event(plan, actor, 'reveal', data))
    return rows


def review(plan, diagnosis, commits, readings):
    """Return REPAIR_ELIGIBLE or raise ValueError. No reservation is made here."""
    rows = _history(plan, diagnosis, commits, readings)
    return gate.replay(plan, rows, current=plan['context'])


def finish(plan, diagnosis, commits, readings, source, verification):
    """Replay a recorded completion after independent verification and lead acknowledgement.

    The caller must match the exact inspected source against the submission receipt
    and obtain verification directly from oracles813.compare on that source in the
    trusted evaluator. Counts alone cannot authenticate the origin of a measurement.
    """
    rows = _history(plan, diagnosis, commits, readings)
    require(type(source) is str and source.strip(), 'missing inspected submission')
    reservation = dict(request=plan['repair_input'], approvals=digest(rows[1:]))
    rows.append(gate.event(plan, _ROLES['developer'], 'reserve_repair', reservation))
    rows.append(gate.event(plan, _ROLES['developer'], 'submit', source))
    measured = dict(plan=digest(plan), source=sha256(source.encode()).hexdigest(), result=verification)
    rows.append(gate.event(plan, _ROLES['verifier'], 'verify', digest(measured)))
    rows.append(gate.event(plan, _ROLES['lead'], 'finish', digest(rows)))
    return gate.replay(plan, rows, current=plan['context'], measured=measured)
