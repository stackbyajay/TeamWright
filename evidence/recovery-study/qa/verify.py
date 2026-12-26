"""Independently check both closed 0.3.9 trials. No AURA imports or queue writes.

Use --rerun for fresh execution of the inspected local fixtures. A matching
record shows internal consistency on the trusted host. It cannot identify the author.
"""
import argparse
from datetime import datetime
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory


STUDY = Path(__file__).resolve().parents[1]
ROOT = STUDY.parents[1]
PROJECT = ROOT / 'examples/recovery'
APPROVED = '0e5c9b555ae13c4bc7c951f144fb8be437b15e4e06d89a1086770a667276758a'
NEEDS = {'a': [], 'b': ['a'], 'c': []}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique(items):
    data = dict(items)
    require(len(data) == len(items), 'duplicate JSON field')
    return data


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def digest(value):
    raw = json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return sha256(raw.encode()).hexdigest()


def same(actual, expected, message):
    # Preserve distinctions like 1 and true, which Python == would collapse.
    require(digest(actual) == digest(expected), message)


def timestamp(text):
    value = datetime.fromisoformat(text)
    require(value.utcoffset() is not None, 'timestamp missing timezone')
    return value.timestamp()


# An independent unittest inventory in a fresh interpreter per check. No code
# read from the study archive is executed. The fixtures are local and trusted.
MEASURE = '''
import json, sys, unittest
sys.path.insert(0, '.')
class Result(unittest.TestResult):
    def startTest(self, case):
        ids.append(case.id())
        super().startTest(case)
    def addSubTest(self, case, subtest, error):
        subtests.append(subtest.id())
        super().addSubTest(case, subtest, error)
ids, subtests = [], []
suite = unittest.defaultTestLoader.discover('.', pattern='test_*.py')
r = Result()
suite.run(r)
if r.errors or r.skipped or r.expectedFailures or r.unexpectedSuccesses or not ids:
    raise SystemExit('invalid or incomplete check')
print(json.dumps([sorted(ids), sorted(subtests), sorted(c.id() for c, _ in r.failures)]))
'''


def measure(files, tests):
    with TemporaryDirectory(prefix='recovery-qa-') as tmp:
        for name, text in (files | tests).items():
            require(re.fullmatch(r'[a-z][a-z0-9_]*\.py', name), 'bad fixture filename')
            (Path(tmp) / name).write_bytes(text.encode())
        result = subprocess.run([sys.executable, '-I', '-B', '-c', MEASURE],
                                cwd=tmp, env={'PATH': os.defpath, 'HOME': tmp, 'TMPDIR': tmp},
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=10,
                                check=True)
        return json.loads(result.stdout)


def fixtures():
    sources = {str(p.relative_to(PROJECT)): p.read_bytes().decode()
               for p in PROJECT.glob('*/*.py')}
    require(digest(sources) == 'a847e64dad3d213e0d84b1947dde218ee12e5720306cbdd07e80c8bb16032107',
            'inspected Python fixtures changed')
    mission = read(PROJECT / 'mission.json')
    same({t['id']: t['needs'] for t in mission['tasks']}, NEEDS, 'fixture dependencies changed')
    require([t['id'] for t in mission['tasks']] == list(NEEDS), 'fixture order changed')
    jobs, reference, assignments = {}, {}, {}
    people = {'chief': ('coordinator', None), 'programme': ('programme-manager', 'chief'),
              'engineering': ('engineering-lead', 'chief'), 'quality': ('verification-lead', 'chief')}
    for item in mission['tasks']:
        key, module = item['id'], item['module']
        owner, name, test = 'engineer-' + key, module + '.py', 'test_' + module + '.py'
        people[owner] = ('engineer', 'engineering')
        assignments[key] = dict(builder=owner, manager='engineering', reviewer='quality')
        jobs[key] = dict(needs=NEEDS[key], files={name: sources['base/' + name]},
                         brief=(PROJECT / f'brief_{module}.md').read_text(encoding='utf-8'),
                         instructions=(ROOT / 'skills/engineering/implement.md').read_text(encoding='utf-8'),
                         public={test: sources['public/' + test]}, private={test: sources['private/' + test]})
        reference[key] = {name: sources['reference/' + name]}
    org = dict(people={k: dict(role=r, manager=m) for k, (r, m) in people.items()},
               assignments=assignments, integration_reviewer='quality')
    final = {'test_integrated.py': sources['private/test_integrated.py']}
    plan = dict(goal=mission['goal'], jobs=jobs, organisation=org, final=final)
    negative = dict(reference, c={'build_report.py': sources['negative/build_report.py']})
    return plan, {'positive': reference, 'negative': negative}


