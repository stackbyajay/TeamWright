"""Offline diagnosis, two-module repair and independent project replay."""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import io
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import zipfile

from . import fault_trace, trial_sandbox
from .engineering import digest, require, unique_object
from .repair_cycle import _actor


MODULES = ('core.py', 'pipeline.py')
FIXED = ('cli.py', 'README.md')
PUBLIC = 'test_public.py'


def _read(root, name):
    path = Path(root) / name
    require(not path.is_symlink() and path.is_file(), 'missing or linked project file')
    with path.open('rb') as stream:
        data = stream.read(262145)
    require(data.strip() and len(data) <= 262144, 'empty or oversized input')
    return data.decode('utf-8')


def _pin(record, field):
    return dict(record, **{field: digest(record)})


def _check(record, field, expected):
    require(type(record) is dict and type(expected) is str and record.get(field) == expected
            and digest({k: v for k, v in record.items() if k != field}) == expected,
            'record differs from the retained pin')


def _rank(rows, files):
    """Rank failing paths by squared Ochiai score, keeping exact ties deterministic."""
    calls, hits = Counter(), Counter()
    failures = 0
    for row in rows.values():
        failures += int(not row['passed'])
        for module, lines in row['lines'].items():
            for line in lines:
                calls[module, line] += 1
                if not row['passed']:
                    hits[module, line] += 1
    require(0 < failures < len(rows), 'need a public failure and a passing control')
    scores = {k: Fraction(n*n, failures*calls[k]) for k, n in hits.items()}
    lines = {name: body.replace('\r\n', '\n').replace('\r', '\n').split('\n')
             for name, body in files.items()}
    return [dict(module=m, line=n, operation=lines[m][n-1],
                 failed_hits=hits[m,n], passed_hits=calls[m,n]-hits[m,n])
            for m,n in sorted(scores, key=lambda k: (-scores[k], k))]


def _inspect(files, suite):
    rows = fault_trace.trace(files, suite)
    return _pin(dict(source=digest(files), production=digest([files[k] for k in MODULES]),
                     public=digest(suite),
                     failed=sorted(k for k,v in rows.items() if not v['passed']),
                     controls=sorted(k for k,v in rows.items() if v['passed']),
                     ranking=_rank(rows, files)), 'inspection_id')


def _inputs(project):
    folder = Path(project) / 'public'
    require(not folder.is_symlink(), 'linked public folder')
    return {k: _read(folder,k) for k in MODULES + FIXED}, _read(folder, PUBLIC)


def inspect(project, *, trusted):
    require(trusted is True, 'review local code before measurement')
    return _inspect(*_inputs(project))


def _text(value):
    require(type(value) is str and value.isprintable() and value.strip() and len(value) <= 2048,
            'provide bounded single-line reasoning')
    return value


def handoff(inspection, diagnosis, *, analyst, engineer, reviewer, topic, expected,
            lesson=None, lesson_pin=None):
    """Freeze a diagnosis before opening the correction. A solo analyst may implement it."""
    _check(inspection, 'inspection_id', expected)
    require(_actor(reviewer) not in {_actor(analyst), _actor(engineer)}, 'independent reviewer required')
    require(type(topic) is str and re.fullmatch('[a-z][a-z0-9_]{0,63}',topic), 'invalid topic')
    require(type(diagnosis) is dict and diagnosis.keys() == {'causes', 'principle'}
            and type(diagnosis['causes']) is dict and diagnosis['causes']
            and diagnosis['causes'].keys() <= set(MODULES), 'identify affected modules')
    _text(diagnosis['principle'])
    for module, item in diagnosis['causes'].items():
        require(type(item) is dict and item.keys() == {'line','reason'} and type(item['line']) is int
                and any(a['module']==module and a['line']==item['line'] for a in inspection['ranking']),
                'anchor each cause in a line executed by a failing public test')
        _text(item['reason'])
    hint = None
    if lesson is not None:
        _check(lesson, 'lesson_id', lesson_pin)
        require(lesson.keys() == {'lesson_id','topic','origin','principle','review_id'}
                and all(type(lesson[k]) is str and re.fullmatch('[0-9a-f]{64}', lesson[k])
                        for k in ('origin', 'review_id'))
                and lesson['topic'] == topic and lesson['origin'] != inspection['production'],
                'lesson needs a different project in the same topic')
        hint = _text(lesson['principle'])
    else:
        require(lesson_pin is None, 'missing lesson')
    return _pin(dict(inspection=expected, diagnosis=diagnosis, analyst=analyst, engineer=engineer,
                     reviewer=reviewer, topic=topic, advice=hint, lesson_pin=lesson_pin), 'handoff_id')


