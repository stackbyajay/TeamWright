"""Offline examples of 0.8.13 evidence assembly. Fixture readings are never live decisions."""
from hashlib import sha256
import json
from unittest import TestCase
from unittest.mock import patch

from aura import handoff813 as flow, oracles813 as oracle
from aura.engineering import digest
from tools import qualify813 as bank


ENV = digest('test operator context')
TASK = 'audio-01'
SOURCE = 'opaque, pre-inspected fixture submission'


def diagnosis(task_id=TASK):
    return dict(oracle.probe_key(task_id), line=bank.LINES[task_id][0],
                distinguishing=oracle.distinguishing_probe(task_id), cause='Fixture explanation.')


def votes(plan, answer, *, dissent=None):
    opinions = {}
    commitments = {}
    for actor in ('muse', 'chatgpt'):
        marks = dict(mechanism=True, accurate=True, no_fix=True)
        if actor == 'muse' and dissent:
            marks[dissent] = False
        row = flow.reading(plan, answer, actor, why='Fixture assessment by ' + actor,
                           nonce=digest('fixture-' + actor), **marks)
        commitments[actor] = flow.commitment(plan, answer, row)
        opinions[actor] = row
    return commitments, opinions


def evidence(*, dissent=None):
    plan, answer = flow.plan_for(TASK, ENV), diagnosis()
    return plan, answer, *votes(plan, answer, dissent=dissent)


class Handoff(TestCase):
    def test_all_plans_preserve_the_frozen_assignments(self):
        bank_before = digest(bank.SLOTS)
        rows = {row['id']: row for row in bank.checks.audit()}
        for task in bank.tasks.public_tasks():
            tag = task['id']
            frozen = bank.private_plan(task, rows[tag], bank.pins())
            plan = flow.plan_for(tag, ENV)
            frozen['context']['environment'] = ENV
            frozen.update(roles=dict(diagnostician='carbon-diagnostician', reader1='muse',
                                     reader2='chatgpt', developer='carbon-developer',
                                     verifier='independent-verifier', lead='lead'))
            self.assertEqual(frozen, plan)
        self.assertEqual(digest(bank.SLOTS), bank_before)

    def test_unknown_task_or_placeholder_environment(self):
        for tag, env in ((TASK, None), (TASK, 'X'*64), (TASK, bank.pins()['environment']),
                         ('unknown', ENV)):
            with self.subTest(tag=tag, env=env), self.assertRaises(ValueError):
                flow.plan_for(tag, env)

    def test_changed_files_or_role_packet_cannot_be_admitted(self):
        with patch.object(bank, 'pins', return_value=dict(bank.pins(), oracle=digest('drift'))):
            with self.assertRaises(ValueError):
                flow.plan_for(TASK, ENV)
        with patch.object(bank, 'REPAIR', 'replacement prompt'):
            with self.assertRaises(ValueError):
                flow.plan_for(TASK, ENV)

    def test_readers_cannot_commit_a_wrong_diagnosis(self):
        plan, answer, _, readings = evidence()
        for field, value in [('line', 99), ('actual', []), ('expected', []),
                             ('cause', ' '), ('distinguishing', '?')]:
            wrong = dict(answer, **{field:value})
            with self.subTest(field=field), self.assertRaises(ValueError):
                flow.commitment(plan, wrong, readings['muse'])

    def test_unapproved_actor_or_malformed_vote(self):
        plan, answer, _, readings = evidence()
        fields = dict(why='Explicit', mechanism=True, accurate=True, no_fix=True, nonce='a'*64)
        for actor, changes in [('lead', {}), ('Muse', {}), ('muse', {'why':' '}),
                               ('chatgpt', {'mechanism':1}), ('muse', {'nonce':'abc'})]:
            with self.subTest(actor=actor, changes=changes), self.assertRaises(ValueError):
                flow.reading(plan, answer, actor, **{**fields, **changes})
        with self.assertRaises(ValueError):
            flow.commitment(plan, answer, dict(readings['muse'], no_fix=1))

    def test_approval_is_not_assumed(self):
        for field in ('mechanism','accurate','no_fix'):
            args = evidence(dissent=field)
            self.assertIs(args[3]['muse'][field], False)
            with self.subTest(field=field), self.assertRaises(ValueError):
                flow.review(*args)

    def test_missing_or_substituted_reader(self):
        plan, answer, commits, readings = evidence()
        for obj in (commits, readings):
            for alternate in ({'muse':obj['muse']}, dict(obj, extra=obj['muse']),
                              dict(obj, chatgpt=obj['muse'])):
                pair = (alternate, readings) if obj is commits else (commits, alternate)
                with self.assertRaises(ValueError):
                    flow.review(plan, answer, *pair)

    def test_second_reveal_cannot_copy_the_nonce(self):
        plan, answer, commits, readings = evidence()
        readings['chatgpt']['nonce'] = readings['muse']['nonce']
        commits['chatgpt'] = flow.commitment(plan, answer, readings['chatgpt'])
        with self.assertRaises(ValueError):
            flow.review(plan, answer, commits, readings)

    def test_unbound_answer_or_post_commit_edit(self):
        plan, answer, commits, readings = evidence()
        with self.assertRaises(ValueError):
            flow.review(plan, dict(answer, cause='changed'), commits, readings)
        readings['chatgpt']['why'] = 'edited after disclosure'
        with self.assertRaises(ValueError):
            flow.review(plan, answer, commits, readings)

    def test_plan_drift_invalidates_the_original_commitments(self):
        plan, answer, commits, readings = evidence()
        new = flow.plan_for(TASK, digest('different operator environment'))
        with self.assertRaises(ValueError):
            flow.review(new, answer, commits, readings)
        plan['roles']['lead'] = 'muse'
        with self.assertRaises(ValueError):
            flow.review(plan, answer, commits, readings)

    def test_valid_readings_unlock_review_only(self):
        args = json.loads(json.dumps(evidence(), sort_keys=True))
        result = flow.review(*args)
        self.assertEqual(result['status'], 'REPAIR_ELIGIBLE')
        self.assertIs(result['repair_reserved'], False)
        self.assertIsNone(result['source'])
        self.assertEqual(result['plan'], digest(args[0]))

    def test_exact_measured_result_required_for_finish(self):
        args = evidence()
        counts = oracle.compare(TASK, oracle._EXPECT[TASK])
        result = flow.finish(*args, SOURCE, counts)
        self.assertEqual(result['status'], 'OWNER_REVIEW')
        self.assertEqual(result['source'], sha256(SOURCE.encode()).hexdigest())
        self.assertIs(result['repair_reserved'], True)
        for row in (None, {'status':'PASS'}, dict(counts, independent_controls=0),
                    dict(counts, controls_passed=2), dict(counts, id='audio-02'),
                    dict(counts, fixed=0), dict(counts, regressions=1),
                    oracle.compare(TASK, oracle._starter(TASK))):
            with self.assertRaises(ValueError):
                flow.finish(*args, SOURCE, row)
        with self.assertRaises(ValueError):
            flow.finish(*args, '', counts)
        with self.assertRaises(ValueError):
            flow.finish(*evidence(dissent='no_fix'), SOURCE, counts)