def fields(record, **expected):
    for key, value in expected.items():
        same(record[key], value, f'{key} mismatch, expected {value!r}')


def agreement(folder, state, plan):
    locked = read(folder / 'requirements.json')
    same(state['plan'], dict(plan, scope=locked), 'mission or requirements changed')
    require(list(state['plan']['jobs']) == list(NEEDS), 'mission order changed')
    fields(state, protocol=2, cap=2, attempt_limit=2, plan_id=digest(state['plan']))
    fields(locked, approval='explicit', status='ACCEPTED', goal=plan['goal'], questions={}, answers={})
    inputs = read(PROJECT / 'scope.json')
    fields(locked, acceptance=inputs['acceptance'], constraints=inputs['constraints'],
           restatement=inputs['outcome'])
    fields(locked['staffing'], engineers=3, reviewers=1, cap=2, peak_builders=2, managers=3)
    for key, job in plan['jobs'].items():
        fields(locked['work'][key], **plan['organisation']['assignments'][key],
               files=list(job['files']), needs=NEEDS[key], build_minutes=inputs['work_minutes'][key])
    for band, elapsed in [('low', 20), ('high', 40)]:
        fields(locked[band], elapsed_minutes=elapsed)
    signed = locked['agreement']
    turn, = signed['turns']
    fields(turn, turn=1, action='present')
    shown = turn['presentation']
    fields(signed, attempt_limit=2, source='demo_replay', turn=1, reply='yes', presentation_id=digest(shown))
    report = dict(shown)
    require(report.pop('prompt').strip(), 'missing confirmation prompt')
    fields(report, status='AWAITING_CONFIRMATION')
    same(locked, dict(report, status='ACCEPTED', approval='explicit', agreement=signed),
         'agreement differs from presentation')
    scope_id = report.pop('scope_id')
    same(scope_id, digest([plan, list(NEEDS), inputs, report]), 'wrong scope digest')
    return timestamp(turn['at']), timestamp(signed['at'])


def check_packet(folder, plan, scope, key, attempt, ticket):
    job = plan['jobs'][key]
    public = {k: scope[k] for k in ('goal', 'restatement', 'acceptance', 'constraints', 'decisions', 'answers')}
    brief = 'Accepted mission\n' + json.dumps(public, ensure_ascii=False) + '\n\n' + job['brief']
    packet = dict(ticket=ticket, brief=brief, files=job['files'], public_tests=job['public'],
                  instructions=job['instructions'])
    same(read(folder / 'outbox' / f'{key}-{attempt}.json'), packet, 'different or nonpublic packet')


