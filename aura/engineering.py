"""Engineering primitives for small, trusted Python repair exercises."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile

PACKAGE = Path(__file__).resolve().parent
ROOT = PACKAGE if (PACKAGE/'skills').is_dir() else PACKAGE.parent
MAX_BYTES = 256 * 1024


def require(value, why):
    if not value:
        raise ValueError(why)


def unique_object(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), 'duplicate JSON field')
    return result


def digest(value):
    encoded = json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def check_sources(files):
    require(isinstance(files, dict) and 0 < len(files) <= 32, 'expected 1..32 Python modules')
    for name, text in files.items():
        require(isinstance(name, str) and re.fullmatch(r'[a-zA-Z][a-zA-Z0-9_]*\.py', name),
                'expected a flat Python module name')
        require(isinstance(text, str) and text.strip() and len(text.encode()) <= MAX_BYTES,
                'empty or oversized source')


def skill(path):
    return (ROOT / 'skills' / (path + '.md')).read_text(encoding='utf-8')


def packet(job, ticket, scope=None):
    """Project only public fields into the model input."""
    brief = job['brief']
    if scope:
        context = {k:scope[k] for k in ('goal','restatement','acceptance','constraints','decisions','answers')}
        if 'lead_update' in scope:
            context['lead_update'] = scope['lead_update']
        if scope.get('agreement', {}).get('delegation_version') == 1:
            from .hierarchy import hierarchy
            # Give the engineer only the public handoff for this write target.
            items = hierarchy(scope)['assignments'].items()
            matches = [(k,v) for k,v in items if set(v['files']) == set(job['files'])]
            require(len(matches) == 1, 'expected one module owner')
            name, item = matches[0]
            context['assignment'] = dict(task=name, manager=item['manager'], builder=item['builder'],
                                         reviewer=item['reviewer'], handoffs=item['handoffs'],
                                         outputs=item['outputs'], checks=item['checks'])
            route = scope.get('recommendation', {}).get('routing')
            if route:
                assigned = route['assignments'][name]
                context['assignment']['skills'] = assigned['skills']
                team = scope['recommendation'].get('management')
                if team:
                    context['project_brief'] = team.get('brief', [])
            correction = scope.get('revision', {}).get('correction')
            if correction and correction['task'] == name:
                context['assignment']['advisory_correction'] = {
                    key: correction[key] for key in ('message','steps')}
        brief = 'Accepted mission\n' + json.dumps(context, ensure_ascii=False) + '\n\n' + brief
    return {'ticket': ticket, 'brief': brief, 'files': dict(job['files']),
            'public_tests': dict(job['public']), 'instructions': job['instructions']}


def inspect_proposal(job, ticket, proposal):
    require(isinstance(proposal, dict) and set(proposal) == {'ticket', 'files'},
            'return exactly ticket and files')
    require(proposal['ticket'] == ticket, 'stale or wrong assignment')
    code = proposal['files']
    check_sources(code)
    require(code.keys() == job['files'].keys(), 'changed file scope')
    require(code != job['files'], 'no change')
    for name, text in code.items():
        try:
            compile(text, name, 'exec')
        except (SyntaxError, ValueError) as error:
            raise ValueError(f'invalid module {name}: {error}') from error
    return digest(code)


_RUNNER = """
import inspect, json, sys, unittest, warnings
from pathlib import Path
sys.path.insert(0, str(Path('src').resolve()))
suite = unittest.defaultTestLoader.discover('cases', pattern='*.py')
class Evidence(unittest.TextTestResult):
    def startTest(self, test):
        method = getattr(test, test._testMethodName)
        if (inspect.isgeneratorfunction(method) or inspect.isasyncgenfunction(method)
                or (inspect.iscoroutinefunction(method) and
                    not isinstance(test, unittest.IsolatedAsyncioTestCase))):
            raise TypeError('Test method would not be executed: ' + test.id())
        self.started.append(test.id())
        super().startTest(test)
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.started = []
        self.subtests = []
        self.observations = []
    def note(self, test, err):
        # Short assertion or exception only, never attach a traceback or stdout.
        if not REPORT_PUBLIC_DETAILS:
            return
        self.observations.append(dict(test=test.id(), kind=err[0].__name__,
                                      detail=str(err[1]).split('\\n')[0][:140]))
    def addFailure(self, test, err):
        self.note(test, err)
        super().addFailure(test, err)
    def addError(self, test, err):
        self.note(test, err)
        super().addError(test, err)
    def addSubTest(self, test, subtest, err):
        self.subtests.append(subtest.id())
        if err:
            self.note(subtest, err)
        super().addSubTest(test, subtest, err)
