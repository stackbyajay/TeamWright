"""Reconstruct the measured evidence, then grade sealed, paired trials offline."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
import judge61 as base
import match61 as m

ROOT = HERE.parents[1] / 'examples' / 'trace62'
PROJECT_SHA = '478449b21f6514bc9940c6e9dbb33782c216efa55a3225cecd246c0b5c96395b'
PUBLIC_SHA = '88e58688a8e8caf0df69bab3987b9466a3d910d03f82f9eb209e876fe099096e'
PRIVATE_SHA = '81289b6375359a31aa3efdd964095e4ed4ebbd92c27a5c3855c08cbf0ad19394'
# One-statement interventions, never used as model submissions.
FIX = {
    'energy': (6, 'B', '        if i >= width:'),
    'pulses': (9, 'D', '            carry %= ratio'),
    'slew': (8, 'A', '            position = max(target, position - step)'),
}


def pinned(path, commitment):
    blob = path.read_bytes()
    m.check(hashlib.sha256(blob).hexdigest() == commitment, 'changed test data')
    obj = m.decode(blob)
    m.check(set(obj) == set(FIX), 'wrong projects')
    return obj


def control(name, source):
    line, _, replacement = FIX[name]
    lines = source.splitlines()
    m.check(lines[line - 1] != replacement, 'missing fault')
    lines[line - 1] = replacement
    return '\n'.join(lines)


def validate(name, project, public):
    """Bind the secondary witness to measured output, independently of cause labels."""
    probes = [project['probe']] + [project['checks'][k] for k in 'PQR']
    m.check(len(public) == 6 and m.encoded(probes) == m.encoded([r[0] for r in public[:4]]),
            'probe mismatch')
    source = project['source']
    results = base.measure(name, source, public)
    for row, (args, want) in zip(results, public, strict=True):
        actual = row.get('actual')
        m.check(type(actual) is list and type(want) is list and
                len(actual) == len(want) == len(args[0]) and
                all(type(x) is int for x in actual + want) and
                row['status'] == ('PASS' if actual == want else 'FAIL'), 'bad trace')
    failures = [k for k, row in zip('PQR', results[1:4], strict=True) if row['status'] == 'FAIL']
    m.check(results[0]['status'] == 'FAIL' and len(failures) == 1 and
            all(r['status'] == 'PASS' for r in results[4:]), 'ambiguous witness')
    corrected = base.measure(name, control(name, source), public)
    m.check(len(corrected) == len(public) and all(x['status'] == 'PASS' for x in corrected),
            'intervention failed')
    seen, expected = results[0]['actual'], public[0][1]
    tick = next(i for i, (a, b) in enumerate(zip(seen, expected, strict=True)) if a != b)
    line, cause, _ = FIX[name]
    cert = dict(line=line, cause=cause, check=failures[0])
    return dict(**project, accepted=[m.digest(cert)],
                trace=dict(actual=seen, expected=expected, tick=tick))


def public_pack():
    projects = pinned(ROOT / 'projects.json', PROJECT_SHA)
    rows = pinned(ROOT / 'public.json', PUBLIC_SHA)
    measured = {name: validate(name, projects[name], rows[name]) for name in FIX}
    tasks = {}
    for key in m.ORDER62:
        arm, name = key.split('-')
        tasks[key] = measured[name].copy()
        if arm == 'plain':
            del tasks[key]['trace']
    return dict(version='0.6.2', job=m.JOB62, collector=m.sha(Path(m.__file__)),
                limits=m.LIMITS, order=list(m.ORDER62), tasks=tasks)


def preflight(original, private):
    public = pinned(ROOT / 'public.json', PUBLIC_SHA)
    hidden = pinned(private, PRIVATE_SHA)
    for name in FIX:
        source = original['tasks']['plain-' + name]['source']
        rows = public[name] + hidden[name]
        m.check(len({m.digest(args) for args, _ in rows}) == 24, 'reused examples')
        fixed = base.score(name, control(name, source), public[name], hidden[name])
        m.check(all(v == 'PASS' for v in fixed.values()), 'wrong control')
    return public, hidden


def grade(pack, mode, folder, closure, private):
    receipt, replies = m.verify(pack, mode, folder, closure)
    original = public_pack()
    if m.sha(pack) == m.PACK62:
        original['collector'] = m.CODE62
    m.check(pack.read_bytes() == m.encoded(original), 'project mismatch')
    public, hidden = preflight(original, private)
    cases = {}
    for key in m.ORDER62:
        _, name = key.split('-')
        task = original['tasks'][key]
        entry = replies[key]
        m.check(entry['passed'] is m.gate(task, entry['diagnosis']), 'wrong gate')
        cases[key] = base.assess(name, task['source'], entry, public[name], hidden[name])
        # Count actual requests from the verified transcript, including discarded replies.
        meter = entry.get('repair_meter')
        cases[key]['attempted'] = meter is not None and meter.get('action') not in (
            'SKIP_STAGE', 'SKIP_PROVIDER')
    arms = {}
    for arm in ('plain', 'trace'):
        group = [cases[arm + '-' + name] for name in FIX]
        arms[arm] = dict(total=len(group), diagnoses=sum(c['diagnosed'] for c in group),
                         attempts=sum(c['attempted'] for c in group),
                         recovered=sum(c['status'] == 'VERIFIED' for c in group),
                         before=sum(c['selected_delta']['before'] for c in group),
                         after=sum(c['selected_delta']['after'] for c in group))
    return dict(**receipt, mode=mode, projects=cases, arms=arms, promoted=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    for action in ('prepare', 'grade'):
        p = sub.add_parser(action)
        p.add_argument('pack', type=Path)
        p.add_argument('--private', type=Path, required=True)
    p.add_argument('--mode', choices=m.MODELS, required=True)
    p.add_argument('--folder', type=Path, required=True)
    p.add_argument('--closure', required=True)
    args = parser.parse_args()
    if args.action == 'prepare':
        obj = public_pack()
        preflight(obj, args.private)
        m.check(m.digest(obj['tasks']) == m.TASKS62, 'unknown study')
        m.write(args.pack, obj)
        print(m.sha(args.pack))
    else:
        print(json.dumps(grade(args.pack, args.mode, args.folder, args.closure, args.private),
                         sort_keys=True))


if __name__ == '__main__':
    main()
