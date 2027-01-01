"""Offline rail freight exercise. Only reviewed fixtures run, with real queue and QA."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from aura import design, dialogue, manager, routing
from aura.engineering import digest, require
from aura.pool import run_wave
from aura.progress import progress
from aura.queue import Queue

# Each tuple gives the module suffix, inputs, output, skill and public contract.
UNITS = (
    ('bookings', ['rows'], 'manifest', 'manifest',
     'Accept a list of (start, stop, tonnes) tuples of exact integers with '
     '0 <= start < stop and tonnes > 0. Return a tuple in input order, preserving duplicates.'),
    ('limit', ['capacity'], 'limit', 'validation',
     'Return the positive exact integer capacity in tonnes. Reject booleans and floats.'),
    ('loads', ['manifest'], 'segments', 'intervals',
     'Return a list of maximal positive (start, stop, total) spans in route order. '
     'Combine simultaneous arrivals and departures without expanding individual kilometres.'),
    ('peak', ['segments'], 'peak', 'statistics',
     'Return (maximum load, earliest kilometre attaining it), or (0, None) on an empty route.'),
    ('report', ['segments', 'limit', 'peak'], 'summary', 'reporting',
     'Return peak_tonnes and first_km from peak, overloaded_km strictly above the limit '
     'and excess_tonne_km as the distance-weighted excess over the limit.'),
)
NEEDS = {'freight_'+unit[0]: [unit[3]] for unit in UNITS}
PROFILES = dict(operations=['manifest'], compliance=['validation'],
                analysis=['intervals', 'statistics'], reporting=['reporting'])

# These Python texts are deliberately authored controls. A proposal must match exactly.
REFERENCE = {
    'bookings': """def bookings(rows):
    if type(rows) is not list:
        raise ValueError
    for row in rows:
        if type(row) is not tuple or len(row) != 3 or any(type(x) is not int for x in row):
            raise ValueError
        start, stop, tonnes = row
        if not (0 <= start < stop and tonnes > 0):
            raise ValueError
    return tuple(rows)
""",
    'limit': """def limit(capacity):
    if type(capacity) is not int or capacity <= 0:
        raise ValueError
    return capacity
""",
    'loads': """def loads(manifest):
    changes = {}
    for start, stop, tonnes in manifest:
        changes[start] = changes.get(start, 0) + tonnes
        changes[stop] = changes.get(stop, 0) - tonnes
    result = []
    previous = current = 0
    for km, delta in sorted(changes.items()):
        if delta == 0:
            continue
        if current:
            result.append((previous, km, current))
        current += delta
        previous = km
    return result
""",
    'peak': """def peak(segments):
    if not segments:
        return (0, None)
    start, stop, tonnes = max(segments, key=lambda row: row[2])
    return tonnes, start
""",
    'report': """def report(segments, limit, peak):
    distance = excess = 0
    for start, stop, load in segments:
        if load > limit:
            distance += stop - start
            excess += (stop - start) * (load - limit)
    return dict(peak_tonnes=peak[0], first_km=peak[1], overloaded_km=distance,
                excess_tonne_km=excess)
"""
}
MUTANT = REFERENCE['limit'].replace('type(capacity) is not int', 'not isinstance(capacity, int)')

PUBLIC = {
    'bookings': """    def test_unsorted(self):
        rows = [(4, 10, 20), (1, 5, 3)]
        self.assertEqual(bookings(rows), tuple(rows))

    def test_zero_distance(self):
        self.assertRaises(ValueError, bookings, [(1, 1, 20)])
""",
    'limit': """    def test_positive(self):
        self.assertEqual(limit(12), 12)

    def test_zero(self):
        self.assertRaises(ValueError, limit, 0)
""",
    'loads': """    def test_overlap(self):
        self.assertEqual(loads(((2, 5, 6), (0, 4, 2))), [(0, 2, 2), (2, 4, 8), (4, 5, 6)])

    def test_empty(self):
        self.assertEqual(loads(()), [])
""",
    'peak': """    def test_later(self):
        self.assertEqual(peak([(2, 4, 1), (4, 7, 9)]), (9, 4))

    def test_empty(self):
        self.assertEqual(peak([]), (0, None))
""",
    'report': """    def test_overload(self):
        self.assertEqual(report([(5, 8, 7)], 5, (7, 5)),
                         dict(peak_tonnes=7, first_km=5, overloaded_km=3, excess_tonne_km=6))

    def test_empty(self):
        self.assertEqual(report([], 7, (0, None)),
                         dict(peak_tonnes=0, first_km=None, overloaded_km=0, excess_tonne_km=0))
