"""Scripted protocol controls only. No providers, solutions, execution or live evidence."""
from copy import deepcopy
from hashlib import sha256
from unittest import TestCase

from aura.engineering import digest
from aura.protocol813 import commitment, context, developer_input, event, freeze, replay


TASK = dict(id='fixture', category='test', contract='Synthetic contract', starter='fixture',
            public={'args':[0], 'actual':0, 'expected':1}, probes=[[1],[2]])
AUDIT = dict(id='fixture', category='test', total=9, original_failures=4,
             original_passes=5, independent_controls=3)
PROBES = dict(actual=[0, [2]], expected=[1, [2]], line=1, distinguishing='A')
PINS = dict(revision=digest('tree'), oracle=digest('oracle'), environment=digest('python'))
ROLES = dict(diagnostician='diagnostic', reader1='m', reader2='n', developer='author',
             verifier='checker', lead='coordinator')
SOURCE = 'opaque fixture text, never executed'


def fixture(*, dissent=False):
    plan = freeze(TASK, AUDIT, PROBES, roles=ROLES, **PINS)
    answer = deepcopy(dict(PROBES, cause='Fixture explanation.'))
    events = [event(plan, 'diagnostic', 'reserve_diagnosis', plan['context']['task']),
              event(plan, 'diagnostic', 'diagnose', answer)]
    # Fixed nonces for reproducible test data only.
    votes = {reader:dict(answer=digest(answer), mechanism=True, accurate=True,
                         no_fix=not (reader == 'm' and dissent), why='Fixture '+reader,
                         nonce=digest('salt-'+reader)) for reader in ('m','n')}
    for reader in ('m', 'n'):
        events.append(event(plan, reader, 'commit', commitment(plan, reader, votes[reader])))
    for reader in ('n', 'm'):
        events.append(event(plan, reader, 'reveal', votes[reader]))
    reservation = dict(request=digest(developer_input(TASK)), approvals=digest(events[1:6]))
    events.append(event(plan, 'author', 'reserve_repair', reservation))
    events.append(event(plan, 'author', 'submit', SOURCE))
    counts = dict(AUDIT, candidate_passes=9, candidate_failures=0, fixed=4, regressions=0,
                  controls_passed=3, status='PASS')
    measured = dict(plan=digest(plan), source=sha256(SOURCE.encode()).hexdigest(), result=counts)
    events.append(event(plan, 'checker', 'verify', digest(measured)))
    events.append(event(plan, 'coordinator', 'finish', digest(events)))
    return dict(plan=plan, events=events, current=context(TASK, **PINS), measured=measured)


def sign_history(record):
    """Ensure negative cases reach the substantive gate even with updated final hashes."""
    events = record['events']
    events[8]['payload'] = digest(record['measured'])
    events[9]['payload'] = digest(events[:9])


def challenges():
    for field in ('revision','oracle','task','environment'):
        f = fixture()
        f['current'][field] = digest('new context')
        yield 'changed_'+field, f
    for field in ('fixed','candidate_passes','candidate_failures','original_failures',
                  'original_passes','independent_controls','controls_passed','regressions','total'):
        f = fixture()
        f['measured']['result'][field] += 1
        sign_history(f)
        yield 'false_pass_'+field, f
    for slot, field, value, label in (
        (2, 'actor', 'author', 'self_approval'), (3, 'actor', 'm', 'duplicate_reader'),
        (4, 'actor', 'diagnostic', 'diagnostician_as_reader'),
        (5, 'payload', {}, 'missing_reading'), (6, 'payload', {}, 'unbound_reservation'),
        (7, 'payload', 'swapped source', 'source_drift'),
        (8, 'actor', 'author', 'self_verification'),
        (8, 'payload', digest('other evidence'), 'changed_evidence'),
        (9, 'actor', 'checker', 'self_signoff'), (9, 'payload', digest('old'), 'old_history')):
        f = fixture()
        f['events'][slot][field] = value
        if slot != 9:
            f['events'][9]['payload'] = digest(f['events'][:9])
        yield label, f
    f = fixture()
    f['events'][1]['payload']['actual'][0] = False
    yield 'bool_for_int', f
    f = fixture()
    f['events'][1]['payload']['cause'] = 'Reworded after review'
    yield 'answer_drift', f
    f = fixture()
    f['events'][3], f['events'][4] = f['events'][4], f['events'][3]
    yield 'early_disclosure', f
    f = fixture()
    f['events'][5] = deepcopy(f['events'][4])
    yield 'duplicate_reveal', f
    f = fixture()
    f['events'] = f['events'][:8] + f['events'][9:]
    yield 'premature_completion', f
    f = fixture()
    f['events'] = f['events'][:7] + [f['events'][6]]
    yield 'duplicate_repair', f
    f = fixture()
    f['measured'] = None
    yield 'no_external_measurement', f
    f = fixture()
    f['events'][1]['plan'] = digest('another task')
    yield 'wrong_scope', f
    f = fixture()
    f['events'] = f['events'][:8] + [f['events'][7]]
    yield 'second_submission', f
    yield 'disagreement', fixture(dissent=True)
    for count in (1,7):
        f = interrupted(count)
        f['events'].append(fixture()['events'][count])
        yield 'late_response_'+str(count), f


def interrupted(count):
    f = fixture()
    log = f['events'] = f['events'][:count]
    log.append(event(f['plan'], log[-1]['actor'], 'uncertain', digest(log[-1])))
    return f


