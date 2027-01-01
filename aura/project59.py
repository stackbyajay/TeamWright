"""Replay original unittest methods for the archived sensor incident.

The verifier owns the immutable queue evidence and tests. Only the public
projection crosses into the collector. Submitted functions are data until
the restricted child is running. This is a small Python subset for reviewed
project tests, not a general service for arbitrary repositories.
"""
import ast
import builtins
import hashlib
import itertools  # Load for the frozen tests before entering the restricted child.
import json
import mmap
import os
from pathlib import Path
import random  # Imported by the original project tests.
import subprocess
import sys
import tempfile
import types
import unittest

if __name__ == '__main__':
    if not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode):
        raise SystemExit('Use the project59 API')
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aura import comparison, engineering, human_eval
from aura.engineering import digest, require, unique_object

REVISION = '4cfbe8d24017dad8bf3efd7c19c25f84b8a0d359'
ARCHIVE = 'c90db9fc165529162c1c7363c2c6c4c47ec6f2bd8b153a5dea38554e2fa57ab2'
ORIGINAL = '0cab62d7858d38e647be9e954b750bf38ce85ae38b39b16f74fbf0815f63c370'
_PAGE = 65536
_READY = 82


def _check_inventory(result, ids):
    require(ids and len(ids)==len(set(ids)) and sorted(result)==sorted(ids)
            and set(result.values()) <= {'PASS','FAIL','ERROR'}, 'incomplete test inventory')


def _unit(program, signature):
    tree = ast.parse(program)
    if len(tree.body)!=1 or type(tree.body[0]) is not ast.FunctionDef:
        return None
    fn = tree.body[0]
    if (fn.name!=signature[0] or [a.arg for a in fn.args.args]!=signature[1:]
            or fn.args.vararg or fn.args.kwarg or fn.args.kwonlyargs or fn.args.defaults
            or fn.args.posonlyargs or fn.decorator_list or fn.returns or getattr(fn,'type_params',())):
        return None
    if any(a.annotation for a in fn.args.args):
        return None
    allowed = set(human_eval._NODES) | {ast.Raise, ast.Mod}
    names = set(human_eval._BUILTINS) | {'isinstance','type','ValueError'}
    for n in ast.walk(fn):
        if type(n) not in allowed or (isinstance(n,ast.FunctionDef) and n is not fn):
            return None
        if isinstance(n,ast.Name) and n.id.startswith('__'):
            return None
        if isinstance(n,ast.Attribute) and n.attr not in ('append','extend','copy'):
            return None
        if isinstance(n,ast.Call) and not (isinstance(n.func,ast.Attribute) or
                    isinstance(n.func,ast.Name) and n.func.id in names):
            return None
        if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='type':
            if len(n.args)!=1 or n.keywords:
                return None
    namespace = {'__builtins__':{k:getattr(builtins,k) for k in names}}
    exec(compile(tree,'<isolated-function>','exec',dont_inherit=True),namespace)
    return namespace[fn.name]


