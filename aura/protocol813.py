"""Replay one trusted, append-only qualification journal without issuing a request.

The caller supplies the frozen plan, the current task/revision/oracle/environment
fingerprints, and measurements independently obtained on the inspected submission.
Event authors never supply the trusted inputs. The caller authenticates actors,
keeps the readers isolated until both commitments arrive, and durably reserves
each attempt before transmission. Replay alone cannot detect a rolled-back log.
"""
from hashlib import sha256
import re

from .engineering import digest, require

_PROBE_KEYS = ('actual', 'expected', 'line', 'distinguishing')
_ROLES = ('diagnostician', 'reader1', 'reader2', 'developer', 'verifier', 'lead')
_STEPS = ('reserve_diagnosis', 'diagnose', 'commit', 'commit', 'reveal', 'reveal',
          'reserve_repair', 'submit', 'verify', 'finish')
_STATES = ('NEW', 'DIAGNOSIS_RESERVED', 'COMMIT_READINGS', 'COMMIT_READINGS',
           'REVEAL_READINGS', 'REVEAL_READINGS', 'REPAIR_ELIGIBLE', 'REPAIR_RESERVED',
           'AWAIT_VERIFIER', 'AWAIT_LEAD', 'OWNER_REVIEW')


def _hash(s):
    return type(s) is str and re.fullmatch('[a-f0-9]{64}', s) is not None


def _fields(row, keys):
    require(type(row) is dict and set(row) == set(keys), 'unexpected or missing fields')


def _roles(roles):
    _fields(roles, _ROLES)
    require(all(type(v) is str and v.strip() for v in roles.values())
            and len({v.strip().casefold() for v in roles.values()}) == len(_ROLES),
            'roles must be independent')


def context(task, revision, oracle, environment):
    """Call again on resume, deriving each digest from current trusted inputs."""
    require(all(map(_hash, (revision, oracle, environment))), 'context must use SHA-256')
    return dict(task=digest(task), revision=revision, oracle=oracle, environment=environment)


def developer_input(task):
    """Keep both probe inputs, readings and diagnosis out of the developer packet."""
    packet = {key: task[key] for key in ('id', 'category', 'contract', 'starter')}
    packet['public'] = {key: task['public'][key] for key in ('args', 'actual', 'expected')}
    return packet


def _probe_digest(probes):
    _fields(probes, _PROBE_KEYS)
    require(type(probes['line']) is int and probes['line'] > 0
            and probes['distinguishing'] in ('A', 'B'), 'invalid diagnostic location or probe')
    for key in ('actual', 'expected'):
        values = probes[key]
        require(type(values) is list and len(values) == 2 and
                all(type(v) is int or (type(v) is list and all(type(n) is int for n in v))
                    for v in values), 'two exact probe outputs required')
    return digest(probes)


def freeze(task, baseline, probes, *, revision, oracle, environment, roles, also_lines=()):
    """Build a private plan from a public task, trusted audit row and two measured probes."""
    _roles(roles)
    require(type(task['probes']) is list and len(task['probes']) == 2,
            'two measured probes required')
    require(all(type(task[k]) is str and task[k].strip()
                for k in ('id', 'category', 'starter', 'contract')), 'invalid task')
    require(task['id'] == baseline['id'] and task['category'] == baseline['category'],
            'baseline belongs to another task')
    counts = {k: baseline[k] for k in ('total', 'original_passes', 'original_failures',
                                        'independent_controls')}
    require(all(type(v) is int and v > 0 for v in counts.values())
            and counts['total'] == counts['original_passes'] + counts['original_failures'],
            'incomplete baseline')
    primary = _probe_digest(probes)
    require(type(also_lines) is tuple, 'alternative lines must be a fixed tuple')
    allowed = (probes['line'],) + also_lines
    nlines = len(task['starter'].splitlines())
    require(all(type(n) is int and 1 <= n <= nlines for n in allowed)
            and len(set(allowed)) == len(allowed), 'duplicate or out-of-range line')
    alternatives = [_probe_digest(dict(probes, line=n)) for n in also_lines]
    return dict(id=task['id'], category=task['category'], roles=roles.copy(), baseline=counts,
                context=context(task, revision, oracle, environment),
                probes=primary, alternate_probes=alternatives,
                repair_input=digest(developer_input(task)))


def event(plan, actor, kind, payload):
    """Encode one observation for an externally persisted, ordered journal."""
    return dict(plan=digest(plan), actor=actor, kind=kind, payload=payload)


