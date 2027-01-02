"""Check the public command contract of a trusted, reviewed Python application."""
from pathlib import Path
import re

from .engineering import digest, require


def describe(spec, basis):
    """Bind the CLI, examples and usage notes to the same plan as file ownership."""
    app = spec['application']
    require(isinstance(app, dict) and set(app) == {'entrypoint', 'usage', 'cases'},
            'expected an entrypoint, usage and cases')
    require(len(spec.get('deliverables', [])) == 1, 'name a single application deliverable')
    require(all(item['module'] != 'check_delivery' for item in basis.values()),
            'reserved command check filename')
    entry = app['entrypoint']
    owners = [task for task, item in basis.items() if item['module'] + '.py' == entry]
    require(len(owners) == 1 and spec['deliverables'][0] in basis[owners[0]]['outputs'],
            'the entrypoint must own the application deliverable')
    require(isinstance(app['usage'], str) and app['usage'].strip()
            and len(app['usage'].encode()) <= 4096,
            'provide application usage notes')
    cases = app['cases']
    require(isinstance(cases, list) and 2 <= len(cases) <= 16, 'provide 2..16 application cases')
    names, inputs = set(), set()
    for case in cases:
        require(isinstance(case, dict) and set(case) == {'name', 'input', 'output'},
                'each application case needs name, input and output')
        name = case['name']
        require(isinstance(name, str) and re.fullmatch('[a-z][a-z0-9_]{0,47}', name)
                and name not in names, 'invalid or duplicate application case')
        names.add(name)
        for key in ('input', 'output'):
            value = case[key]
            if key == 'output' and value is None:
                continue
            require(isinstance(value, str) and len(value.encode()) <= 65536, 'expected bounded UTF-8 text')
        require(case['input'] not in inputs, 'duplicate application input')
        inputs.add(case['input'])
    require({case['output'] is None for case in cases} == {True, False},
            'exercise both successful output and rejection')
    return dict(entrypoint=entry, owner=owners[0], contract=digest(app),
                examples=[case['name'] for case in cases])


def _snapshot(project, run):
    """Reconcile the approved design, real queue, active packets and exported source."""
    from .dialogue import read
    from .intake import ensure_current
    from .manager import encoded
    from .engineering import packet
    from .queue import Queue

    require((run / 'run.db').is_file(), 'need a completed application queue')
    state = Queue(run / 'run.db').snapshot()
    require(state['state'] == 'READY_FOR_REVIEW', 'application integration is incomplete')
    ensure_current(run, state)
    require(digest(read(run / 'evidence.json')) == digest(state), 'export differs from live queue')
    scope = state['plan']['scope']
    plan = scope['recommendation']
    spec = read(project / 'design.json')
    require(digest(spec) == plan['design_id'] and 'application' in plan
            and describe(spec, plan['basis']) == plan['application'],
            'application contract differs from the accepted design')
    source = {}
    for key, job in state['plan']['jobs'].items():
        task = state['tasks'][key]
        path = run / 'outbox' / (key + '-1.json')
        expected = encoded(packet(job, task['ticket'], scope))
        require(task['attempt'] == 1 and not path.is_symlink() and path.is_file()
                and path.read_bytes() == expected, 'missing or changed assignment: ' + key)
        source.update(task['proposal']['files'])
    candidate = run / 'candidate'
    require(not candidate.is_symlink() and {p.name for p in candidate.iterdir()} == set(source),
            'unexpected application files')
    for name, code in source.items():
        path = candidate / name
        require(not path.is_symlink() and path.is_file() and path.read_bytes() == code.encode(),
                'candidate differs from verified submission: ' + name)
    return state, spec['application'], source


def _regular(path, limit):
    """Read bounded, ordinary files only after leaving the disposable runner."""
    require(not path.is_symlink() and path.is_file() and path.stat().st_size <= limit,
            'missing, linked or oversized command artifact: ' + path.name)
    return path.read_bytes()


def _run(source, entry, case, *, existing):
    from tempfile import TemporaryDirectory
    from .trial_sandbox import run

    with TemporaryDirectory(prefix='tw-command-') as tmp:
        root = Path(tmp)
        files = {name: body.encode() for name, body in source.items()}
        input_name, output_name = ('capture data.in', 'new report.out') if existing else (
            'sample.in', 'report.out')
        files[input_name] = case['input'].encode()
        for name, data in files.items():
            (root / name).write_bytes(data)
        target = root / output_name
        old = b'previous report\x00\xff'
        if existing:
            target.write_bytes(old)
        code, out, err = run(root, [entry, input_name, output_name])
        require(code not in (124, 125), f'command timeout or isolation failure ({code})')
        require(not out and code in (0, 2) and (not err if code == 0 else err.strip()
                and 'Traceback' not in err), f'unexpected command exit or diagnostic ({code})')
        require(all(_regular(root / n, len(b)) == b for n, b in files.items()),
                'command changed its sources or input')
        expected_files = set(files)
        if existing or code == 0:
            expected_files.add(target.name)
        require({p.name for p in root.iterdir()} == expected_files, 'unexpected files after command')
        if code == 2:
            if existing:
                require(_regular(target, len(old)) == old, 'command damaged prior output')
            return None
        return _regular(target, 65536)


