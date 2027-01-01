"""Verify that private PCM checks detect flawed changes which pass all public tests."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aura.engineering import digest, require, run_suite
from tools.diagnosis_trial import EVIDENCE, MODULE, current
from tools.score_pair import score

# Apply each substitution to the trusted positive control in memory. These are
# validation fixtures. No candidate or reviewed test file is modified.
MUTATIONS = {
    'allow boolean packet length': ('type(frames_per_packet) is not int',
                                    'not isinstance(frames_per_packet, int)'),
    'allow a list subclass': ('type(chunks) is not list', 'not isinstance(chunks, list)'),
    'allow a bytes subclass': ('type(chunk) is not bytes', 'not isinstance(chunk, bytes)'),
    'accept full-width carry': ('len(carry) >= width', 'len(carry) > width'),
    'alias aligned input': ('return packets, stream[stop:]',
                            'return chunks if chunks == packets else packets, stream[stop:]'),
    'return bytearray tail': ('return packets, stream[stop:]',
                              'return packets, bytearray(stream[stop:])'),
    'discard silence': ("b''.join(chunks)", "b''.join(chunks).replace(bytes([0]), b'')"),
    'cap output at 128 packets': ('return packets, stream[stop:]',
                                  'return packets[:128], stream[stop:]'),
}


def check():
    plan, _, job, ref = current()
    pin = json.loads((EVIDENCE/'independent/frozen.json').read_text())
    reference = {k:dict(ids=v['ids'], subtests=[]) for k,v in pin['suites'].items()}
    require(run_suite(ref, job['public'])['status'] == 'PASS', 'changed positive control')
    results = {}
    for label, (old, new) in MUTATIONS.items():
        original = ref[MODULE]
        require(original.count(old) == 1, 'unexpected positive control')
        changed = {MODULE:original.replace(old, new)}
        row, _ = score(plan, changed, reference)
        require(set(row['cases']['packets/public'].values()) == {'PASS'}, 'mutant failed public check')
        require(row['counts']['NOT_TESTED'] == row['counts']['ERROR'] == 0
                and row['counts']['FAIL'] > 0, 'mutant escaped or did not run')
        failures = {suite:[name for name, state in cases.items() if state == 'FAIL']
                    for suite, cases in row['cases'].items()}
        results[label] = dict(source=digest(changed), counts=row['counts'], failures=failures)
    return dict(kind='synthetic mutations of the reference only', reference=digest(ref),
                detected=len(results), variants=results)


if __name__ == '__main__':
    print(json.dumps(check(), indent=2))
