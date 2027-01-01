"""Verify exact controls against frozen tests without reading any trial artifacts."""
import sys
from pathlib import Path
import json
from hashlib import sha256

repo = Path(__file__).resolve().parents[1]
base = repo/'tools/dma44'
if not __debug__:
    raise SystemExit('Run the control checks without Python optimisation.')
sys.path.insert(0, str(repo))
from aura.engineering import run_suite, same_inventory, load_project, verify, integrate

project = repo/'tests/fixtures/dma44'
suite = load_project(project)
job = suite['jobs']['a']
tests = {'public':job['public'], 'private':job['private'], 'integrated':suite['final']}
source = (base/'control.py').read_text()
controls = {
    'merge':('if runs and runs[-1][1] == address:', 'if False:'),
    'page':('page_size = 4096','page_size = 8192'),
    'precedence':('runs = []', 'if spans and type(spans[0][1]) is int and spans[0][1] > limit * slots:\n        raise OverflowError\n    runs = []'),
    'bool':('type(x) is not int','type(x) not in (int, bool)'),
    'capacity':('if len(result) == slots:', 'if False:'),
    'ring':('cursor = (cursor + 1) % slots', 'cursor += 1'),
    'marker':('result[-1] = (*result[-1][:3], True)', 'result[0] = (*result[0][:3], True)'),
    'empty_span':('if not length:\n            continue','if not length:\n            runs.append([address, address])\n            continue'),
    'mutate':('return result, cursor','if result:\n        spans.clear()\n    return result, cursor'),
    'precision':('first_page = start // page_size', 'first_page = int(start / page_size)'),
}


expected_witness = {
    'merge':'test_merge_before_greedy_cut', 'page':'test_page_end_and_next_aligned_start',
    'precedence':'test_bad_late_span_precedes_overflow', 'bool':'test_scalar_types',
    'capacity':'test_reject_over_capacity_without_partial_writes',
    'ring':'test_exact_capacity_wraps_and_sets_one_last_flag',
    'marker':'test_output_types_including_boolean_marker', 'empty_span':'test_drop_empty_before_merging',
    'mutate':'test_input_order_and_values_not_mutated', 'precision':'test_large_byte_addresses_do_not_lose_precision'
}


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def summary(record):
    return dict(status=record['status'],methods=record['ran'],subtests=len(record['subtests']),
                failed_methods=sorted({item.split(' ')[0] for item in record['failed_ids']}),
                error_methods=sorted({item.split(' ')[0] for item in record['error_ids']}))


def run():
    pins = {str(p.relative_to(project)):sha(p) for p in sorted(project.rglob('*')) if p.is_file() and '__pycache__' not in p.parts}
    if pins != {
        "base/dma_plan.py": "3c034001ddeaf3b90a30546dd043fa712a3f360169002d061a2944e3f7d7c821",
        "brief_dma_plan.md": "5f2bd4d9c0ed64956fd52331f734b0f92410ae24305643d62b5f143c81766395",
        "mission.json": "e11e72f0ecd6ee6d75a712b7c558be08ca872a1d1f4cb04df7389a98c90b2e70",
        "private/test_dma_plan.py": "2d059f1eb8fc082a237b271353a843daedcfa7cc99dcf42d940f02108c41620c",
        "private/test_integrated.py": "18d9e02816207a646926ddaa9958ecf897339bc622a38f1746c28ee48cd04274",
        "public/test_dma_plan.py": "93794198d5c0ea421529e69f31b613a34a8ef9ff0491880fd5fac4a759c40569"
    } or sha(base/'control.py') != '609fd0ba976c6b68c6965717f2e02c58bd97e2ac1845f87c048bbd606d03fe75':
        raise ValueError('Inspect any changes to the control or its fixtures before running them')
    clean = {'dma_plan.py':source}
    positive = verify(job,'frozen-control',dict(ticket='frozen-control',files=clean),
                      builder='control-author',reviewer='test-runner')
    integrated = integrate(suite['jobs'],{'a':clean},suite['final'])
    info = dict(inputs=pins,control=sha(base/'control.py'),controls=sha(Path(__file__)),
                positive={},bad={},verify=positive['status'],integrate=integrated['status'])
    reference = {}
    for name,test in tests.items():
        row = run_suite(clean,test)
        reference[name] = row
        old = run_suite(job['files'],test)
        info['positive'][name]=dict(candidate=summary(row),starter=summary(old),inventory=same_inventory(row,old))
        print(name, row['status'], row['ran'], len(row['subtests']),same_inventory(row,old),flush=True,file=sys.stderr)
        if row['status'] != 'PASS':
            raise AssertionError(row['log'])
        assert same_inventory(row,old) and old['status']=='FAIL' and not old['errors']
    assert positive['status']==integrated['status']=='PASS'
    for defect,(old,new) in controls.items():
        assert source.count(old)==1
        mutant = {'dma_plan.py':source.replace(old,new)}
        info['bad'][defect] = {}
        for name,test in tests.items():
            row = run_suite(mutant,test)
            assert same_inventory(reference[name],row)
            info['bad'][defect][name]=summary(row)
        print(defect,[s['status'] for s in info['bad'][defect].values()],flush=True,file=sys.stderr)
        assert info['bad'][defect]['private']['status'] in ('FAIL','ERROR')
        outcome=info['bad'][defect]['private']
        assert any(k.endswith('.'+expected_witness[defect]) for k in outcome['failed_methods']+outcome['error_methods']),outcome
    print(json.dumps(info,indent=2))

if __name__=='__main__':
    run()
