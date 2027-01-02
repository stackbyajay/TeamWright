"""Reproduce historical controls, issue blind work and grade matched reviews offline."""
from hashlib import sha256
import json
from pathlib import Path
import re

from . import fault_trace, review_match
from .engineering import MAX_BYTES, digest, require, unique_object
from .repair_cycle import _actor
from .repair_team import _check, _pin, _read


STAGES = ('first', 'solo', 'peer', 'guided')
_INPUTS = {'starter': 'public/solution.py', 'brief': 'public/brief.md',
           'reference': 'private/fixed.py', 'suite': 'private/test_hidden.py',
           'advice': 'private/advice.txt', 'provenance': 'private/provenance.json',
           'license': 'private/LICENSE'}


def _hash(text):
    return sha256(text.encode('utf-8')).hexdigest()


def _label(value):
    return type(value) is str and re.fullmatch('[a-z][a-z0-9_-]{0,47}', value)


def _files(root, name):
    require(_label(name), 'invalid project name')
    path = Path(root) / name
    require(not any(p.is_symlink() for p in (Path(root), path, path/'public', path/'private')),
            'linked case folder')
    return {k: _read(path, v) for k, v in _INPUTS.items()}


def _controls(files, item):
    history = json.loads(files['provenance'], object_pairs_hook=unique_object)
    require(type(history) is dict and all(history.get(k) == item[k]
            for k in ('repo', 'path', 'parent', 'fix')), 'historical pins differ')
    require(all(type(item[k]) is str and re.fullmatch('[0-9a-f]{40}', item[k])
                for k in ('parent', 'fix')) and item['parent'] != item['fix'],
            'need two distinct Git revisions')
    require(len(files['advice'].encode()) <= 2048, 'advice too long')
    before, after = (fault_trace.trace_solution(files[k], files['suite'])
                     for k in ('starter', 'reference'))
    require(before.keys() == after.keys() and any(before.values()) and not all(before.values())
            and all(after.values()), 'need a failing original, a passing control and a green fix')
    return dict(case=item['case'], cohort=item['cohort'],
                hashes={k: _hash(v) for k, v in files.items()}, original=before)


def freeze(root, plan, *, trusted):
    """Run both controls before assignment. Retain study_id outside this workspace."""
    require(trusted is True, 'explicit trust required')
    return _register(plan, lambda name: _files(root, name))


def _register(plan, material):
    require(type(plan) is dict and type(plan.get('cases')) is list and
            2 <= len(plan['cases']) <= 32, 'expected 2 to 32 cases')
    budget = plan['budget']
    for key, limit in (('stage_ms', 86400000), ('stage_bytes', MAX_BYTES)):
        require(type(budget[key]) is int and 0 < budget[key] <= limit, 'invalid stage budget')
    rows = []
    identities = set()
    for item in plan['cases']:
        require(_label(item['cohort']) and _label(item['case']), 'invalid cohort or case')
        require(all(type(item[k]) is str and item[k].strip() for k in ('repo', 'path', 'fix')),
                'missing historical identity')
        ident = (item['repo'].casefold(), item['fix'])
        require(ident not in identities, 'reused fix')
        identities.add(ident)
        rows.append(_controls(material(item['case']), item))
    require(len({r['cohort'] for r in rows}) >= 2, 'need two cohorts')
    require(len({r['case'] for r in rows}) == len(rows), 'duplicate project')
    for k in ('brief', 'starter', 'suite'):
        require(len({r['hashes'][k] for r in rows}) == len(rows), 'duplicated case material')
    return _pin(dict(plan_sha256=digest(plan), cases=rows, stage_bytes=budget['stage_bytes'],
                     stage_ms=budget['stage_ms']), 'study_id')


def _case(study, name, expected):
    _check(study, 'study_id', expected)
    rows = [r for r in study['cases'] if r['case'] == name]
    require(len(rows) == 1, 'unknown project')
    return rows[0]


def _packet(files, study_id, name, stage, first):
    require(stage in STAGES and (first is None) == (stage == 'first'), 'invalid stage or draft')
    out = dict(case=name, stage=stage, study=study_id, brief=files['brief'], starter=files['starter'])
    if first is not None:
        out.update(draft=first['source'], parent=first['receipt_id'])
    if stage == 'guided':
        out['advice'] = files['advice']
    return _pin(out, 'packet_id')


