"""Capability rules and qualification gates. No model or unreviewed source executes."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aura import routing
from aura.engineering import digest


LOCAL = dict(kind='ollama', model='alpha')
CUSTOM = dict(kind='custom', model='simulated', adapter='fixture:run')
BASIS = {'a': {'module': 'decoder'}}


def issued(profile, desc, skills, number=1):
    custom = desc['kind'] == 'custom'
    row = dict(mission=f'{number:024x}', plan_id=digest(number), task='a',
               ticket=f'{number:032x}', profile=profile, kind=desc['kind'], model=desc['model'],
               fingerprint=desc['fingerprint'], skills=skills,
               agreement_source='demo_replay' if custom else 'operator',
               mode='FIXTURE' if custom else 'EVIDENCED', status='PASS',
               source=digest('source'), integrated=digest('integration'), receipt=digest(number))
    return signed(row)


def signed(row, **changes):
    data = dict(row, **changes)
    data.pop('id', None)
    return dict(data, id=digest(data))


def rule(profiles, records=(), needs=('parse', 'validate')):
    return dict(needs=dict(decoder=list(needs)), profiles=profiles, records=list(records))


class Planning(unittest.TestCase):
    def setUp(self):
        self.local = routing.describe(LOCAL, ['parse', 'validate'])
        self.custom = routing.describe(CUSTOM, [])
        self.other = routing.describe(dict(LOCAL, model='beta'), ['validate'])

    def winner(self, *args, **kwargs):
        spec = rule(*args, **kwargs)
        before = copy.deepcopy(spec)
        result, blockers = routing.plan(spec, BASIS)
        self.assertEqual(before, spec)
        self.assertEqual(result['rule_id'], digest(spec))
        self.assertEqual(blockers, [])
        return result['assignments']['a']

    def test_describe_pins_raw_settings_without_exposing_them(self):
        config = dict(kind='openai', model='alpha', key_env='PRIVATE_NAME', endpoint='https://example.org/chat')
        with patch('aura.providers._key', side_effect=AssertionError):
            descriptor = routing.describe(config, [])
        self.assertEqual(descriptor, dict(kind='openai', model='alpha', fingerprint=digest(config),
                                          trial_skills=[]))
        self.assertNotIn('example.org', json.dumps(descriptor))
        self.assertNotIn('PRIVATE_NAME', json.dumps(descriptor))
        with self.assertRaises(ValueError):
            routing.describe(dict(config, unauthorized_option=True), [])

    def test_exact_module_coverage_and_labels(self):
        valid = rule({'engine': self.local})
        for bad in [dict(valid, secret='x'), dict(valid, needs={}), dict(valid, profiles={'': self.local}),
                    dict(valid, profiles={'engine': dict(self.local, endpoint='https://example.org')}),
                    dict(valid, profiles={'engine': dict(self.local, fingerprint='x')}),
                    dict(valid, needs=dict(decoder=['parse'], report=['parse'])),
                    dict(valid, records={})]:
            with self.subTest(row=bad), self.assertRaises(ValueError):
                routing.plan(bad, BASIS)
        for labels in [[], ['x','x'], ['x y'], [True], 'x', [['x']], ['../x']]:
            with self.subTest(labels=labels), self.assertRaises(ValueError):
                routing.plan(dict(valid, needs=dict(decoder=labels)), BASIS)

    def test_cannot_combine_two_underqualified_profiles(self):
        partial = dict(self.local, trial_skills=['parse'])
        spec = rule({'a': partial, 'b': self.other})
        plan, blockers = routing.plan(spec, BASIS)
        self.assertEqual({}, plan['assignments'])
        self.assertEqual(len(blockers), 1)
        self.assertIn('decoder', blockers[0])

    def test_partial_credit_requires_explicit_trial_on_missing_skill(self):
        no_trials = dict(self.local, trial_skills=[])
        rec = issued('worker', no_trials, ['parse'])
        _, blockers = routing.plan(rule({'worker': no_trials}, [rec]), BASIS)
        self.assertTrue(blockers)
        chosen = self.winner({'worker': self.local}, [rec])
        self.assertEqual(chosen['mode'], 'TRIAL')
        self.assertEqual(chosen['trial_skills'], ['validate'])
        self.assertEqual(chosen['evidence'], [rec['id']])

    def test_prior_success_wins_over_alphabetic_trial_and_order_is_stable(self):
        candidates = {'a': self.local, 'z': self.other}
        recs = [issued('z', self.other, ['parse']), issued('z', self.other, ['validate'], 2)]
        best = self.winner(candidates, recs)
        self.assertEqual(best['mode'], 'EVIDENCED')
        self.assertEqual(best['profile'], 'z')
        self.assertEqual(best['trial_skills'], [])
        self.assertEqual(best, self.winner(dict(reversed(candidates.items())), recs[::-1]))

    def test_repetition_does_not_break_an_equal_skill_tie(self):
        candidates = {'z': self.other, 'a': self.local}
        records = [issued('z', self.other, ['parse'], n) for n in range(1, 5)]
        records.append(issued('a', self.local, ['parse'], 5))
        winner = self.winner(candidates, records)
        self.assertEqual(winner['profile'], 'a')
        self.assertEqual(winner['evidence'], [records[-1]['id']])

    def test_synthetic_success_stays_on_same_simulated_profile(self):
        rec = issued('fixture', self.custom, ['parse','validate'])
        self.assertEqual(self.winner({'fixture': self.custom}, [rec])['mode'], 'FIXTURE')
        chosen = self.winner({'fixture': self.custom, 'live': self.local}, [rec])
        self.assertEqual((chosen['mode'], chosen['profile'], chosen['evidence']), ('TRIAL','live',[]))
        for desc in [self.local, dict(self.custom, model='changed'), dict(self.custom, fingerprint='0'*64)]:
            with self.assertRaises(ValueError):
                routing.plan(rule({'fixture': desc}, [rec]), BASIS)

    def test_reject_renaming_a_single_result_to_multiply_credit(self):
        rec = issued('engine', self.local, ['parse'])
        for duplicate in [rec, signed(rec, profile='alias', ticket='f'*32),
                          signed(rec, profile='alias', mission='f'*24)]:
            with self.assertRaises(ValueError):
                routing.plan(rule({'engine': self.local, 'alias': self.local}, [rec, duplicate]), BASIS)

    def test_invalid_record_and_inconsistent_simulation_are_refused(self):
        for name, desc in [('live', self.local), ('fixture', self.custom)]:
            rec = issued(name, desc, ['parse'])
            for bad in [dict(rec, skills=['validate']), signed(rec, status='FAIL'),
                        signed(rec, source='bad'), signed(rec, task='a/b'), signed(rec, skills=[]),
                        signed(rec, receipt=' ' * 64), signed(rec, fingerprint=digest('other')),
                        signed(rec, extra='ignored'), signed(rec, agreement_source='invalid'),
                        signed(rec, mode='EVIDENCED' if name=='fixture' else 'FIXTURE')]:
                with self.subTest(record=bad), self.assertRaises(ValueError):
                    routing.plan(rule({name: desc}, [bad]), BASIS)


class Qualification(unittest.TestCase):
    """Exercise the adapter around audit with an isolated synthetic evidence directory."""
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.file = self.root/'evidence.json'
        self.receipt_path = self.root/'receipts/a-1.json'
        self.receipt_path.parent.mkdir()
        self.receipt = None
        self.audit = patch('aura.audit.audit').start()
        self.addCleanup(patch.stopall)
        self.install(CUSTOM, 'demo_replay')

    def install(self, config, owner):
        desc = routing.describe(config, ['parse'])
        selected, _ = routing.plan(rule({'coder':desc}, needs=['parse']), BASIS)
        route = selected['assignments']['a']
        ticket = '0'*32
        files = {'decoder.py': 'fixture'}
        integrated = digest(files)
        self.saved = dict(id='1'*24, plan_id='2'*64, plan=dict(scope=dict(recommendation=dict(routing=selected))),
                          integration=dict(candidate=integrated), tasks=dict(a=dict(ticket=ticket,
                          proposal=dict(files=files))))
        self.receipt = dict(route=route, requested_model=config['model'], provider=config['kind'], ticket=ticket,
                            reported_model=config['model'] if config['kind'] != 'custom' else None,
                            candidate=integrated)
        self.file.write_text(json.dumps(self.saved))
        self.receipt_path.write_text(json.dumps(self.receipt))
        self.audit.return_value = dict(agreement_source=owner, source=integrated, consistency='PASS',
                                       baseline_replay='PASS', rerun='PASS')

    def test_never_replay_without_permission_or_for_unrouted_work(self):
        for no in [None, False, 1, 'yes']:
            with self.assertRaises(ValueError):
                routing.qualify('example', self.root, trusted=no)
        self.file.write_text(json.dumps(dict(plan={})))
        with self.assertRaises(ValueError):
            routing.qualify('example', self.root, trusted=True)
        self.audit.assert_not_called()

    def test_fixture_receipt_is_never_model_credit(self):
        for owner in ['operator','demo_replay']:
            self.install(CUSTOM, owner)
            result, = routing.qualify('example', self.root, trusted=True)
            self.audit.assert_called_with('example', self.root, rerun=True)
            self.assertEqual(result['mode'], 'FIXTURE')
            self.assertEqual(result['skills'], ['parse'])
            self.assertEqual(result['receipt'], digest(self.receipt))
            self.assertEqual(result['id'], signed(result)['id'])

    def test_decline_stale_receipt_and_changed_profile(self):
        for changes in [dict(ticket='0'*31+'1'), dict(route=dict(self.receipt['route'], profile='alias')),
                        dict(requested_model='other'), dict(candidate=digest('different'))]:
            self.receipt_path.write_text(json.dumps(dict(self.receipt, **changes)))
            with self.assertRaises(ValueError):
                routing.qualify('example', self.root, trusted=True)

    def test_replay_requires_consistent_audit_and_same_inputs(self):
        for key in ['rerun','baseline_replay','source','consistency']:
            with patch.dict(self.audit.return_value, {key:'NOT_TESTED'}), self.assertRaises(ValueError):
                routing.qualify('example', self.root, trusted=True)
        for p in [self.receipt_path, self.file]:
            original = p.read_bytes()
            def changed(*args, **kwargs):
                p.write_text('{}')
                return self.audit.return_value
            self.audit.side_effect = changed
            with self.assertRaises(ValueError):
                routing.qualify('example', self.root, trusted=True)
            p.write_bytes(original)

    def test_decline_unknown_hosted_model_and_wrong_ollama_identity(self):
        for config in [dict(kind='openai',model='example',key_env='DUMMY'), LOCAL]:
            self.install(config, 'operator')
            for reported in ['other', None]:
                self.receipt_path.write_text(json.dumps(dict(self.receipt, reported_model=reported)))
                with self.assertRaises(ValueError):
                    routing.qualify('example', self.root, trusted=True)
        self.receipt_path.write_text(json.dumps(dict(self.receipt, reported_model='alpha:latest')))
        result, = routing.qualify('example', self.root, trusted=True)
        self.assertEqual(result['mode'], 'EVIDENCED')
        self.install(LOCAL, 'demo_replay')
        with self.assertRaises(ValueError):
            routing.qualify('example', self.root, trusted=True)
