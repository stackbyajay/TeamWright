"""Contrast a failed batch with separate runs of its public rows.

Only the inspected, pinned historical draft runs here. An observation records
what the draft did, never a reference implementation or a hidden example.
"""
from copy import deepcopy
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path

from . import label84 as label, providers
from .engineering import digest, require

ROOT = label.ROOT.parent / 'feedback85'
ARMS = ('standard', 'trace')
SECONDS = 420
PINS = {
    'ink_bits.py': '6856931f36a00e6935ff72cb2d1bdef40e29a5137367d3458b627b73805c92ae',
    'pack_byte.py': 'b887848b41babd0a99498b911acc17f3a789530f2300de58bc2a7d3fbebee340',
    'encode_rows.py': 'd159046c3dcb90772b83306ca4a62dbc4ad9fdfbcb081ce3c03ae09f57325290',
    'printer.py': 'f64dd3327f6c2e40c356180ab1b616b28988f8460ac1a8c3059c5b7b1daaae11',
}
CONTROL = '0a1a6ffee9ba08039a643b37aa4b656b2dce11444653aef3a663f69d42627911'


def baseline():
    data = {k: (ROOT / k).read_bytes() for k in PINS}
    require({k: sha256(v).hexdigest() for k, v in data.items()} == PINS, 'changed prior source')
    return {k: v.decode() for k, v in data.items()}


def contrast(rows, observe):
    """Run an instrumented operation on a batch and on each of its rows alone."""
    require(type(rows) is list and len(rows) > 1, 'need multiple public rows')
    def run(batch):
        sample = deepcopy(batch)
        value = observe(sample)
        require(digest(batch) == digest(sample), 'observer mutated its input')
        return deepcopy(value)
    return dict(together=run(rows), one_row_at_a_time=[run([r]) for r in rows])


def measure():
    sources = baseline()
    image, cutoff = label.PROBES['edge'][1]

    def observe(rows):
        namespace = {}
        for name in label.START:
            exec(sources[name], namespace)
        calls, returns = [], []
        pack = namespace['pack_byte']
        def record(bits):
            calls.append(list(bits))
            value = pack(bits)
            returns.append(value)
            return value
        namespace['pack_byte'] = record
        out = namespace['encode_rows'](rows, cutoff)
        require(digest(out) == digest(returns), 'packer outputs differ from observed bytes')
        return dict(pack_byte=calls, output=out)

    trace = contrast(image, observe)
    # Reconstruct the continuous groups from pixel positions independently.
    for rows, event in zip([image] + [[r] for r in image],
                           [trace['together']] + trace['one_row_at_a_time'], strict=True):
        stream = [int(x < cutoff) for row in rows for x in row]
        groups = [stream[i:i+8] for i in range(0, len(stream), 8)]
        outputs = [int(''.join(map(str, bits)).ljust(8, '0'), 2) for bits in groups]
        require(digest(event) == digest(dict(pack_byte=groups, output=outputs)), 'trace disagreement')
    require(trace['together']['output'] != sum((v['output'] for v in trace['one_row_at_a_time']), []),
            'no observed row discrepancy')
    return trace


def mismatch(trace):
    case = label.public_panel()[-1]
    return dict(fn=case['fn'], args=case['args'], changed_input=False,
                expected=case['required'], got=repr(trace['together']['output']))


def request(arm):
    require(arm in ARMS, 'invalid feedback method')
    src = baseline()
    trace = measure()
    dependencies = dict(diagnosis=label.measure()['answer'],
                        a={'ink_bits.py':src['ink_bits.py']}, b={'pack_byte.py':src['pack_byte.py']})
    failed = dict(answer={'encode_rows.py':src['encode_rows.py']}, errors=[mismatch(trace)])
    control = label.request('d', label.public_panel(), dependencies, failed)
    require(sha256(control).hexdigest() == CONTROL, 'historical correction prompt changed')
    if arm == 'standard':
        return control
    obj = providers._decode(control)
    suffix = '\nReturn one complete correction. Preserve passing cases.'
    user = obj['messages'][1]
    require(user['content'].endswith(suffix), 'missing correction contract')
    user['content'] = (user['content'][:-len(suffix)] +
                       '\nMeasured pack_byte inputs and outputs of the rejected encoder on the same public rows: '
                       + label.compact(trace) + suffix)
    return json.dumps(obj).encode()