def packet(root, study, name, stage, *, expected, first=None, first_pin=None):
    """Only this projection goes to the worker. Never share the registry or evidence."""
    row = _case(study, name, expected)
    files = _files(root, name)
    require(row['hashes'] == {k: _hash(v) for k, v in files.items()}, 'case files changed')
    if first is not None:
        _check(first, 'receipt_id', first_pin)
        _verify_receipt(first, _packet(files, expected, name, 'first', None))
    else:
        require(first_pin is None, 'missing first submission')
    return _packet(files, expected, name, stage, first)


def receipt(task, source, *, expected, worker, started_ns, finished_ns):
    """Bind submitted UTF-8 source to the issued input and measured interval."""
    _check(task, 'packet_id', expected)
    _actor(worker)
    require(type(source) is str and 0 < len(source.encode()) <= MAX_BYTES and source.strip(),
            'invalid submission')
    require(type(started_ns) is int and type(finished_ns) is int and
            0 < started_ns < finished_ns < 2**63, 'invalid stage interval')
    return _pin(dict(packet=expected, worker=worker, source=source, started_ns=started_ns,
                     finished_ns=finished_ns), 'receipt_id')


def _verify_receipt(entry, task):
    fields = {k: entry[k] for k in ('worker', 'started_ns', 'finished_ns')}
    require(entry == receipt(task, entry['source'], expected=task['packet_id'], **fields),
            'submission does not match issued work')


def _validate_group(entries, files, study_id, name, seen):
    require(type(entries) is dict and entries.keys() == set(STAGES), 'missing or additional arm')
    first = entries['first']
    for stage in STAGES:
        draft = None if stage == 'first' else first
        task = _packet(files, study_id, name, stage, draft)
        _verify_receipt(entries[stage], task)
        if draft is not None:
            require(entries[stage]['started_ns'] >= first['finished_ns'], 'review predates draft')
    author, solo, peer, guided = [_actor(entries[k]['worker']) for k in STAGES]
    actors = {author, peer, guided}
    require(author == solo and len(actors) == 3 and actors.isdisjoint(seen),
            'review roles overlap or were reused')
    seen.update(actors)


def _attempt(entry, suite, baseline, first=None):
    results = fault_trace.trace_solution(entry['source'], suite)
    require(results.keys() == baseline.keys(), 'test inventory changed')
    return dict(worker=_actor(entry['worker']), source=entry['source'],
                elapsed_ms=(entry['finished_ns'] - entry['started_ns'] + 999999)//1000000,
                passed=sorted(k for k in results if results[k]),
                failed=sorted(k for k in results if not results[k]),
                parent=_hash(first['source']) if first else None)


def _counts(case, baseline):
    """Do not disclose test names or source through the summary."""
    rows = {}
    original = set(case['first']['passed'])
    controls = {name for name, passed in baseline.items() if passed}
    for k in STAGES:
        a = case[k]
        passed = set(a['passed'])
        rows[k] = dict(solved=a['solved'], passed=len(passed), failed=len(a['failed']),
                       gained=len(passed-original), lost=len(original-passed),
                       repaired=len(passed-controls), broken_controls=len(controls-passed),
                       changed=a['source_sha256'] != case['first']['source_sha256'],
                       sha256=a['source_sha256'], over_cap=a['over_cap'],
                       charged_bytes=a['bytes'], charged_ms=a['elapsed_ms'])
    return rows