class _Results(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.cases = {}

    def startTest(self, case):
        require(case.id() not in self.cases, 'duplicate test')
        self.cases[case.id()] = 'STARTED'
        super().startTest(case)

    def addSuccess(self, case):
        self.cases[case.id()] = 'PASS'

    def addFailure(self, case, err):
        self.cases[case.id()] = 'FAIL'

    def addError(self, case, err):
        self.cases[case.id()] = 'ERROR'

    def addSubTest(self, test, subtest, err):
        raise ValueError('subtests require a separate protocol')


def _child():
    packet = json.loads(sys.stdin.buffer.read())
    human_eval._isolate()
    for filename,source in packet['files'].items():
        sig = packet['signatures'][filename]
        try:
            fn = _unit(source,sig)
        except (ValueError,SyntaxError,TypeError,RecursionError,OverflowError):
            fn = None
        if fn is None:
            return dict(status='UNSUPPORTED')
        module = types.ModuleType(filename[:-3])
        setattr(module,sig[0],fn)
        sys.modules[module.__name__] = module
    results = {}
    for filename,src in packet['tests'].items():
        case_module = types.ModuleType(filename[:-3])
        exec(compile(src,filename,'exec',dont_inherit=True),vars(case_module))
        suite = unittest.defaultTestLoader.loadTestsFromModule(case_module)
        result = _Results()
        suite.run(result)
        require(not (result.skipped or result.unexpectedSuccesses or result.expectedFailures
                   or set(results)&set(result.cases)) and result.testsRun==len(result.cases)>0,
                'unavailable checks')
        results.update(result.cases)
    return dict(status='RAN',cases=results)


def run(files, signatures, tests, ids):
    """Execute the unchanged, trusted suite in a new interpreter."""
    engineering.check_sources(files)
    engineering.check_sources(tests)
    require(set(signatures)==set(files), 'wrong interface')
    raw = json.dumps(dict(files=files,signatures=signatures,tests=tests)).encode()
    with tempfile.TemporaryDirectory() as cwd, tempfile.TemporaryFile(dir=cwd) as output:
        output.truncate(_PAGE)
        fd = output.fileno()
        result = subprocess.run([sys.executable,'-IBS',str(Path(__file__).resolve()),str(fd)],
                 input=raw, env={}, cwd=cwd, pass_fds=(fd,), timeout=8,
                 stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        require(result.returncode==_READY,'project runner did not complete')
        report = json.loads(output.read(_PAGE).rstrip(b'\0'),object_pairs_hook=unique_object)
    if report['status']=='UNSUPPORTED':
        return report
    require(report['status']=='RAN','unexpected runner result')
    _check_inventory(report['cases'], ids)
    return report


PROJECT = 'c2e702a70a4008028b15560462b38665e9e111470dbb45eeaf57b268d96267f8'


def _project_tree(project):
    require(project.is_dir() and not project.is_symlink(),'invalid project root')
    inventory = {}
    for path in project.rglob('*'):
        require(not path.is_symlink(), 'linked project entry')
        if path.is_dir():
            continue
        require(path.is_file(), 'unexpected project entry')
        if path.parent.name=='__pycache__' and path.suffix=='.pyc':
            continue
        inventory[path.relative_to(project).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    require(digest(inventory)==PROJECT, 'project bytes or file inventory changed')


def history(archive, project):
    """Import only the closing submissions. Never open or alter the old queue."""
    entries = list(archive.iterdir())
    require(all(p.is_file() and not p.is_symlink() for p in entries),'unexpected history file')
    raw = {p.name:p.read_bytes() for p in entries}
    require(digest({k:hashlib.sha256(v).hexdigest() for k,v in raw.items()})==ARCHIVE,
            'different archived incident')
    records = {k:json.loads(v,object_pairs_hook=unique_object) for k,v in raw.items()}
    state = records['snapshot.json']
    _project_tree(project)
    layout = engineering.load_project(project)
    _project_tree(project)
    require(state['state']=='BLOCKED' and digest(state['plan'])==state['plan_id'] and
            state['plan']['jobs']==layout['jobs'] and state['plan']['final']==layout['final'],
            'original suites or scope changed')
    public,files,signatures = {},{},{}
    suites = records['final.suites.json']
    for name,job in layout['jobs'].items():
        task = state['tasks'][name]
        require(not job['needs'] and task['state']=='BLOCKED'
                and task['attempt']==len(task['history'])==state['attempt_limit'],
                'not a terminal independent failure')
        last = task['history'][-1]
        prefix = name+'-'+str(task['attempt'])+'.'
        received = records[prefix+'receipt.json']
        submission = records[prefix+'submitted.json']['proposal']
        filename, = job['files']
        source = submission['files'][filename]
        answer = json.loads(received['response']['message']['content'],object_pairs_hook=unique_object)
        require(submission==last['returned'] and last==records[prefix+'review.json']
                and received['model_digest']==comparison.IDENTITY['digest']
                and received['ticket']==submission['ticket']==last['ticket']
                and received['state']=='RECEIVED' and answer['source']==source
                and digest(submission['files'])==last['candidate'], 'unbound failed source')
        files[filename] = source
        fn, = ast.parse(job['files'][filename]).body
        sig = signatures[filename] = [fn.name,*[a.arg for a in fn.args.args]]
        public[name] = dict(file=filename,signature=sig,source=source,brief=job['brief'],
                            tests=job['public'],ids=suites[name+'/public']['ids'])
    require(digest(files)==ORIGINAL,'incorrect last submission')
    checks = {name+'/'+kind:job[kind] for name,job in layout['jobs'].items()
              for kind in ('public','private')}
    checks['integrated'] = layout['final']
    expected = records['scores.json']['final']
    require(expected['source']==ORIGINAL and checks.keys()==suites.keys()==expected['cases'].keys(),
            'incomplete original grade')
    for k,v in checks.items():
        old = suites[k]
        require(old['source']==ORIGINAL and old['suite']==digest(v) and not old['subtests'],
                'changed original project')
        _check_inventory(expected['cases'][k],old['ids'])
    return (dict(queue=state['id'],plan=state['plan_id'],archive=ARCHIVE,revision=REVISION,
                 original=ORIGINAL,jobs=public),signatures,checks,expected['cases'])


def suites(files, signatures, checks, inventory):
    measured = {}
    for k,tests in checks.items():
        row = run(files,signatures,tests,inventory[k])
        require(row['status']=='RAN','a full project check was unavailable')
        measured[k] = row['cases']
    return measured


def transitions(initial, final):
    require(initial.keys()==final.keys(),'mismatched suites')
    out = dict(gains=[],losses=[],unresolved=[],original_passes=0,final_passes=0,total=0)
    for name,cases in initial.items():
        _check_inventory(final[name],cases)
        _check_inventory(cases,final[name])
        for method in sorted(cases):
            was = cases[method]=='PASS'
            now = final[name][method]=='PASS'
            out['original_passes'] += was
            out['final_passes'] += now
            out['total'] += 1
            key = name+'/'+method
            if was and not now:
                out['losses'].append(key)
            if not was and now:
                out['gains'].append(key)
            if not now:
                out['unresolved'].append(key)
    return out


if __name__ == '__main__':
    page = mmap.mmap(int(sys.argv[1]),_PAGE)
    os.close(int(sys.argv[1]))
    page.write(json.dumps(_child()).encode())
    os._exit(_READY)