def _changes(before, after):
    require(before.keys() == after.keys(), 'changed test inventory')
    old = {k for k,v in before.items() if v['passed']}
    new = {k for k,v in after.items() if v['passed']}
    return dict(methods=len(before), passed=len(new), fixed=len(new-old),
                regressed=len(old-new), remaining=len(after)-len(new))


def _archive(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as archive:
        for name, text in sorted(files.items()):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.external_attr = 0o100644 << 16
            archive.writestr(info, text.encode('utf-8'))
    return buf.getvalue()


def _recipient(archive, cases):
    """Use only files read back from the generated archive, in a fresh sandbox per input."""
    require(type(cases) is list and 2 <= len(cases) <= 32, 'supply 2..32 command checks')
    seen = set()
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        require(sorted(z.namelist()) == sorted(MODULES + FIXED + (PUBLIC,)), 'wrong package inventory')
        files = {key:z.read(key) for key in z.namelist()}
    for case in cases:
        require(type(case) is dict and case.keys() == {'input','expected'}
                and digest(case['input']) not in seen, 'invalid or duplicate command case')
        seen.add(digest(case['input']))
        payload = json.dumps(case['input'], allow_nan=False).encode()
        require(len(payload) <= 65536, 'oversized command input')
        with TemporaryDirectory() as work:
            for name,data in files.items():
                (Path(work)/name).write_bytes(data)
            (Path(work)/'input.json').write_bytes(payload)
            cmd = ("import os,sys; fd=os.open('input.json',os.O_RDONLY); os.dup2(fd,0); "
                   "os.execv(sys.executable,[sys.executable,'-BS','cli.py'])")
            status,out,err = trial_sandbox.run(work, ['-c', cmd])
        require(status == 0 and not err and len(out.encode()) < 65536
                and digest(json.loads(out, object_pairs_hook=unique_object)) == digest(case['expected']),
                'packaged command check failed')


def _missing_import(files):
    """Distinguish a broken module boundary from a test failure in a partial rollback."""
    probe = """
try:
    import pipeline
except ImportError as exc:
    if exc.name != 'core' or not str(exc).startswith("cannot import name "):
        raise
    print('MISSING_IMPORT')
else:
    print('OK')
"""
    observations = []
    for _ in range(2):
        with TemporaryDirectory() as work:
            for name, body in files.items():
                (Path(work) / name).write_bytes(body.encode())
            status, out, err = trial_sandbox.run(work, ['-c', probe])
        require(status == 0 and not err and out in ('MISSING_IMPORT\n', 'OK\n'),
                'could not check the module boundary')
        observations.append(out)
    require(observations[0] == observations[1], 'unstable import on replay')
    return observations[0] == 'MISSING_IMPORT\n'


def _evaluate(project, packet, proposal, expected, lesson):
    _check(packet, 'handoff_id', expected)
    files, public = _inputs(project)
    folder = Path(project)/'private'
    require(not folder.is_symlink(), 'linked private folder')
    hidden = _read(folder, 'test_hidden.py')
    require(hidden.strip() != public.strip(), 'supply independent checks')
    cases = json.loads(_read(folder, 'commands.json'), object_pairs_hook=unique_object)
    inspection = _inspect(files, public)
    rebuilt = handoff(inspection, packet['diagnosis'], expected=packet['inspection'], lesson=lesson,
                      **{key:packet[key] for key in ('analyst','engineer','reviewer','topic','lesson_pin')})
    require(rebuilt == packet, 'handoff did not replay')
    proposal = Path(proposal)
    require(not proposal.is_symlink() and {p.name for p in proposal.iterdir()} == set(MODULES),
            'submit only the two production modules')
    edits = {name:_read(proposal,name) for name in MODULES}
    changed = sorted(k for k in MODULES if edits[k] != files[k])
    require(changed and set(changed) <= packet['diagnosis']['causes'].keys(),
            'every changed module needs a recorded cause')
    candidate = dict(files, **edits)
    result = dict(handoff=expected, original=inspection['production'], candidate=digest(candidate),
                  checks=digest([public,hidden,cases]), changed=changed, suites={},
                  status='HOLD', approved=False, provider_calls=0)
    # Reverting one side of a coordinated API change may prevent discovery.
    # In that case require a reproducible import break, never invent test counts.
    incompatible = []
    if len(changed) > 1:
        incompatible = [m for m in changed if _missing_import(dict(candidate, **{m:files[m]}))]
        if incompatible:
            require(not _missing_import(files) and not _missing_import(candidate),
                    'baseline and full proposal must load')
            result['incompatible_on_revert'] = incompatible
    for name, suite in [('public', public), ('hidden', hidden)]:
        def run(source):
            return fault_trace.trace(source, suite, private=name=='hidden')
        before = run(files)
        after = run(candidate)
        if name == 'public':
            require(sorted(k for k,v in before.items() if not v['passed']) == inspection['failed'],
                    'baseline no longer reproduces')
        row = result['suites'][name] = _changes(before, after)
        row['evidence'] = digest([before, after])
        row['reverted'] = {}
        for key in changed:
            # Hold the other edit fixed. Count which passing checks require this edit.
            if key in incompatible:
                row['reverted'][key] = None
                continue
            restored = before if len(changed)==1 else run(dict(candidate, **{key:files[key]}))
            row['reverted'][key] = _changes(restored, after)['fixed']
    if any(r['remaining'] for r in result['suites'].values()):
        result['reason'] = 'INCOMPLETE_REPAIR'
    elif any(not any(r['reverted'][m] for r in result['suites'].values())
             for m in changed if m not in incompatible):
        result['reason'] = 'UNSUPPORTED_EDIT'
    else:
        archive = _archive(dict(candidate, **{PUBLIC:public}))
        _recipient(archive, cases)
        result.update(status='READY_FOR_REVIEW', command_checks=len(cases),
                      archive_sha256=sha256(archive).hexdigest())
        return _pin(result, 'result_id'), archive
    return _pin(result, 'result_id'), None


def verify(project, packet, proposal, *, expected, trusted, lesson=None):
    require(trusted is True, 'review local code before measurement')
    return _evaluate(project, packet, proposal, expected, lesson)[0]


def review(project, packet, proposal, *, expected, trusted, reviewer, decision, note,
           lesson=None):
    """Rebuild the result independently. Acceptance is a trusted local review, not a release."""
    require(trusted is True and decision in ('ACCEPT','REJECT'), 'explicit review required')
    require(_actor(reviewer) == _actor(packet['reviewer']), 'wrong reviewer')
    result, data = _evaluate(project, packet, proposal, packet['handoff_id'], lesson)
    require(expected == result['result_id'] and data is not None, 'need the same complete repair')
    record = _pin(dict(reviewer=reviewer, decision=decision, result=expected,
                       note=_text(note)), 'review_id')
    advice = None
    if decision == 'ACCEPT':
        advice = _pin(dict(origin=result['original'], topic=packet['topic'],
                           principle=packet['diagnosis']['principle'],
                           review_id=record['review_id']), 'lesson_id')
    return dict(review=record, lesson=advice), data if advice else None