def exercise(app, source, jobs):
    """Replay every command twice, then look for a distinguishing input per helper."""
    entry = app['entrypoint']
    cases = app['cases']
    for case in cases:
        expected = case['output'].encode() if case['output'] is not None else None
        for existing in (False, True):
            try:
                actual = _run(source, entry, case, existing=existing)
                require(actual == expected, 'wrong output or rejection')
            except ValueError as exc:
                raise ValueError(f"{entry} failed {case['name']} (prior output={existing}): {exc}") from exc

    # A crash, missing file or rejected input does not demonstrate a useful handoff.
    witnesses = {}
    for key, job in jobs.items():
        module, = job['files']
        if module == entry:
            continue
        control = {**source, **job['files']}
        for case in cases:
            if case['output'] is None:
                continue
            try:
                observed = _run(control, entry, case, existing=False)
            except ValueError as exc:
                raise ValueError(f"invalid control for {module} on {case['name']}: {exc}") from exc
            if observed is not None and observed != case['output'].encode():
                witnesses[key] = dict(module=module, case=case['name'])
                break
        else:
            raise ValueError(f'No output change for {module}. Check its wiring or add a distinguishing example.')
    return dict(command_runs=2 * len(cases), witnesses=witnesses)


def _bundle(app, source, report):
    """Only reviewed source, public command examples, instructions and check results."""
    import hashlib
    import io
    import json
    from zipfile import ZipFile, ZipInfo

    example = next(c for c in app['cases'] if c['output'] is not None)
    readme = f"""# {app['entrypoint']}

Run with Python 3.11 or later from this directory. No third-party packages are required.

```sh
python3 -BS {app['entrypoint']} sample.in report.out
python3 -BS check_delivery.py
```

Replace `sample.in` with your input path and `report.out` with your chosen destination.
Compare the first run with `expected.out`. The second command checks every public example.

{app['usage'].strip()}

The manifest records the reviewed source, the public case results and file checksums.
It does not authenticate the sender. Review the code before running it.
"""
    require('check_delivery.py' not in source, 'reserved command check filename')
    files = {name: code.encode() for name, code in source.items()}
    files.update({
        'README.md': readme.encode(),
        'sample.in': example['input'].encode(),
        'expected.out': example['output'].encode(),
        'examples.json': (json.dumps(app, sort_keys=True, indent=2) + '\n').encode(),
        'check_delivery.py': Path(__file__).with_name('application_checks.py').read_bytes(),
    })
    sums = {n: hashlib.sha256(b).hexdigest() for n, b in files.items()}
    files['manifest.json'] = (json.dumps(dict(report, sha256=sums), sort_keys=True, indent=2) + '\n').encode()
    stream = io.BytesIO()
    with ZipFile(stream, 'w') as archive:
        for name in sorted(files):
            archive.writestr(ZipInfo(name), files[name])
    with ZipFile(stream) as archive:
        require(archive.namelist() == sorted(files) and
                all(archive.read(n) == b for n, b in files.items()), 'archive verification failed')
    return stream.getvalue()


def package(project, run, archive, *, trusted=False):
    """Audit a completed local queue and create a new ZIP without replacing any file."""
    import hashlib
    import os
    from tempfile import NamedTemporaryFile
    from .audit import audit

    require(trusted is True, 'explicit trust required for host-side source and test replay')
    project, run, archive = map(Path, (project, run, archive))
    require(archive.suffix == '.zip' and not os.path.lexists(archive), 'choose a new .zip path')
    require(not archive.resolve().is_relative_to(run.resolve()), 'keep the archive outside the run')
    state, app, source = _snapshot(project, run)
    review = audit(project, run, rerun=True)
    require(review['rerun'] == 'PASS' and review['source'] == digest(source), 'fresh audit mismatch')
    checks = exercise(app, source, state['plan']['jobs'])
    report = dict(status='READY_FOR_REVIEW', entrypoint=app['entrypoint'], contract=digest(app),
                  source=review['source'], test_methods=review['test_methods'],
                  agreement_source=review['agreement_source'], audit=review['rerun'], **checks)
    payload = _bundle(app, source, report)
    require(_snapshot(project, run) == (state, app, source), 'inputs changed during packaging')
    with NamedTemporaryFile(dir=archive.parent) as tmp:
        tmp.write(payload)
        tmp.flush()
        os.fsync(tmp.fileno())
        os.link(tmp.name, archive)
    return dict(report, archive=str(archive), archive_sha256=hashlib.sha256(payload).hexdigest())