def timeline(folder, state, plan, sources, status, issued, approved_at):
    """Consume every event and trace step in the required interleaving."""
    trace = read(folder / 'trace.json')
    fields(trace, scenario=folder.name, mission=state['id'], completed=digest(state['tasks']['c']))
    queue, steps = iter(state['events']), iter(trace['steps'])
    now, confirmed = agreement(folder, state, plan)
    require(approved_at <= now, 'trial before study approval')
    leases, tickets = {}, {}
    packets = set()

    def take(stream, action, **expected):
        nonlocal now
        item = next(stream, None)
        require(item and item['action'] == action, 'missing or out-of-order ' + action)
        fields(item, **expected)
        at = item['at']
        require(type(at) in (int, float) and math.isfinite(at) and at >= now,
                'invalid time at ' + action)
        now = at
        return item

    def process(action, **expected):
        pid = take(steps, action, **expected)['pid']
        require(type(pid) is int and pid > 0, 'invalid pid')
        return pid

    def claim(key, attempt):
        item = take(queue, 'CLAIM', task=key, builder='engineer-' + key, attempt=attempt)
        ticket = item['ticket']
        require(re.fullmatch('[0-9a-f]{32}', ticket) and ticket not in issued, 'invalid or reused ticket')
        issued.add(ticket)
        fields(item, until=now + max(900, (state['plan']['scope']['work'][key]['build_minutes'][1] + 5) * 60))
        leases[key], tickets[key] = item['until'], ticket
        packets.add(f'{key}-{attempt}.json')
        check_packet(folder, plan, state['plan']['scope'], key, attempt, ticket)

    def pickup(key, attempt):
        item = take(queue, 'PICKUP', task=key, builder='engineer-' + key, attempt=attempt,
                    worker=f'worker-{key}-{attempt}', ticket=tickets[key])
        require(now < leases[key], 'pickup after expiry')
        if (key, attempt) == ('a', 1):
            leases[key] = min(leases[key], now + 8)
        fields(item, until=leases[key])
        pid = process('WORKER_READY', task=key, attempt=attempt, deadline=leases[key])
        require(pid != coordinator, 'coordinator recorded as worker')
        return pid

    def finish(key, attempt, worker_pid):
        worker, owner, files = f'worker-{key}-{attempt}', 'engineer-' + key, sources[key]
        take(queue, 'SUBMIT', task=key, worker=worker, candidate=digest(files))
        require(now < leases[key], 'submission after expiry')
        check = take(queue, 'CHECK', task=key, reviewer='quality')
        take(queue, 'CHECKED', task=key, status='PASS')
        require(now < check['at'] + 180, 'verification after expiry')
        verifier = process('VERIFIED', task=key, attempt=attempt)
        require(verifier not in (worker_pid, coordinator), 'expected separate verifier process')
        task = state['tasks'][key]
        fields(task, attempt=attempt, state='VERIFIED', builder=owner, worker=worker,
               contributors=[owner], ticket=tickets[key], checks=1, until=None,
               proposal=dict(files=files, ticket=tickets[key]))
        result, = task['history']
        fields(result, ticket=tickets[key], builder=owner, reviewer='quality',
               status='PASS', candidate=digest(files))

    coordinator = process('PRESENTED', queue_exists=False, outbox_exists=False)
    require(now <= confirmed, 'approval before presentation')
    now = confirmed
    take(queue, 'CREATED', plan=state['plan_id'])
    claim('a', 1)
    claim('c', 1)
    process('DISPATCHED', pid=coordinator, waiting_for={'b': ['a']})
    first, survivor = pickup('a', 1), pickup('c', 1)
    require(first != survivor, 'expected concurrent workers')
    process('WORKER_KILLED', pid=first, task='a', attempt=1, returncode=-9,
            early='task unavailable', duplicate='assignment already picked up')
    finish('c', 1, survivor)
    process('COORDINATOR_STOPPED', pid=coordinator)
    coordinator = process('RESTARTED')
    require(now < leases['a'], 'restart did not observe active lease')
    take(queue, 'EXPIRED', task='a', stage='BUILDING', attempt=1)
    require(now >= leases['a'], 'premature expiry')
    expired = tickets['a']
    claim('a', 2)
    take(steps, 'REASSIGNED', task='a', attempt=2, ticket=tickets['a'])
    take(steps, 'STALE_REJECTED', task='a', attempt=1, ticket=expired,
         reason='stale or wrong assignment')
    finish('a', 2, pickup('a', 2))
    claim('b', 1)
    finish('b', 1, pickup('b', 1))
    join = take(queue, 'JOIN', reviewer='quality')
    take(queue, 'JOINED', status=status, candidate=state['integration']['candidate'])
    fields(state, join_until=join['at'] + 900)
    require(now < state['join_until'], 'integration after expiry')
    require(process('JOINED', status=status) != coordinator, 'expected separate integration process')
    take(steps, 'SECOND_JOIN_REJECTED', reason='all tasks must be verified')
    require(list(queue) == list(steps) == [], 'extra queue or process event')
    require({p.name for p in (folder / 'outbox').iterdir()} == packets, 'unexpected outbox')