def commitment(plan, reader, reading):
    """Each reader privately supplies a fresh random 32-byte hex nonce before disclosure."""
    return digest([digest(plan), reader, reading])


def _verify(plan, source, measured):
    _fields(measured, ('plan', 'source', 'result'))
    require(measured['plan'] == digest(plan) and measured['source'] == source,
            'measurement belongs to another plan or source')
    counts = plan['baseline']
    expected = dict(counts, id=plan['id'], category=plan['category'], status='PASS',
                    controls_passed=counts['independent_controls'],
                    fixed=counts['original_failures'], regressions=0,
                    candidate_passes=counts['total'], candidate_failures=0)
    require(digest(measured['result']) == digest(expected),
            'incomplete, changed or unsuccessful independent comparison')


def replay(plan, events, *, current, measured=None):
    """Validate every prefix. Only OWNER_REVIEW denotes technical completion.

    An uncertain response consumes its reservation permanently. Context drift
    invalidates previous approval even at the final stage. Any rejection is a
    stop, never permission to retry. This gate has no provider or publish action.
    """
    try:
        return _replay(plan, events, current, measured)
    except (KeyError, TypeError, IndexError) as exc:
        raise ValueError('malformed qualification evidence') from exc


def _replay(plan, events, current, measured):
    roles = plan['roles']
    _roles(roles)
    require(type(events) is list and len(events) <= len(_STEPS), 'invalid event count')
    require(digest(current) == digest(plan['context']), 'context changed, hold for replanning')
    readers = {roles['reader1'], roles['reader2']}
    commitments, revealed, salts = {}, set(), set()
    pin = digest(plan)
    answer_hash = source = None
    uncertain = False
    for i, row in enumerate(events):
        _fields(row, ('actor', 'kind', 'plan', 'payload'))
        actor, kind, data = row['actor'], row['kind'], row['payload']
        require(row['plan'] == pin, 'event targets another plan')
        if kind == 'uncertain':
            require(i in (1, 7) and i == len(events)-1 and actor == events[i-1]['actor']
                    and data == digest(events[i-1]), 'ambiguous or late event')
            uncertain = True
            break
        require(kind == _STEPS[i], 'unexpected event order')
        if kind in ('commit', 'reveal'):
            require(actor in readers, 'unexpected reader')
        else:
            role = ('diagnostician' if i < 2 else 'developer' if i < 8 else
                    'verifier' if i == 8 else 'lead')
            require(actor == roles[role], 'unexpected actor')
        if kind == 'reserve_diagnosis':
            require(data == plan['context']['task'], 'wrong diagnostic input')
        elif kind == 'diagnose':
            _fields(data, (*_PROBE_KEYS, 'cause'))
            observed = _probe_digest({k: data[k] for k in _PROBE_KEYS})
            require(type(data['cause']) is str and data['cause'].strip()
                    and observed in (plan['probes'], *plan['alternate_probes']),
                    'diagnosis does not match measured probes')
            answer_hash = digest(data)
        elif kind == 'commit':
            require(actor not in commitments and _hash(data), 'invalid or duplicate commitment')
            commitments[actor] = data
        elif kind == 'reveal':
            _fields(data, ('answer', 'mechanism', 'accurate', 'no_fix', 'why', 'nonce'))
            require(actor not in revealed and commitments[actor] == commitment(plan, actor, data)
                    and data['answer'] == answer_hash, 'unbound or duplicate reading')
            require(_hash(data['nonce']) and data['nonce'] not in salts
                    and type(data['why']) is str and data['why'].strip()
                    and all(data[k] is True for k in ('mechanism', 'accurate', 'no_fix')),
                    'reading did not qualify')
            revealed.add(actor)
            salts.add(data['nonce'])
        elif kind == 'reserve_repair':
            reservation = dict(request=plan['repair_input'], approvals=digest(events[1:6]))
            require(digest(data) == digest(reservation), 'wrong developer input or stale approval')
        elif kind == 'submit':
            require(type(data) is str and data.strip(), 'empty repair')
            source = sha256(data.encode()).hexdigest()
        elif kind == 'verify':
            _verify(plan, source, measured)
            require(data == digest(measured), 'changed verifier evidence')
        elif kind == 'finish':
            require(data == digest(events[:i]), 'lead did not sign this history')
    return dict(status='UNCERTAIN_SPENT' if uncertain else _STATES[len(events)],
                diagnosis_reserved=bool(events), repair_reserved=len(events) >= 7,
                source=source, plan=pin)