def reserve(arm, rows, elapsed, body):
    return _reserve(rows, elapsed, body, request(arm))


def _reserve(rows, elapsed, body, expected):
    """One bounded correction linked to an exact serialized request."""
    require(type(rows) is list and not rows, 'single correction only')
    require(type(elapsed) in (float, int) and isfinite(elapsed) and 0 <= elapsed < SECONDS,
            'elapsed budget')
    require(type(body) is bytes and body == expected, 'unapproved request')
    # Bound the byte-level tokenizer and leave room for chat wrappers.
    payload = providers._decode(body)
    require(256 + sum(len(m['content'].encode()) for m in payload['messages']) <= 3584,
            'input reserve exhausted')
    return min(300, SECONDS - elapsed)


def mission():
    src = baseline()
    job = label.mission('solo')['jobs']['whole']
    job.update(files={k:src[k] for k in label.START}, needs=[],
               instructions='Change only encode_rows.py. Preserve both supplied helpers exactly.')
    return dict(goal='Repair the rejected label encoder', jobs={'whole':job},
                final={'test_integrated.py':label.suite('whole', True)})


def profile():
    fixed = dict(kind='ollama', model='qwen2.5-coder:7b',
                 endpoint='http://127.0.0.1:11555/api/chat', timeout=300,
                 num_thread=4, max_tokens=512)
    require(digest(label.PROFILE) == digest(fixed), 'wrong local configuration')
    return fixed


def verify_acceptance(proof, files):
    """Check provenance, functional results and preservation before joining."""
    def complete(row, expected):
        return all(type(row[k]) is int and row[k] == expected for k in ('passed', 'total'))

    require(proof['status'] == 'PASS' and proof['previous_sha256'] == PINS and
            proof['file_sha256'] == files and set(files) == set(PINS) and
            {k for k in PINS if files[k] != PINS[k]} == {'encode_rows.py'}, 'wrong files')
    counts, prior = proof['counts'], proof['vs_previous']
    require(complete(counts, 3859) and complete(prior, 3859) and
            type(prior['restored']) is int and prior['restored'] > 0 and
            digest([counts['regressions'], prior['regressions'], counts['silent_errors'],
                    counts['helper_calls_passed']]) == digest([0,0,0,3859]), 'regression or silent error')
    history = proof['historical']
    require(history['status'] == 'PASS' and history['valid'] is True and
            history['file_sha256'] == {k:files[k] for k in label.START} and
            complete(history['calls'], 2161) and complete(history['helpers']['a'], 883) and
            complete(history['helpers']['b'], 511), 'prior checks failed')
    for table, sizes in [(history['interventions'], (22,45)), (proof['extra_interventions'], (4,24))]:
        require(all(complete(table[k], n) for k,n in zip('ab',sizes)), 'helper influence failed')
    require(proof['cli']['status'] == 'PASS' and
            digest(proof['cli']['counts']) == digest(dict(valid=28, invalid=25)), 'CLI checks failed')
    panels = {'historical':2161, 'one_dot':1500, 'patterns':198}
    require(proof['panels'].keys() == panels.keys(), 'missing panel')
    for key, total in panels.items():
        group = proof['panels'][key]
        require(digest([group['pass'],group['total'],group['helper_calls_passed'],
                        group['silent_at_128'], group.get('silent',0)]) ==
                digest([total,total,total,0,0]), 'panel incomplete')
    require(history['previous_sha256'] == {k:PINS[k] for k in label.START}
            and digest(counts['silent_at_128'])==digest(0), 'changed baseline or silent output')
    for row, n, kept in [(counts,3859,76), (prior,3859,1175),
                         (history['counts'],2161,58), (history['vs_previous'],2161,746)]:
        require(complete(row,n) and digest([row['preserved'],row['restored'],row['regressions'],
                                            row['unresolved']]) == digest([kept,n-kept,0,0]),
                'inconsistent preservation counts')
