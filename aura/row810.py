"""Offline revision of the label review policy. The archived trial is immutable."""
import ast
from hashlib import sha256
from math import isfinite

from . import evidence_review, feedback85, label84, providers, row87, row89, verified
from .engineering import digest, require

ARMS = row87.ARMS
ROLES = {'review': 'reviewer', 'code': 'developer'}
LIMITS = {'review': 128, 'code': 384}
SECONDS = 720

# Existing public inputs, reversed and then repeated. No private cases.
A, B = row87.PUBLIC
PROBE = [B, A, A, A, B, B]
MARKER = 17
FIELDS = ('condition_line', 'skip_when', 'calls', 'changed_bytes')


def profile(slot):
    require(slot in LIMITS, 'unknown role')
    return dict(row89.profile(), max_tokens=LIMITS[slot])


def _prior(record):
    body = row89.request(record)
    require(sha256(body).hexdigest() == row89.REQUEST and
            sha256(record['source'].encode()).hexdigest() == row89.SOURCE,
            'wrong prior assignment')
    return providers._decode(body)


def review_evidence(record):
    """Run the pinned historical worker on public rows before asking for a diagnosis."""
    _prior(record)
    source = record['source']
    scope = {}
    exec(feedback85.baseline()['ink_bits.py'], scope)
    exec(source, scope)
    pairs = dict(public=[A, B], reversed=[B, A], repeat_a=[A, A], repeat_b=[B, B])
    probes = {name: dict(rows=rows, cutoff=row87.CUTOFF, pack_return=MARKER)
              for name, rows in pairs.items()}

    def observe(probe):
        counts, outputs = [], []
        def marked(_):
            counts[-1] += 1
            return probe['pack_return']
        scope['pack_byte'] = marked
        for pixels in probe['rows']:
            counts.append(0)
            byte, = scope['encode_row'](pixels[:], probe['cutoff'])
            outputs.append(byte)
        return counts + outputs

    def required(probe):
        counts = [(len(row) + 7) // 8 for row in probe['rows']]
        return counts + [probe['pack_return']] * sum(counts)

    def rival(probe):
        return [1, 0, probe['pack_return'], 0]

    contract = ('Call pack_byte once per nonempty group of up to eight bits, including '
                'all-zero groups. Record both row call counts followed by both emitted '
                'bytes when the packer returns the given marker. The position rival '
                'packs only the first row and emits zero for the second.')
    return evidence_review.measure('row', source, contract, probes, observe, required, rival)


def _measure(record):
    """Match the prediction order to the measured controls, excluding the witness."""
    proof = review_evidence(record)
    controls = proof['rows'][1:]
    rows = [row for case in controls for row in case['input']['rows']]
    require(digest(rows) == digest(PROBE), 'changed intervention order')
    source = record['source']
    branch, = [node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.If)]
    def packs(nodes):
        return any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                   and n.func.id == 'pack_byte' for stmt in nodes for n in ast.walk(stmt))
    require(packs(branch.body) != packs(branch.orelse), 'ambiguous branch')
    counts = [value for case in controls for value in case['observed'][:2]]
    outputs = [value for case in controls for value in case['observed'][2:]]
    require(set(counts) == {0, 1}, 'inconclusive diagnostic')
    return dict(condition_line=branch.lineno, skip_when=packs(branch.orelse),
                calls=counts, changed_bytes=outputs), digest(proof)


def validate(record, answer):
    """Require the controlling branch AND two independently measured predictions."""
    require(type(answer) is dict and set(answer) == set(FIELDS)
            and type(answer['condition_line']) is int and type(answer['skip_when']) is bool
            and all(type(answer[k]) is list and len(answer[k]) == len(PROBE)
                    and all(type(n) is int and 0 <= n <= maximum for n in answer[k])
                    for k, maximum in [('calls', 1), ('changed_bytes', 255)]),
            'missing or invalid structured diagnosis')
    truth, evidence_sha256 = _measure(record)
    def trace(item):
        return dict(observed=repr(item['calls']), expected=repr(item['changed_bytes']))
    cause = all(answer[key] == truth[key] for key in FIELDS[:2])
    gate = verified.diagnosis_gate(trace(truth), trace(answer), cause_verified=cause)
    require(gate['permit_write'] and digest(answer) == digest(truth), 'unverified diagnosis')
    return dict(gate, source=row89.SOURCE, reviewer_answer=digest(answer),
                intervention=digest([PROBE, MARKER]), measurement=digest(truth),
                review_evidence_sha256=evidence_sha256)