"""
}

PRIVATE = {
    'bookings': """    def test_repeated(self):
        self.assertEqual(bookings([(0, 1, 6)] * 2), ((0, 1, 6),) * 2)

    def test_invalid(self):
        for rows in (None, [(1, 2)], [[1, 2, 3]], [(0, 1, True)], [(1, 2, 1.5)],
                     [(-1, 9, 2)], [(3, 2, 1)], [(0, 1, 0)]):
            self.assertRaises(ValueError, bookings, rows)
""",
    'limit': """    def test_bool(self):
        self.assertRaises(ValueError, limit, True)

    def test_other_invalid(self):
        for value in (-1, 3.0, '3', None):
            self.assertRaises(ValueError, limit, value)
""",
    'loads': """    def test_contiguous(self):
        self.assertEqual(loads(((1, 3, 7), (3, 4, 2), (3, 4, 5))), [(1, 4, 7)])

    def test_sparse(self):
        self.assertEqual(loads(((1, 2, 4), (11, 10000, 4), (1, 2, 4))),
                         [(1, 2, 8), (11, 10000, 4)])
""",
    'peak': """    def test_tied(self):
        self.assertEqual(peak([(1, 2, 7), (2, 5, 1), (5, 6, 7)]), (7, 1))

    def test_origin(self):
        self.assertEqual(peak([(0, 1000, 2)]), (2, 0))
""",
    'report': """    def test_cap(self):
        self.assertEqual(report([(0, 3, 4)], 4, (4, 0)),
                         dict(peak_tonnes=4, first_km=0, overloaded_km=0, excess_tonne_km=0))

    def test_gaps(self):
        self.assertEqual(report([(1, 4, 8), (8, 9, 10)], 6, (10, 8)),
                         dict(peak_tonnes=10, first_km=8, overloaded_km=4, excess_tonne_km=10))
"""
}

INTEGRATED = """import unittest
from freight_bookings import bookings
from freight_limit import limit
from freight_loads import loads
from freight_peak import peak
from freight_report import report


def inspect(rows, capacity):
    segments = loads(bookings(rows))
    return report(segments, limit(capacity), peak(segments))


class Route(unittest.TestCase):
    def test_independent_distance_oracle(self):
        # Tiny workloads allow direct kilometre enumeration independent of the delta sweep.
        for rows in ([], [(1, 4, 3)] * 2, [(0, 3, 5), (3, 5, 5)], [(0, 1, 8), (4, 6, 8)],
                     [(2, 8, 6), (3, 5, 7), (3, 5, 4), (1, 4, 2)]):
            m = [sum(w for start, end, w in rows if start <= i < end) for i in range(8)]
            for cap in (1, 5, 8, 19):
                self.assertEqual(inspect(rows, cap), dict(
                    peak_tonnes=max(m), first_km=m.index(max(m)) if rows else None,
                    overloaded_km=sum(w > cap for w in m),
                    excess_tonne_km=sum(max(0, w-cap) for w in m)))

    def test_capacity_type(self):
        self.assertRaises(ValueError, inspect, [], True)

    def test_malformed_booking(self):
        self.assertRaises(ValueError, inspect, [(3, 7, 1), (4, 4, 2)], 5)