def score(root, plan, study, submissions, *, expected, evidence_pin, trusted):
    """Replay the entire frozen set. No reported pass/fail lists are accepted."""
    require(trusted is True, 'explicit trust required')
    _check(study, 'study_id', expected)
    require(digest(plan) == study['plan_sha256'], 'changed plan')
    require(digest(submissions) == evidence_pin, 'changed submissions')
    require(type(submissions) is dict and submissions.keys() == {r['case'] for r in study['cases']},
            'require exactly the registered projects')
    seen, inputs = set(), {}
    for item in study['cases']:
        name = item['case']
        files = inputs[name] = _files(root, name)
        require(item['hashes'] == {k: _hash(v) for k,v in files.items()}, 'changed project')
        _validate_group(submissions[name], files, expected, name, seen)
    # Replay only the bytes already checked against the retained study ID.
    require(_register(plan, inputs.__getitem__) == study, 'historical control drift')
    manifest, rounds = [], []
    for item in study['cases']:
        name = item['case']
        hashes = item['hashes']
        identity = dict(case=name, cohort=item['cohort'], brief_sha256=hashes['brief'],
                        tests_sha256=hashes['suite'])
        manifest.append(dict(identity, methods=sorted(item['original'])))
        row = dict(identity)
        for stage in STAGES:
            row[stage] = _attempt(submissions[name][stage], inputs[name]['suite'],
                                  item['original'], None if stage == 'first' else row['first'])
        # A repeated source must agree across all arms, even across separate comparisons.
        outcomes = {hashes['starter']: sorted(k for k,v in item['original'].items() if v),
                    hashes['reference']: sorted(item['original'])}
        for stage in STAGES:
            a = row[stage]
            require(outcomes.setdefault(_hash(a['source']), a['passed']) == a['passed'],
                    'same source changed outcome')
        rounds.append(row)

    def compare(arm):
        paired = [dict({k: r[k] for k in ('case', 'brief_sha256', 'tests_sha256', 'first', 'solo')},
                       team=r[arm]) for r in rounds]
        return review_match.compare(paired, manifest, max_bytes=study['stage_bytes'],
                                    max_ms=study['stage_ms'])
    peer, guided = compare('peer'), compare('guided')
    reports = []
    for item, base, hint in zip(study['cases'], peer['cases'], guided['cases'], strict=True):
        scores = _counts(dict(base, peer=base['team'], guided=hint['team']), item['original'])
        reports.append(dict(case=item['case'], cohort=item['cohort'], scores=scores,
                            original_passed=sum(item['original'].values()),
                            methods=len(item['original'])))
    extra = sum(x['scores']['guided']['solved'] - x['scores']['peer']['solved'] for x in reports)
    totals = {stage: {key: sum(r['scores'][stage][key] for r in reports)
                      for key in ('solved', 'passed', 'failed', 'gained', 'lost', 'repaired',
                                  'broken_controls', 'changed', 'charged_ms', 'charged_bytes')}
              for stage in STAGES}
    return _pin(dict(study_id=expected, evidence=evidence_pin, cases=reports, totals=totals,
                     peer_vs_solo=peer['aggregate'], cohorts=peer['cohorts'],
                     peer_leads_each=peer['team_leads_all_cohorts'],
                     guided=guided['aggregate']['team'], guided_minus_peer=extra,
                     caveat='Local role and timing records. No inference cost or causal attribution.',
                     provider_calls=0), 'report_id')


def challenge(root, plan, study, submissions, name, suite, *, expected, evidence_pin,
              report_pin, trusted):
    """Keep post-study counterexamples separate and never revise a registered score."""
    require(trusted is True, 'explicit trust required')
    item = _case(study, name, expected)
    require(type(suite) is str and suite.strip() and len(suite.encode()) <= MAX_BYTES,
            'supply an additional suite')
    files = _files(root, name)
    require(item['hashes'] == {k: _hash(v) for k, v in files.items()}, 'changed project')
    require(suite.strip() != files['suite'].strip(), 'need new checks')
    result = score(root, plan, study, submissions, expected=expected,
                   evidence_pin=evidence_pin, trusted=trusted)
    require(result['report_id'] == report_pin, 'registered score did not reproduce')
    reference = fault_trace.trace_solution(files['reference'], suite)
    require(reference and all(reference.values()), 'historical fix fails additional suite')
    prior = next(row['scores'] for row in result['cases'] if row['case'] == name)
    observed = {_hash(files['reference']): reference}
    arms = {}
    for arm in STAGES:
        body = submissions[name][arm]['source']
        findings = fault_trace.trace_solution(body, suite)
        require(findings.keys() == reference.keys() and
                observed.setdefault(_hash(body), findings) == findings,
                'inconsistent challenge outcomes')
        failures = len(findings) - sum(findings.values())
        arms[arm] = dict(passed=sum(findings.values()), failed=failures,
                         previously_solved=bool(prior[arm]['solved']),
                         counterexample=bool(prior[arm]['solved'] and failures))
    # A challenge is evidence for an operator, never a second scoring opportunity.
    blocked = any(row['counterexample'] for row in arms.values())
    return _pin(dict(case=name, registered_report=report_pin, suite_sha256=_hash(suite),
                     methods=len(reference), arms=arms, status='HOLD' if blocked else 'NO_NEW_LOSS',
                     rescored=False), 'challenge_id')
