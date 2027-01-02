"""Use explicit counter requirements to distinguish output-compatible edits.

Opt-in, trusted offline exercises only. No target labels or expected internal
values are accepted. The stream engine still generates every proposed edit.
"""
from dataclasses import replace
from pathlib import Path
import os

from . import expression_equivalence, requirement_reader, stream_repair as stream
from .change import _structure
from .engineering import check_sources, digest, require
from .repair_session import RepairSession
from .review_store import encode, lease
from .verified_findings import PracticeJob, PracticeReview


def _boundaries(rule, data):
    span = rule['span']
    width = span // rule['units']
    # Carry into the first whole unit, then into the next group. A zero
    # increment also checks whether a stored count survives an idle event.
    starts = {0, width - 1, span - 1}
    if rule['state'] == 'total':
        starts.add(2 * span - 1)
    cases = [(start, (0, 1, 0, 1)) for start in sorted(starts)]
    # Exercise large increments without inventing an unsupported event size.
    largest = max(max(events) for _, events in data)
    cases.append((span - 1, (largest, 0, largest, 1)))
    return cases


def _violation(program, sequences, rule):
    span, units = rule['span'], rule['units']
    width = span // units
    for start, events in sequences:
        state = start
        for event in events:
            previous = state
            state = stream._evaluate(program[0], previous, event)
            difference = state - previous - event
            if rule['state'] == 'total':
                valid = difference == 0
            else:
                valid = 0 <= state < span and difference % span == 0
            if not valid:
                return dict(reason='STATE', previous=previous, event=event, state=state)
            middle = stream._evaluate(program[1], state)
            residual = state - middle * width
            if rule['middle'] == 'cyclic':
                valid = 0 <= middle < units and residual % span < width
            else:
                valid = 0 <= residual < width
            if not valid:
                return dict(reason='MIDDLE', state=state, middle=middle)
    return None


def _options(project, result, unique):
    if unique is not None:
        yield result['target'], result['edit'], unique[result['target']]
        return
    for alt in result.get('alternatives', []):
        key, edit = alt['file'], alt['edit']
        name = key[:-3]
        expr = stream._parse(name, project['files'][key], 2 if name == project['stages'][0] else 1)
        limits = [edit['modulus']] if 'modulus' in edit else []
        drafts = [text for change, text in stream._edits(project['files'][key], expr, limits)
                  if change == edit]
        require(len(drafts) == 1, 'cannot reconstruct a unique edit')
        yield key, edit, drafts[0]