warnings.filterwarnings('error', message='It is deprecated to return a value.*',
                        category=DeprecationWarning)
result = unittest.TextTestRunner(verbosity=2, resultclass=Evidence).run(suite)
counts = dict(ids=sorted(result.started), subtests=sorted(result.subtests),
              failed_ids=sorted(t.id() for t, _ in result.failures),
              error_ids=sorted(t.id() for t, _ in result.errors),
              ran=result.testsRun, failures=len(result.failures),
              errors=len(result.errors), skipped=len(result.skipped),
              expected=len(result.expectedFailures), unexpected=len(result.unexpectedSuccesses))
if REPORT_PUBLIC_DETAILS:
    counts['observations'] = result.observations
Path('counts.json').write_text(json.dumps(counts))
"""


def run_suite(code, tests, timeout=10, *, public_details=False):
    """Fresh copies avoid stale imports. Trusted input only. No sandbox."""
    check_sources(code)
    check_sources(tests)
    require(not code.keys() & tests.keys(), 'source shadows a test')
    require(not {n[:-3] for n in (*code, *tests)} & sys.stdlib_module_names,
            'module collides with Python standard library')
    require(0 < timeout <= 300, 'invalid timeout')
    with tempfile.TemporaryDirectory(prefix='aura-check-') as tmp:
        root = Path(tmp)
        for folder, files in [('src', code), ('cases', tests)]:
            (root/folder).mkdir()
            for name, text in files.items():
                (root/folder/name).write_text(text, encoding='utf-8')
        record = dict(source=digest(code), suite=digest(tests), status='ERROR')
        script = 'REPORT_PUBLIC_DETAILS = ' + str(public_details is True) + '\n' + _RUNNER
        with (root/'log').open('w+b') as output:
            proc = subprocess.Popen([sys.executable, '-I', '-B', '-c', script],
                                    cwd=root, stdin=subprocess.DEVNULL, stdout=output,
                                    stderr=subprocess.STDOUT, start_new_session=True,
                                    env={'PATH': os.defpath, 'HOME': tmp, 'TMPDIR': tmp})
            try:
                record['runner_exit'] = proc.wait(timeout)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
                record['status'] = 'TIMEOUT'
            output.seek(max(0, output.tell() - 8192))
            record['log'] = output.read(8192).decode('utf-8', 'replace')
        if record.get('runner_exit') != 0 or not (root/'counts.json').is_file():
            return record
        counts = json.loads((root/'counts.json').read_text())
        record.update(counts)
        if counts['errors'] or counts['unexpected'] or counts['expected']:
            return record
        if counts['skipped'] or not counts['ran']:
            record['status'] = 'NOT_TESTED'
        else:
            record['status'] = 'FAIL' if counts['failures'] else 'PASS'
        return record


def same_inventory(left, right):
    return all(left.get(k) == right.get(k) for k in ('ids', 'subtests'))


def verify(job, ticket, proposal, *, builder, reviewer, timeout=10):
    require(builder and reviewer and builder.strip().casefold() != reviewer.strip().casefold()
            and builder.strip() and reviewer.strip(), 'distinct reviewer required')
    candidate = inspect_proposal(job, ticket, proposal)
    original = run_suite(job['files'], job['public'], timeout)
    report = dict(ticket=ticket, builder=builder, reviewer=reviewer, candidate=candidate,
                  baseline=original, status='BLOCKED')
    if original['status'] != 'FAIL':
        report['reason'] = 'need a reproducible public assertion failure on the original'
        return report
    for kind in ('public', 'private'):
        result = run_suite(proposal['files'], job[kind], timeout)
        report[kind] = result
        before = original if kind == 'public' else run_suite(job['files'], job[kind], timeout)
        if kind == 'private':
            report['private_baseline'] = before
        if result['status'] == 'PASS' and (not same_inventory(result, before) or
                any(before.get(k) for k in ('skipped', 'expected', 'unexpected'))):
            report.update(status='BLOCKED', reason=kind + ' test inventory changed')
            return report
        if result['status'] != 'PASS':
            report.update(status=result['status'], reason=kind + ' checks did not pass')
            return report
    report['status'] = 'PASS'
    return report


def integrate(jobs, changes, final_tests, timeout=10):
    require(jobs and set(jobs) == set(changes), 'incomplete candidate')
    combined = {}
    for name, job in jobs.items():
        files = changes[name]
        check_sources(files)
        require(files.keys() == job['files'].keys() and not combined.keys() & files.keys(),
                'invalid integration scope')
        combined.update(files)
    original = {k:v for j in jobs.values() for k,v in j['files'].items()}
    result = {'candidate': digest(combined), 'suites': {}, 'status': 'PASS'}
    suites = [(name + '/' + k, j[k]) for name, j in jobs.items() for k in ('public', 'private')]
    for label, tests in suites + [('integrated', final_tests)]:
        outcome = run_suite(combined, tests, timeout)
        before = run_suite(original, tests, timeout)
        outcome['baseline_ids'] = before.get('ids')
        outcome['baseline_subtests'] = before.get('subtests')
        if outcome['status'] == 'PASS' and (not same_inventory(outcome, before) or
                any(before.get(k) for k in ('skipped', 'expected', 'unexpected'))):
            outcome.update(status='BLOCKED', reason='test inventory changed')
        result['suites'][label] = outcome
        if outcome['status'] != 'PASS' and result['status'] == 'PASS':
            result.update(status=outcome['status'], reason=label)
    return result


def load_project(folder, *, config=None):
    """Freeze a trusted repair project into a self-contained run manifest."""
    path = Path(folder)
    def read(name):
        src = path / name
        require(src.resolve().is_relative_to(path.resolve()), 'file outside project')
        return src.read_text(encoding='utf-8')
    if config is None:
        config = json.loads(read('mission.json'), object_pairs_hook=unique_object)
    require(set(config) == {'goal', 'tasks'} and isinstance(config['goal'], str)
            and config['goal'].strip(), 'mission goal and tasks required')
    require(isinstance(config['tasks'], list) and 0 < len(config['tasks']) <= 12,
            'expected 1..12 tasks')
    jobs = {}
    modules = set()
    for item in config['tasks']:
        require(set(item) == {'module', 'id', 'needs'}, 'invalid task keys')
        module, name = item['module'], item['id']
        for value in (module, name):
            require(isinstance(value, str) and re.fullmatch('[a-z][a-z0-9_]{0,63}', value),
                    'invalid task or module name')
        require(name not in jobs and module not in modules, 'duplicate task or write scope')
        modules.add(module)
        test = 'test_' + module + '.py'
        require(test != 'test_integrated.py', 'reserved test name')
        source = module + '.py'
        job = dict(files={source: read('base/' + source)}, brief=read('brief_' + module + '.md'),
                   instructions=skill('engineering/implement'), needs=item['needs'])
        require(job['brief'].strip(), 'missing brief')
        for key in ('public', 'private'):
            job[key] = {test: read(key + '/' + test)}
        for key in ('files', 'public', 'private'):
            check_sources(job[key])
        jobs[name] = job
    final = {'test_integrated.py': read('private/test_integrated.py')}
    check_sources(final)
    return dict(goal=config['goal'], jobs=jobs, final=final)