def exercise():
    """Replay one valid fixture and record every rejected, incomplete or ambiguous path."""
    f = fixture()
    ok = replay(**f)
    rejected, missed = [], []
    for label, bad in challenges():
        try:
            replay(**bad)
        except ValueError:
            rejected.append(label)
        else:
            missed.append(label)
    ends = [replay(**interrupted(n))['status'] for n in (1,7)]
    states = [replay(**dict(f, events=f['events'][:n]))['status'] for n in range(10)]
    return dict(mode='OFFLINE_FIXTURE', provider_calls=0, valid=ok['status'],
                rejected=rejected, missed=missed, uncertain=ends, incomplete=states)


class Protocol(TestCase):
    def test_adversarial_matrix(self):
        result = exercise()
        self.assertEqual(result['valid'], 'OWNER_REVIEW')
        self.assertEqual(result['missed'], [])
        self.assertEqual(result['uncertain'], ['UNCERTAIN_SPENT']*2)
        self.assertNotIn('OWNER_REVIEW', result['incomplete'])
        self.assertGreaterEqual(len(set(result['rejected'])), 35)

    def test_frozen_location_and_probe_are_required(self):
        for key in ('line', 'distinguishing'):
            probes = PROBES.copy()
            del probes[key]
            with self.subTest(field=key), self.assertRaises(ValueError):
                freeze(TASK, AUDIT, probes, roles=ROLES, **PINS)
            f = fixture()
            del f['events'][1]['payload'][key]
            with self.subTest(field=key), self.assertRaises(ValueError):
                replay(**dict(f, events=f['events'][:2]))

    def test_invalid_location_or_probe_cannot_be_pinned(self):
        for key, value in (('line', True), ('line', 0), ('line', -1),
                           ('line', 1.0), ('distinguishing', 'C')):
            with self.subTest(field=key, value=value), self.assertRaises(ValueError):
                freeze(TASK, AUDIT, dict(PROBES, **{key:value}), roles=ROLES, **PINS)

    def test_wrong_location_or_distinguishing_probe_blocks_before_commitment(self):
        for key, value in (('line', 2), ('line', True), ('distinguishing', 'B')):
            f = fixture()
            f['events'][1]['payload'][key] = value
            with self.subTest(field=key, value=value), self.assertRaises(ValueError):
                replay(**dict(f, events=f['events'][:2]))

    def test_only_predeclared_lines_preserve_the_exact_probe_checks(self):
        task = dict(TASK, starter='one\ntwo\nthree\n')
        plan = freeze(task, AUDIT, PROBES, roles=ROLES, **PINS, also_lines=(3,))
        self.assertEqual(plan['probes'], digest(PROBES))
        self.assertEqual(plan['alternate_probes'], [digest(dict(PROBES, line=3))])
        def assess(**changes):
            answer = dict(PROBES, cause='synthetic explanation')
            answer.update(changes)
            log = [event(plan, 'diagnostic', 'reserve_diagnosis', plan['context']['task']),
                   event(plan, 'diagnostic', 'diagnose', answer)]
            return replay(plan, log, current=context(task, **PINS))['status']
        for n in (1,3):
            self.assertEqual(assess(line=n), 'COMMIT_READINGS')
        for edit in (dict(line=2), dict(line=3, distinguishing='B'), dict(line=3, actual=[0,[3]])):
            with self.subTest(changes=edit), self.assertRaises(ValueError):
                assess(**edit)
        for lines in ((0,), (False,), (-1,), (4,), (1,), (2,2), [2]):
            with self.subTest(lines=lines), self.assertRaises(ValueError):
                freeze(task, AUDIT, PROBES, roles=ROLES, **PINS, also_lines=lines)
        with self.assertRaises(ValueError):
            freeze(task, AUDIT, dict(PROBES, line=4), roles=ROLES, **PINS)

    def test_no_disclosed_review_or_probe_in_repair(self):
        example = dict(TASK['public'], oracle='private')
        payload = developer_input(dict(TASK, public=example, cause='private', why='private'))
        self.assertEqual(payload['public'], TASK['public'])
        self.assertEqual(set(payload), {'id','category','contract','starter','public'})

    def test_reservation_consumed_across_reopen(self):
        for n in (1,7):
            f = interrupted(n)
            result = replay(**deepcopy(f))
            self.assertTrue(result['diagnosis_reserved'])
            self.assertIs(result['repair_reserved'], n==7)
            self.assertEqual(result, replay(**f))
            f['events'].append(f['events'][n-1])
            with self.assertRaises(ValueError):
                replay(**f)

    def test_duplicate_and_blank_actor_ids(self):
        for actor in (' M ', 'Checker', 'author', ''):
            with self.assertRaises(ValueError):
                freeze(TASK, AUDIT, PROBES, roles=dict(ROLES, reader2=actor), **PINS)

    def test_missing_or_incoherent_baseline(self):
        for key,value in (('total',8),('original_failures',False),('independent_controls',0)):
            with self.assertRaises(ValueError):
                freeze(TASK, dict(AUDIT,**{key:value}), PROBES, roles=ROLES, **PINS)

    def test_rejection_if_comparison_size_changes_consistently(self):
        f = fixture()
        f['measured']['result'].update(total=8,original_passes=4,candidate_passes=8)
        sign_history(f)
        with self.assertRaises(ValueError):
            replay(**f)

    def test_committed_readings_may_arrive_in_either_order(self):
        f = fixture()
        events = f['events']
        events[2], events[3] = events[3], events[2]
        events[4], events[5] = events[5], events[4]
        events[6]['payload']['approvals'] = digest(events[1:6])
        sign_history(f)
        self.assertEqual(replay(**f)['status'], 'OWNER_REVIEW')

    def test_approval_does_not_survive_replacement(self):
        f = fixture()
        events = f['events']
        reading = events[4]['payload']
        reading['why'] = 'replacement'
        events[3]['payload'] = commitment(f['plan'], 'n', reading)
        sign_history(f)
        with self.assertRaises(ValueError):
            replay(**f)