"""


def source(name, broken):
    return MUTANT if broken and name == 'limit' else REFERENCE[name]


def offline(packet, profile):
    filename, = packet['files']
    name = Path(filename).stem.removeprefix('freight_')
    return dict(ticket=packet['ticket'], files={filename:source(name, profile['model']=='mutant')})


def setup(folder, broken=False):
    """Prepare a local project and custom-only profiles. No queue or owner decision."""
    project, cfg = folder/'exercise', folder/'profiles.toml'
    project.mkdir(parents=True)
    for sub in ('public', 'private', 'base'):
        (project/sub).mkdir()
    contracts = []
    for name, reads, output, skill, check in UNITS:
        module = 'freight_'+name
        contracts.append(dict(module=module, reads=reads, produces=output, check=check,
                              risk='elevated' if name in ('bookings', 'loads', 'report') else 'standard'))
        starter = REFERENCE[name].splitlines()[0] + '\n    return None\n'
        (project/'base'/(module+'.py')).write_text(starter)
        (project/('brief_'+module+'.md')).write_text(check)
        for sub, suite in [('public', PUBLIC), ('private', PRIVATE)]:
            body = f'import unittest\nfrom {module} import {name}\n\n\nclass Contract(unittest.TestCase):\n'
            (project/sub/('test_'+module+'.py')).write_text(body+suite[name])
    (project/'private/test_integrated.py').write_text(INTEGRATED)
    profiles = {}
    with cfg.open('x') as stream:
        for key, skills in PROFILES.items():
            model = 'mutant' if broken and key == 'compliance' else key
            conf = dict(kind='custom', model=model, adapter='tools.check_team49:offline')
            profiles[key] = routing.describe(conf, skills)
            print(f'[profiles.{key}]', file=stream)
            for k, value in conf.items():
                print(k, '=', json.dumps(value), file=stream)
    records = {key:dict(fingerprint=row['fingerprint'], source='fixture', startup_ms=10,
                        prompt_milli_tps=100000, output_milli_tps=25000,
                        timeout_seconds=60, max_output_tokens=512) for key, row in profiles.items()}
    spec = dict(goal='Measure freight overloads on a rail route.',
                outcome='Report earliest peak and distance-weighted excess across validated bookings.',
                constraints=['Use half-open kilometre spans. Validate exact integer inputs before analysis.',
                             'Raise ValueError for malformed input. Keep all intermediate calculations exact.'],
                inputs=['rows','capacity'], questions={}, contracts=contracts,
                limits=dict(workers=2, tokens_per_call=512, total_output_tokens=2560, seconds_per_call=60),
                routing=dict(profiles=profiles, needs=NEEDS, records=[]),
                capacity=dict(max_parallel_calls=2, reserve_ms=1000, profiles=records,
                              demand={m:dict(prompt_tokens=800, output_tokens=250) for m in NEEDS}),
                management=dict(project_id='freight', roster={k:'specialist' if k=='compliance' else 'core'
                                                             for k in profiles},
                                brief=['Rail route distances use whole kilometres. Bookings unload at the stop.'],
                                novel=['freight_loads']))
    (project/'design.json').write_text(json.dumps(spec, indent=2)+'\n')
    return project, cfg


def run_control(folder, *, broken, parent=None):
    project, cfg = setup(folder, broken)
    run = folder/'run'
    offer = (dialogue.begin(run, project) if parent is None
             else dialogue.replan(parent, run, project=project))
    require(offer['status']=='AWAITING_CONFIRMATION' and not (run/'run.db').exists(),
            'fixture opened a queue before the simulated decision')
    team = offer['recommendation']['management']
    require(team['temporary_assignments']==['compliance'] and len(team['active_members'])==4
            and team['analysis']['c']['uncertainty_minutes']['novel'] > 0
            and team['analysis']['b']['added_minutes']['onboarding'] > 0,
            'missing analysis, specialist or onboarding estimate')
    routes = offer['recommendation']['routing']['assignments']
    require({k:v['profile'] for k,v in routes.items()} ==
            dict(a='operations', b='compliance', c='analysis', d='analysis', e='reporting'),
            'unexpected skill assignment')
    dialogue.respond(run, 'yes', fixture=True)
    queue = Queue(run/'run.db')
    waves = []
    passes = failures = 0
    for _ in UNITS:
        outcomes = run_wave(run, None, routing_file=cfg)
        if not outcomes:
            break
        waves.append(sorted(outcomes))
        for key, result in sorted(outcomes.items()):
            require(result=='AWAITING_INSPECTION', 'unexpected worker result '+result)
            packet = dialogue.read(run/'outbox'/(key+'-1.json'))
            require(team['brief'][0] in packet['brief'] and 'test_bool' not in json.dumps(packet),
                    'missing public handoff or exposed verifier details')
            proposal = dialogue.read(run/'proposals'/(key+'-1.json'))
            name = UNITS[ord(key)-ord('a')][0]
            expected = {'freight_'+name+'.py':source(name, broken)}
            require(proposal['files']==expected, 'refusing unreviewed source for '+key)
            handle = queue.submit(key, proposal, worker='provider-'+key)
            check = queue.check(key, 'quality', handle)
            reject = broken and key=='b'
            require(check['public']['status']=='PASS'
                    and check['status']==check['private']['status']==('FAIL' if reject else 'PASS')
                    and check['private']['failures']==int(reject), 'unexpected verifier result')
            failures += check['private']['failures']
            passes += check['public']['ran'] + check['private']['ran'] - check['private']['failures']
    calls = sorted(e['task'] for e in queue.snapshot()['events'] if e['action']=='PICKUP')
    require(calls == list('abcd' if broken else 'abcde'), 'wrong number of attempts')
    board = progress(run)['supervision']
    gate = board['recovery']['integration_gate']
    require(board['approval_current'] and not board['evidence_gaps'], 'missing review evidence')
    selected = offer['recommendation']['selected']
    report = dict(waves=waves, staffing=team['assigned'], temporary=team['temporary_assignments'],
                  approved_minutes=[selected['low'], selected['high']],
                  component_methods_passed=passes, component_methods_failed=failures,
                  preserved=sorted(board['preserved']), gate=gate)
    if broken:
        incident, = board['recovery']['cases']
        require(gate=='WITHHELD' and report['preserved']==list('acd')
                and incident['cause']=='IMPLEMENTATION_FAILED' and incident['task']=='b'
                and incident['blocked']==['e'] and board['integration']['status']=='NOT_TESTED'
                and board['tasks']['e']['attempt']==0, 'wrong isolation or escalation')
        return dict(report, incident=incident, integration='NOT_TESTED')
    require(gate=='READY' and passes==20 and not failures, 'premature integration')
    joined = queue.join('quality')
    require(joined['status']=='PASS' and joined['suites']['integrated']['ran']==3,
            'end-to-end checks failed')
    manager.export(run)
    credits = routing.qualify(project, run, trusted=True)
    require(len(credits)==5 and all(c['mode']=='FIXTURE' for c in credits)
            and progress(run)['supervision']['recovery']['integration_gate']=='COMPLETE',
            'incorrect qualification or completion')
    return dict(report, integration='PASS', integration_methods=3, after_join='COMPLETE',
                replay='PASS', fixture_records=len(credits))


def cli(*args):
    result = subprocess.run([sys.executable, '-B', '-m', 'aura', *args],
                            cwd=ROOT, text=True, stdout=subprocess.PIPE, check=True)
    return json.loads(result.stdout)


def planning_review(folder, original):
    # Two distinct diagnoses from the failed run, then another *unapproved* plan.
    spec = dialogue.read(folder/'mutant/exercise/design.json')
    register = folder/'lessons.db'
    roster = folder/'roster.json'
    roster.write_text(json.dumps(spec['management']))
    notes = [
        ('b', 'FAILED', 'The fixture deliberately used a permissive type check.',
         'Public examples alone did not establish exact type handling.',
         'Require a separate review of input type boundaries.'),
        ('c', 'EARLY', 'The adapter returned prewritten interval code.',
         'The planning estimate allowed for implementing an unfamiliar algorithm.',
         'Exclude fixture timings from live provider forecasts.'),
    ]
    saved = {}
    for key, outcome, reason, missed, change in notes:
        row = cli('lesson', original, register, key, '--author', 'offline-reviewer',
                  '--reason', reason, '--missed', missed, '--change', change,
                  '--evidence', 'Review the inspected fixture code and the component verification record.')
        require(row['outcome']==outcome and row['source']=='demo_replay', 'wrong lesson attribution')
        saved[key] = row['id']
    new = cli('staff', folder/'mutant/exercise/design.json', roster, '--register', register)
    team = new['recommendation']['management']
    require(new['status']=='DRAFT' and not new['dispatched'] and len(team['lessons'])==2
            and all(analysis['review_notes']==([saved[k]] if k in saved else [])
                    for k, analysis in team['analysis'].items()), 'lesson scope or approval drift')
    return dict(imported=len(team['lessons']), planning_only=new['status'],
                observations={note[0]:note[1] for note in notes})


def exercise(folder):
    folder = Path(folder).resolve()
    project, _ = setup(folder/'shortage')
    spec = dialogue.read(project/'design.json')
    spec['management']['roster']['compliance'] = 'unavailable'
    blocked = design.preview(spec)
    gap, = blocked['recommendation']['management']['shortages']
    require(blocked['status']=='NEEDS_REVISION' and not blocked['dispatched']
            and gap['task']=='b' and gap['required_skills']==['validation'],
            'unavailable specialist did not produce a staffing gap')
    isolated = run_control(folder/'mutant', broken=True)
    original = folder/'mutant/run'
    old = Queue(original/'run.db')
    snapshot = digest(old.snapshot())
    review = planning_review(folder, original)
    complete = run_control(folder/'control', broken=False, parent=original)
    require(snapshot==digest(old.snapshot()), 'replan changed the original run')
    return dict(result='PASS', transport='offline fixtures', live_calls=0,
                decisions='two separate simulated approvals', isolated=isolated,
                shortage=gap, lessons=review, original_unchanged=True, complete=complete)


if __name__ == '__main__':
    with TemporaryDirectory() as temp:
        print(json.dumps(exercise(Path(temp)), indent=2))