# Exact independent inventories. The last entry lists methods that passed
# even in the broken baseline. Neither arm uses subtests.
CASES = {
    'a/public': ('BuildLog', 'unknown_label whitespace', ''),
    'a/private': ('LogBoundaries', 'blank invalid_after_failure order_and_repeats', 'order_and_repeats'),
    'b/public': ('BuildStatus', 'empty failed_check', 'failed_check'),
    'b/private': ('StatusBoundaries', 'failure_dominates skipped_only some_ran', 'failure_dominates some_ran'),
    'c/public': ('ReportFormat', 'failing passing', ''),
    'c/private': ('ReportBoundaries', 'empty large_counts', ''),
    'integrated': ('BuildReport', 'empty late_failure skipped_only success', ''),
}
FAILURE = 'test_integrated.BuildReport.test_skipped_only'


def suites(state, plan, sources, status, fresh):
    joined = {name: text for files in sources.values() for name, text in files.items()}
    integration = state['integration']
    fields(integration, status=status, reviewer='quality', candidate=digest(joined))
    require(integration.get('reason') == ('integrated' if status == 'FAIL' else None), 'wrong failure reason')
    require(integration['suites'].keys() == CASES.keys(), 'wrong joined suites')

    def check(row, files, failures):
        fields(row, status='FAIL' if failures else 'PASS', runner_exit=0, source=digest(files),
               suite=digest(tests), ran=len(ids), ids=ids, failures=len(failures), failed_ids=failures,
               errors=0, error_ids=[], subtests=[], skipped=0, expected=0, unexpected=0)
        fresh.append((files, tests, [ids, [], failures]))

    for label, (case, names, passed) in CASES.items():
        if label == 'integrated':
            tests = plan['final']
        else:
            key, stage = label.split('/')
            job = plan['jobs'][key]
            tests = job[stage]
        prefix = Path(next(iter(tests))).stem + '.' + case + '.test_'
        ids = sorted(prefix + name for name in names.split())
        if label != 'integrated':
            result = state['tasks'][key]['history'][0]
            baseline = result['baseline' if stage == 'public' else 'private_baseline']
            check(baseline, job['files'], sorted(set(ids) - {prefix + name for name in passed.split()}))
            check(result[stage], sources[key], [])
        row = integration['suites'][label]
        fields(row, baseline_ids=ids, baseline_subtests=[])
        check(row, joined, [FAILURE] if label == 'integrated' and status == 'FAIL' else [])
    return joined


def verify(study=STUDY / 'trial', *, rerun=False):
    approval = read(STUDY / 'fixture.json')
    fields(approval, source='fixture', scope_id=APPROVED)
    require(digest(approval['scope']) == APPROVED, 'study scope changed')
    plan, controls = fixtures()
    issued, fresh, report = set(), [], {}
    for scenario, sources in controls.items():
        folder = Path(study) / scenario
        state = read(folder / 'evidence.json')
        negative = scenario == 'negative'
        status = 'FAIL' if negative else 'PASS'
        fields(state, joins=1, state='BLOCKED' if negative else 'READY_FOR_REVIEW')
        require(state['tasks'].keys() == NEEDS.keys(), 'wrong assignments')
        require(re.fullmatch('[0-9a-f]{24}', state['id']), 'invalid mission')
        timeline(folder, state, plan, sources, status, issued, timestamp(approval['at']))
        joined = suites(state, plan, sources, status, fresh)
        candidate = folder / 'candidate'
        if negative:
            require(not candidate.exists() and not candidate.is_symlink(), 'export on blocked mission')
        else:
            require({p.name for p in candidate.iterdir()} == joined.keys()
                    and all((candidate / k).read_bytes() == v.encode() for k, v in joined.items()),
                    'candidate bytes differ')
        report[scenario] = dict(mission=state['id'], state=state['state'], integration=status,
                                attempts={k: t['attempt'] for k, t in state['tasks'].items()},
                                joins=state['joins'], candidate=digest(joined),
                                failures=state['integration']['suites']['integrated']['failed_ids'])
    require(report['positive']['mission'] != report['negative']['mission'], 'reused mission')
    if rerun:
        for files, tests, expected in fresh:
            same(measure(files, tests), expected, 'fresh result differs for ' + next(iter(tests)))
    return dict(consistency='PASS', rerun='PASS' if rerun else 'NOT_TESTED', **report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study', nargs='?', type=Path, default=STUDY / 'trial')
    parser.add_argument('--rerun', action='store_true')
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.study, rerun=args.rerun), indent=2))
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError,
            OverflowError, RecursionError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