def _choose(project):
    rule = requirement_reader.read(project['requirement'], initial_supplied=bool(project['cases']))
    if rule is None:
        return dict(status='UNCLEAR_REQUIREMENT'), None
    require(rule['state'] in ('total', 'cyclic') and rule['middle'] in ('cyclic', 'total')
            and 0 < rule['units'] <= rule['span'] <= 10**10
            and rule['span'] % rule['units'] == 0 and rule['evidence']
            and all(s and s in project['requirement'] for s in rule['evidence']), 'invalid rule')
    stages = project['stages']
    original = [stream._parse(n, project['files'][n + '.py'], 2 if i == 0 else 1)
                for i, n in enumerate(stages)]
    data = [(s, events) for s, events, _ in project['cases']]
    if any(min(s, *events) < 0 or (rule['state'] == 'cyclic' and s >= rule['span'])
           for s, events in data):
        return dict(status='OUTSIDE_CONTRACT'), None
    probes = _boundaries(rule, data)
    # The edit search takes decimal quantities as possible moduli, regardless
    # of stage. Include sizes derived from nested units in the brief as well.
    quantities = (rule['span'], rule['units'], rule['span'] // rule['units'])
    request = project['requirement'] + ' ' + ' '.join(map(str, quantities))
    finding, unique = stream._infer(dict(project, requirement=request))
    try:
        violation = _violation(original, data + probes, rule)
    except stream._INVALID:
        violation = dict(reason='UNDEFINED')
    info = dict(rule=rule, probes=probes, searched=finding.get('searched', 0),
                output_matches=finding.get('matches', 0), decisions=[],
                original_violation=violation)
    if finding['status'] == 'NO_FAILURE':
        status = 'SILENT_VIOLATION' if info['original_violation'] else 'NO_FAILURE'
        return dict(info, status=status), None
    survivors = []
    for key, edit, text in _options(project, finding, unique):
        i = stages.index(key[:-3])
        expr = stream._parse(stages[i], text, len(original[i][1]))
        program = original[:i] + [expr] + original[i+1:]
        try:
            why = _violation(program, data + probes, rule)
        except stream._INVALID:
            why = dict(reason='UNDEFINED')
        info['decisions'].append(dict(file=key, edit=edit, rejected=why))
        if why is None:
            survivors.append((key, edit, text, expr, program))
    info['survivors'] = len(survivors)
    if not survivors:
        return dict(info, status='NO_VALID_EDIT'), None
    if len(survivors) > 1:
        if len({m[0] for m in survivors}) != 1:
            return dict(info, status='AMBIGUOUS_STAGE'), None
        proof = expression_equivalence.prove([m[3] for m in survivors])
        if proof is None:
            return dict(info, status='UNPROVEN_EQUIVALENCE'), None
        info['equivalence'] = proof
    # Only proven equals may be ranked by size. The lexical tie-break is stable.
    key, edit, text, _, program = min(survivors, key=lambda m: (len(m[2]), m[2]))
    predicted = stream._trace(program, project['cases'])
    info.update(status='PREDICTED', target=key, edit=edit,
                original_trace=finding['original_trace'], inferred_trace=predicted)
    return info, {**project['files'], key: text}


def _job(project, finding):
    tests, ids = stream._suite(project, finding)
    a, b, _ = project['stages']
    rule = finding['rule']
    span, units = rule['span'], rule['units']
    # Exercise the actual implementation in a fresh process, separately from
    # the static evaluator. Obtain each quotient and remainder with divmod.
    tests['test_bounds.py'] = f'''import unittest
from {a} import {a} as update
from {b} import {b} as convert

class Counters(unittest.TestCase):
    def test_carry(self):
        for state, events in {finding["probes"]!r}:
            for event in events:
                total = state + event
                state = update(state, event)
                self.assertIs(type(state), int)
                self.assertEqual(state, total if {rule["state"] == "total"} else divmod(total, {span})[1])
                whole = divmod(state, {span // units})[0]
                observed = convert(state)
                self.assertIs(type(observed), int)
                self.assertEqual(observed, whole if {rule["middle"] == "total"} else divmod(whole, {units})[1])
'''
    policy = digest([Path(p).read_text(encoding='utf-8') for p in
                     (__file__, stream.__file__, stream.arithmetic.__file__,
                      expression_equivalence.__file__, requirement_reader.__file__)])
    plan = digest([project, finding, policy, tests])
    job = PracticeJob(project['name'], project['requirement'] + '\nPlan ' + plan,
                      project['files'], tests, ids + ('test_bounds.Counters.test_carry',),
                      'counter-repair', 'counter-runner')
    return job, plan


def run(home, **inputs):
    """Freeze the forecast, run one proposal and return it only for independent review."""
    home = Path(home)
    project = stream._project(**inputs)
    require('test_bounds.py' not in project['files'], 'reserved module')
    try:
        finding, candidate = _choose(project)
    except stream._INVALID:
        finding, candidate = dict(status='UNSUPPORTED'), None
    result = dict(finding, source=digest(project['files']), files=project['files'], attempts=0)
    if candidate is None:
        require(not home.exists(), 'changed or incompatible assignment')
        return result

    job, plan = _job(project, finding)
    ticket = digest([plan, candidate])
    try:
        home.mkdir(mode=0o700)
        create = True
    except FileExistsError:
        create = False
    with lease(home, 'counter') as owner:
        require(owner, 'session busy')
        expected = encode(dict(plan=plan, ticket=ticket, finding=finding))
        path = home / 'prediction.json'
        if create:
            with path.open('x', encoding='utf-8') as out:
                out.write(expected)
                out.flush()
                os.fsync(out.fileno())
        require(path.is_file() and path.read_text(encoding='utf-8') == expected, 'changed prediction')
        session = RepairSession(home / 'journal', job, components={})
        if create:
            state = session.start()
        else:
            require((session.home / 'repair.sqlite3').is_file(), 'incomplete session')
            state = session.current()
        before = state['history'][0]['public']
        result.update(plan=plan, baseline=digest(before))
        if 'test_stream.Stream.test_prediction' in before['failed_ids']:
            return dict(result, status='PREDICTION_MISMATCH')
        if len(state['history']) == 1:
            state = session.attempt(ticket, result['source'], candidate)
        last = state['history'][-1]
        require(last['ticket'] == ticket and last['base'] == result['source']
                and last['changed'] == [finding['target']] and state['remaining'] == 0,
                'inconsistent journal')
        result.update(attempts=1, outcome=last['outcome'], evidence=digest(last))
        if (state['next_action'] != 'INDEPENDENT_REVIEW' or last['outcome'] != 'PUBLIC_PASS'
                or state['files'] != candidate):
            return dict(result, status='HOLD')
        return dict(result, status='AWAITING_REVIEW', files=candidate, candidate=digest(candidate))


def review(home, project, *, tests, inventory, reviewer):
    """Independently check the journaled tree. Refuse any replacement of the first review."""
    home = Path(home)
    project = stream._project(**project)
    original = project['files']
    hold = dict(status='HOLD', files=original, source=digest(original))
    finding, candidate = _choose(project)
    if candidate is None:
        return hold
    job, plan = _job(project, finding)
    snapshot = RepairSession(home / 'journal', job, components={}).current()
    if snapshot['next_action'] != 'INDEPENDENT_REVIEW':
        return hold
    ticket = digest([plan, candidate])
    last = snapshot['history'][-1]
    require(last['ticket'] == ticket and snapshot['files'] == candidate
            and last['changed'] == [finding['target']], 'different candidate')
    check_sources(tests)
    inventory = tuple(inventory)
    public = {_structure(k, v) for k, v in job.tests.items()}
    require(type(reviewer) is str and reviewer.strip().casefold() not in ('', job.builder, job.verifier)
            and not job.tests.keys() & tests.keys() and not set(inventory).intersection(job.inventory)
            and all(_structure(k, v) not in public for k, v in tests.items()), 'independent tests required')
    private = replace(job, tests=tests, inventory=inventory, verifier=reviewer)
    identity = digest([ticket, last, reviewer, inventory, tests])
    with lease(home, 'independent') as owner:
        require(owner, 'review busy')
        intent = home / 'review.plan'
        receipt = home / 'review.pass'
        if intent.exists():
            require(intent.read_text() == identity, 'changed review')
            if not receipt.exists():
                return hold
            evidence, seal = receipt.read_text().split()
            require(seal == digest([identity, evidence]), 'damaged receipt')
        else:
            require(not receipt.exists(), 'missing review reservation')
            with intent.open('x') as out:
                out.write(identity)
                out.flush()
                os.fsync(out.fileno())
            gate = PracticeReview(sharing=False, budget=3)
            proposal = replace(private, files=candidate)
            try:
                control = gate.observe(private, 'triage')
                first = gate.observe(proposal, 'integration')
                second = gate.observe(proposal, 'audit')
            except (ValueError, OSError, KeyError, TypeError):
                return hold
            if not control.failed or first.failed or first != second:
                return hold
            evidence = digest([identity, control.evidence, first.evidence, second.evidence])
            with receipt.open('x') as out:
                out.write(evidence + ' ' + digest([identity, evidence]))
                out.flush()
                os.fsync(out.fileno())
        return dict(status='AWAITING_HUMAN_REVIEW', source=digest(candidate),
                    files=candidate, evidence=evidence)