def select(record, answer, keys):
    """Only a verified location and branch value cross. No predictions or free text."""
    validate(record, answer)
    require(keys == list(FIELDS[:2]), 'incomplete or overbroad handoff')
    return {key: answer[key] for key in keys}


def request(slot, record, diagnosis=None):
    template = _prior(record)
    system, user = [msg['content'] for msg in template['messages']]
    if slot == 'review':
        require(diagnosis is None, 'reviewer cannot see a handoff')
        system = ('Diagnose the submitted function. Describe its current behavior only. '
                  'No advice, edits or solution. Return only the requested fields.')
        user = user.replace('Your submission:', 'Submitted function:')
        user += (f'\nWhich condition controls the missing call? Give its one-based line '
                 f'from def (condition_line) and its Boolean value on a miss (skip_when). '
                 f'For these rows in order at cutoff 128: {label84.compact(PROBE)}, '
                 f'predict pack_byte call counts per row (calls) and bytes this submission '
                 f'would emit if every pack_byte call returned {MARKER} (changed_bytes).')
        vector = dict(type='array', items=dict(type='integer'),
                      minItems=len(PROBE), maxItems=len(PROBE))
        properties = dict(condition_line=dict(type='integer'), skip_when=dict(type='boolean'),
                          calls=vector, changed_bytes=vector)
        schema = dict(type='object', properties=properties, required=list(FIELDS),
                      additionalProperties=False)
    else:
        require(slot == 'code', 'unknown phase')
        notes = select(record, diagnosis, list(FIELDS[:2]))
        system = 'You are the developer. ' + system
        user += ('\nVerified reviewer observation (condition line counted from def, '
                 'condition value when the call was skipped): ' + label84.compact(notes))
        schema = template['format']
    return providers._chat_payload(profile(slot), system, user, schema)


def reserve(slot, rows, elapsed, body, record, diagnosis=None):
    require(type(elapsed) in (int, float) and isfinite(elapsed) and 0 <= elapsed < SECONDS,
            'assignment deadline')
    require(type(rows) is list and type(body) is bytes and body == request(slot, record, diagnosis),
            'unapproved request')
    bound = row87.token_bound(body) + LIMITS[slot]
    if slot == 'review':
        require(not rows, 'review already attempted')
        # Upper bound for the two numeric/boolean fields. Never construct a blank handoff.
        bound += row87.token_bound(row89.request(record)) + LIMITS['code'] + 256
    else:
        require(len(rows) == 1, 'one reviewer receipt required')
        reviewer = rows[0]
        handoff = select(record, diagnosis, list(FIELDS[:2]))
        require(reviewer['slot'] == 'review' and reviewer['role'] == 'reviewer'
                and reviewer['status'] == 'OK' and type(reviewer['turn']) is int
                and reviewer['turn'] == 1 and reviewer['decision'] == 'VERIFIED'
                and all(type(reviewer[k]) in (float, int) and isfinite(reviewer[k])
                        for k in ['seconds', 'timeout'])
                and reviewer['diagnosis_sha256'] == digest(diagnosis)
                and reviewer['handoff_sha256'] == digest(handoff)
                and reviewer['request_sha256'] == sha256(request('review', record)).hexdigest(),
                'invalid handoff')
        p, g = reviewer['prompt'], reviewer['generated']
        require(type(p) is type(g) is int and 0 < p <= row87.token_bound(request('review', record))
                and 0 < g <= 128 and 0 < reviewer['seconds'] <= reviewer['timeout'] <= 300
                and reviewer['seconds'] <= elapsed + .001, 'invalid reviewer usage')
        bound += p + g
    require(bound <= 4096, 'combined ceiling')
    return min(300, SECONDS - elapsed)
