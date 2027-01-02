"""Offline prediction, one correction, independent replay and scoped lessons.

The operator supplies a trusted measurement adapter and pins the contract.
Worker callbacks receive copies of public data only. Labels separate workflow
roles. They cannot authenticate people or isolate callbacks from the host.
"""
from copy import deepcopy
import json
from pathlib import Path
import re
import unicodedata

from .engineering import check_sources, digest, require, unique_object
from .manager import dump


def _json(value):
    """Reject values whose types or keys would silently change in a receipt."""
    if type(value) in (list, dict):
        if type(value) is dict:
            require(all(type(k) is str for k in value), 'non-text field')
            value = value.values()
        for item in value:
            _json(item)
    else:
        require(type(value) in (str, int, float, bool, type(None)), 'expected JSON')


def _fingerprint(value):
    _json(value)
    return digest(value)


def _actor(name):
    require(type(name) is str and name and len(name) <= 96 and name.isprintable()
            and name == name.strip(), 'invalid role name')
    return unicodedata.normalize('NFKC', name).casefold()


def _check(plan, files):
    require(type(files) is dict, 'expected file mapping')
    require(type(plan) is dict and set(plan) == {
        'brief', 'module', 'author', 'diagnostician', 'repairer', 'reviewer',
        'public', 'probe', 'private'}, 'invalid repair plan')
    reviewer = _actor(plan['reviewer'])
    require(reviewer not in {_actor(plan[k]) for k in ('author', 'diagnostician', 'repairer')},
            'independent reviewer required')
    check_sources(files)
    require(plan['module'] in files and not plan['module'].startswith('test_'),
            'expected an editable implementation module')
    require(type(plan['brief']) is str and plan['brief'].strip(), 'missing brief')
    names, inputs = set(), set()
    for stage, low, high in [('public', 2, 128), ('probe', 1, 1), ('private', 1, 128)]:
        cases = plan[stage]
        require(type(cases) is dict and low <= len(cases) <= high, 'invalid case inventory')
        for name, case in cases.items():
            require(type(name) is str and re.fullmatch(r'[a-zA-Z0-9_.-]{1,96}', name)
                    and name not in names, 'invalid or repeated case name')
            require(type(case) is dict and set(case) == {'input', 'expected'}, 'invalid case')
            key = _fingerprint(case['input'])
            require(key not in inputs, 'probe and checks need distinct inputs')
            names.add(name)
            inputs.add(key)
    return _fingerprint({'plan': plan, 'files': files})


def _measure(files, cases, observe):
    """Expected answers stay in the coordinator. A failed observation raises."""
    inputs = {k: v['input'] for k, v in cases.items()}

    def once():
        measured = deepcopy(observe(deepcopy(files), deepcopy(inputs)))
        require(type(measured) is dict and measured.keys() == cases.keys(),
                'changed measurement inventory')
        for row in measured.values():
            require(type(row) is dict and set(row) == {'actual', 'lines'}
                    and type(row['lines']) is list and
                    all(type(n) is int and n > 0 for n in row['lines']), 'invalid measurement')
        return measured

    first = once()
    require(_fingerprint(first) == _fingerprint(once()), 'unstable measurement')
    return first


def _outcomes(cases, rows):
    return {k: _fingerprint(rows[k]['actual']) == _fingerprint(case['expected'])
            for k, case in cases.items()}


def _explain(answer, source, public, failed):
    require(type(answer) is dict and set(answer) == {
        'line', 'operation', 'cause', 'forecast', 'control'}, 'invalid diagnosis')
    line = answer['line']
    rows = source.split('\n')
    require(type(line) is int and 1 <= line <= len(rows) and
            answer['operation'] == rows[line - 1] and rows[line - 1].strip()
            and any(line in public[k]['lines'] for k in failed), 'operation was not observed')
    for field in ('cause', 'control'):
        require(type(answer[field]) is str and 0 < len(answer[field].strip()) <= 2048,
                'missing explanation or control')
    _fingerprint(answer)


def _lesson(source, record, pin):
    if record is None:
        require(pin is None, 'missing prior lesson')
        return None
    require(type(record) is dict and set(record) == {'origin', 'operation', 'advice'}
            and _fingerprint(record) == pin, 'unverified lesson')
    require(all(type(v) is str and v.strip() for v in record.values()), 'invalid lesson')
    # Same operation in a different source. The old decision never transfers.
    if (digest(source) != record['origin'] and
            source.split('\n').count(record['operation']) == 1):
        return record['advice']
    return None


