"""Run only reviewed offline pulse controls against the frozen test project."""
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from aura.engineering import digest, integrate, load_project, require, run_suite, same_inventory, verify

PROJECT = ROOT / 'tests/fixtures/pulse45'
CONTROL = ROOT / 'tools/pulse45/control.py'
FINGERPRINT = '7ba66facffc2a52a8a1a24c4d8224822db3c17373d6b541646ff9fbc5a3e8975'

# Every change must trigger a particular held-out assertion. A generic runner
# error or different test inventory does not establish defect detection.
FAULTS = {
    'bool': ('type(x) is not int', 'not isinstance(x, int)', 'test_exact_scalar_types'),
    'shape': ('isinstance(item, tuple)', 'isinstance(item, (tuple, list))', 'test_malformed_capture_or_event'),
    'stop': ('field(stop, 255)', 'if events: field(stop, 255)', 'test_empty_capture_still_validates_stop'),
    'gap': ('step > 127', 'step > 128', 'test_ambiguous_or_backward_gap'),
    'wrap': ('return now + step', 'return now % 256 + step', 'test_unrelated_channels_advance_one_clock'),
    'repeat': ('elif opened[ch] is None:', 'else:', 'test_repeated_high_retains_first_rise'),
    'empty': ('now > start', 'now >= start', 'test_equal_time_edges_preserve_capture_order'),
    'first': ('start is not None', 'start', 'test_initial_low_and_zero_tick'),
    'pending': ('for ch in range(4):', 'for ch in range(0):', 'test_stop_after_wrap_closes_pending_only'),
    'order': ('return sorted(result)', 'return result', 'test_lexicographic_order_including_ties'),
    'mutate': ('return sorted(result)', 'events.clear()\n    return sorted(result)', 'test_no_in_place_edit'),
    'type': ('start, now, channel', 'start, float(now), channel', 'test_output_shape_and_scalar_types'),
}


def summary(result):
    return dict(status=result['status'], methods=result['ran'], subtests=len(result['subtests']),
                failed_methods=sorted({item.split(' ')[0] for item in result['failed_ids']}),
                error_methods=sorted({item.split(' ')[0] for item in result['error_ids']}))


def run():
    plan = load_project(PROJECT)
    source = CONTROL.read_text(encoding='utf-8')
    require(digest([plan, source]) == FINGERPRINT, 'inspect changed fixtures or control before testing')
    job = plan['jobs']['a']
    suites = {'public': job['public'], 'private': job['private'], 'integrated': plan['final']}
    clean = {'pulses.py': source}
    verified = verify(job, 'control', dict(ticket='control', files=clean),
                      builder='verifier', reviewer='test-runner')
    joined = integrate(plan['jobs'], {'a': clean}, plan['final'])
    require(verified['status'] == joined['status'] == 'PASS', 'control must pass both paths')
    report = dict(plan_id=digest(plan), control=digest(clean),
                  controls=sha256(Path(__file__).read_bytes()).hexdigest(),
                  verify=verified['status'], integrate=joined['status'], positive={}, bad={})
    for label, tests in suites.items():
        candidate = joined['suites']['integrated' if label == 'integrated' else 'a/' + label]
        starter = run_suite(job['files'], tests)
        require(starter['status'] == 'FAIL' and starter['failures'] > 0 and not starter['errors']
                and same_inventory(starter, candidate), 'invalid starter inventory for ' + label)
        report['positive'][label] = dict(candidate=summary(candidate), starter=summary(starter), inventory=True)
        for defect, (old, new, witness) in FAULTS.items():
            require(source.count(old) == 1, 'ambiguous replacement for ' + defect)
            faulty = {'pulses.py': source.replace(old, new)}
            result = run_suite(faulty, tests)
            require(result['status'] in ('PASS', 'FAIL', 'ERROR') and same_inventory(starter, result)
                    and not any(result[key] for key in ('skipped', 'expected', 'unexpected')),
                    'incomplete control ' + defect)
            record = summary(result)
            report['bad'].setdefault(defect, {})[label] = record
            if label == 'private':
                require(any(method.endswith('.' + witness) for method in record['failed_methods']),
                        'missing intended assertion for ' + defect)
    return report


if __name__ == '__main__':
    print(json.dumps(run(), indent=2))
