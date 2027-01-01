"""Offline state instrumentation, controlled interventions and sealed repair scoring."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
import judge61 as base
import match61 as m

ROOT = HERE.parents[1] / 'examples' / 'state63'
PROJECT_SHA = 'a80b6415f8235317f333ecd9e4296ca009724067edf68cdbb1a8ee00a4110df5'
PUBLIC_SHA = '56c7d800be9ca0690e65f180588c050ed2f0826c2aeab21efedae2dfe52e9c57'
PRIVATE_SHA = '313fe33f2deb47bbb7906b235e394599b992b08f534b61823fb8050288e6bf00'
# Reviewed interventions on the frozen sources. No model credit for controls.
FIX = {
    'tank': (7, 'C', '        stock = min(capacity, stock + amount)'),
    'streak': (8, 'A', '            run = 0'),
    'lockout': (7, 'D', '            remaining -= 1'),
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


def examples(rows):
    return [[args, want] for args, want, _ in rows]


def observe(name, source, state, rows):
    """Measure the frozen originals and controls, never instrument submissions."""
    lines = source.splitlines()
    m.check(lines[-1] == '    return out' and lines[-2].startswith('        out.append(')
            and state in ('stock', 'run', 'remaining'), 'unsupported instrumentation')
    # The instrumented twin emits (output, post-tick state) per iteration.
    lines.insert(-1, '        out.append(' + state + ')')
    paired = []
    for args, want, states in rows:
        m.check(len(args[0]) == len(want) == len(states)
                and all(type(x) is int for x in want + states), 'invalid reference')
        paired.append([args, [x for pair in zip(want, states, strict=True) for x in pair]])
    raw = base.measure(name, source, examples(rows))
    twin = base.measure(name, '\n'.join(lines), paired)
    observations = []
    for (args, want, states), before, after in zip(rows, raw, twin, strict=True):
        seen = before.get('actual')
        both = after.get('actual')
        m.check(type(seen) is list and type(both) is list and len(both) == 2 * len(args[0])
                and all(type(x) is int for x in seen + both) and seen == both[::2]
                and before['status'] == ('PASS' if seen == want else 'FAIL')
                and after['status'] == ('PASS' if seen == want and both[1::2] == states else 'FAIL'),
                'inconsistent instrumented result')
        observations.append(dict(actual=seen, required=want, status=before['status'],
                                 state=both[1::2], required_state=states))
    return observations


def first(seen, want):
    return next((i for i, (a, b) in enumerate(zip(seen, want, strict=True)) if a != b), None)


def validate(name, project, rows):
    """Require a failing main output, one observable witness and a sufficient local fix."""
    probes = [project['probe']] + [project['checks'][k] for k in 'PQR']
    m.check(len(rows) == 6 and m.encoded(probes) == m.encoded([row[0] for row in rows[:4]]),
            'probe mismatch')
    source, state = project['source'], project['state']
    observed = observe(name, source, state, rows)
    main = observed[0]
    tick = first(main['state'], main['required_state'])
    visible = first(main['actual'], main['required'])
    m.check(tick is not None and visible is not None and tick < visible, 'no latent failure')
    m.check(sum(r['status'] == 'FAIL' for r in observed[1:4]) == 1, 'ambiguous output witness')
    corrected = observe(name, control(name, source), state, rows)
    m.check(all(r['status'] == 'PASS' and r['state'] == r['required_state'] for r in corrected),
            'intervention failed')
    line, cause, _ = FIX[name]
    proof = dict(line=line, cause=cause, tick=tick, observed=main['state'][tick],
                 expected=main['required_state'][tick])
    measured = {key: {k: row[k] for k in ('actual', 'required', 'status')}
                for key, row in zip('PQR', observed[1:4], strict=True)}
    task = dict(**project, accepted=[m.digest(proof)], actual=main['actual'],
                required=main['required'], measurements=measured)
    return task, dict(certificate=proof, output_tick=visible, rows=observed)


def build():
    projects = pinned(ROOT / 'projects.json', PROJECT_SHA)
    rows = pinned(ROOT / 'public.json', PUBLIC_SHA)
    studies, evidence = {}, {}
    for name in FIX:
        studies[name], evidence[name] = validate(name, projects[name], rows[name])
    tasks = {}
    for key in m.ORDER63:
        arm, name = key.split('-')
        task = studies[name].copy()
        if arm == 'predict':
            del task['measurements']
        tasks[key] = task
        for stage, (limit, n, _) in m.LIMITS.items():
            message = m.prompt(task, stage, m.encoded(evidence[name]['certificate']).decode())
            m.check(len(message.encode()) + 128 <= min(limit, 4096 - n), 'prompt exceeds budget')
    packet = dict(version='0.6.3', job=m.JOB63, collector=m.sha(Path(m.__file__)),
                  protocol=m.sha(Path(m.state_protocol().__file__)), limits=m.LIMITS,
                  order=list(m.ORDER63), tasks=tasks)
    return packet, evidence


def public_pack():
    return build()[0]


def preflight(packet, private):
    public = pinned(ROOT / 'public.json', PUBLIC_SHA)
    hidden = pinned(private, PRIVATE_SHA)
    for name in FIX:
        task = packet['tasks']['predict-' + name]
        rows = public[name] + hidden[name]
        m.check(len(public[name]) == 6 and len(hidden[name]) == 18
                and len({m.digest(args) for args, _, _ in rows}) == 24, 'wrong test inventory')
        fixed = observe(name, control(name, task['source']), task['state'], hidden[name])
        m.check(all(r['status'] == 'PASS' and r['state'] == r['required_state'] for r in fixed),
                'wrong private control')
    return tuple({k: examples(rows) for k, rows in group.items()} for group in (public, hidden))


def grade(pack, mode, folder, closure, private):
    receipt, replies = m.verify(pack, mode, folder, closure)
    original, evidence = build()
    if m.sha(pack) == m.PACK63:
        original['collector'] = m.CODE63
    m.check(pack.read_bytes() == m.encoded(original), 'project mismatch')
    public, hidden = preflight(original, private)
    cases = {}
    for key in m.ORDER63:
        _, name = key.split('-')
        task, entry = original['tasks'][key], replies[key]
        try:
            answer = m.decode(entry['diagnosis'])
        except (ValueError, TypeError, RecursionError):
            answer = None
        cert = evidence[name]['certificate']
        exact = (type(answer) is dict and set(answer) == set(cert) and
                 all(type(answer[k]) is type(v) and answer[k] == v for k, v in cert.items()))
        m.check(entry['passed'] is exact, 'wrong gate')
        result = base.assess(name, task['source'], entry, public[name], hidden[name])
        meter = entry.get('repair_meter')
        result['attempted'] = meter is not None and meter.get('action') not in (
            'SKIP_STAGE', 'SKIP_PROVIDER')
        result['correct_fields'] = sorted(k for k, value in cert.items() if type(answer) is dict
            and type(answer.get(k)) is type(value) and answer[k] == value)
        cases[key] = result
    arms = {}
    for arm in ('predict', 'tool'):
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
    p.add_argument('--mode', choices=m.LOCAL, required=True)
    p.add_argument('--folder', type=Path, required=True)
    p.add_argument('--closure', required=True)
    args = parser.parse_args()
    if args.action == 'prepare':
        obj, _ = build()
        preflight(obj, args.private)
        m.check(m.digest(obj['tasks']) == m.TASKS63, 'unrecognized study')
        m.write(args.pack, obj)
        print(m.sha(args.pack))
    else:
        print(json.dumps(grade(args.pack, args.mode, args.folder, args.closure, args.private),
                         sort_keys=True))


if __name__ == '__main__':
    main()