def _evaluate(plan, files, observe, diagnose, repair, save, hint, lesson_pin):
    module = plan['module']
    original = files[module]
    public = _measure(files, plan['public'], observe)
    results = _outcomes(plan['public'], public)
    failed = sorted(k for k, ok in results.items() if not ok)
    require(failed and any(results.values()), 'need a public failure and a passing control')
    save('public', public)
    probe, = plan['probe'].values()
    request = dict(brief=plan['brief'], module=module, source=original,
                   public=plan['public'], measurements=public, probe=probe['input'], hint=hint)
    answer = deepcopy(diagnose(deepcopy(request)))
    _explain(answer, original, public, failed)
    # The diagnosis is committed before running the challenge or requesting code.
    save('diagnosis', answer)
    measured = _measure(files, plan['probe'], observe)
    row, = measured.values()
    require(answer['line'] in row['lines'] and
            _fingerprint(row['actual']) == _fingerprint(answer['forecast']) and
            _fingerprint(row['actual']) != _fingerprint(probe['expected']),
            'prediction did not reproduce a failure')
    save('prediction', dict(diagnosis=digest(answer), observation=digest(row)))
    public_and_probe = {**public, **measured}
    baseline = dict(public_and_probe, **_measure(files, plan['private'], observe))
    cases = {**plan['public'], **plan['probe'], **plan['private']}
    before = _outcomes(cases, baseline)
    save('baseline', dict(observations=digest(baseline), passed=before))

    new = repair(deepcopy(dict(request, diagnosis=answer)))
    require(type(new) is str and new != original, 'expected one changed module')
    candidate = dict(files, **{module: new})
    check_sources(candidate)
    compile(new, module, 'exec', dont_inherit=True)
    save('candidate', candidate)
    after = {}
    for stage in ('public', 'probe', 'private'):
        after.update(_measure(candidate, plan[stage], observe))
    passed = _outcomes(cases, after)
    regressed = sorted(k for k in cases if before[k] and not passed[k])
    fixed = sorted(k for k in cases if not before[k] and passed[k])
    preserved = sorted(k for k in cases if before[k] and passed[k])
    report = dict(status='READY_FOR_REVIEW' if all(passed.values()) else 'HOLD',
                  scope=_check(plan, files), candidate=digest(candidate), prediction=digest(answer),
                  fixed=fixed, regressed=regressed, preserved=preserved,
                  failed=sorted(k for k in cases if not passed[k]),
                  observations=digest(after), baseline=digest(baseline),
                  lesson_pin=lesson_pin, hint_supplied=hint is not None, attempts=1)
    save('result', report)
    return report


def attempt(home, plan, files, observe, diagnose, repair, *, trusted, lesson=None, lesson_pin=None):
    """Create one private, write-once trial. A stopped attempt cannot be retried here."""
    require(trusted is True, 'trusted adapters required')
    home = Path(home)
    plan, files = deepcopy(plan), deepcopy(files)
    ticket = _check(plan, files)
    hint = _lesson(files[plan['module']], lesson, lesson_pin)
    home.mkdir(mode=0o700)
    dump(home / 'original.json', dict(ticket=ticket, files=files, plan=plan, hint=hint))

    def save(name, value):
        dump(home / (name + '.json'), value)

    return _evaluate(plan, files, observe, diagnose, repair, save, hint, lesson_pin)


def review(home, plan, files, observe, *, trusted, reviewer, expected, decision, note,
           lesson=None, lesson_pin=None):
    """Recompute against independently retained inputs and a pinned result.

    A reviewer checks the cause and control as well as the changed source.
    Only an affirmative, reproducible decision can issue an advisory lesson.
    """
    require(trusted is True, 'trusted adapter required')
    home = Path(home)
    require(home.is_dir() and not home.is_symlink(), 'invalid trial directory')
    plan, files = deepcopy(plan), deepcopy(files)
    ticket = _check(plan, files)
    require(reviewer == plan['reviewer'] and decision in ('ACCEPT', 'REJECT')
            and type(note) is str and 0 < len(note.strip()) <= 1024, 'invalid review')
    hint = _lesson(files[plan['module']], lesson, lesson_pin)

    def read(name):
        p = home / (name + '.json')
        require(p.is_file() and not p.is_symlink(), 'missing record')
        return json.loads(p.read_bytes(), object_pairs_hook=unique_object)

    def verify(name, value):
        require(_fingerprint(read(name)) == _fingerprint(value), 'changed ' + name)

    verify('original', dict(ticket=ticket, files=files, plan=plan, hint=hint))
    pinned = read('result')
    require(_fingerprint(pinned) == expected, 'stale decision')
    candidate, answer = read('candidate'), read('diagnosis')
    require(pinned['candidate'] == _fingerprint(candidate) and
            pinned['prediction'] == _fingerprint(answer), 'unbound repair inputs')
    report = _evaluate(plan, files, observe, lambda _: answer,
                       lambda _: candidate[plan['module']], verify, hint, lesson_pin)
    require(_fingerprint(report) == expected, 'replay differed')
    vote = dict(reviewer=reviewer, decision=decision, note=note, result=expected)
    if decision == 'ACCEPT':
        require(report['status'] == 'READY_FOR_REVIEW', 'unresolved failure')
        vote['lesson'] = dict(origin=digest(files[plan['module']]),
                              operation=answer['operation'], advice=note)
        vote['lesson_pin'] = digest(vote['lesson'])
    dump(home / 'review.json', vote)
    return vote
