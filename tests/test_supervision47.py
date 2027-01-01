"""Supervision over real local queues, trusted examples and offline transport."""
from copy import deepcopy
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import dialogue, routing, worker
from aura.engineering import digest
from aura.manager import dispatch
from aura.progress import progress
from aura.queue import Queue
from aura.supervision import supervision


FIXTURES = Path(__file__).parent / 'fixtures'


class Supervision(unittest.TestCase):
    def start(self, folder='summary', cap=None, *, routed=False):
        self.root = Path(self.enterContext(TemporaryDirectory())) / 'run'
        self.project = FIXTURES / folder
        if routed:
            self.project = shutil.copytree(self.project, self.root.parent / 'design')
            path = self.project / 'design.json'
            spec = dialogue.read(path)
            self.config = dict(kind='custom', model='offline', adapter='tests.pool_adapter:offline')
            needs = {t['module']: ['counting'] for t in spec['contracts']}
            profiles = {'primary': routing.describe(self.config, ['counting'])}
            spec.update(routing=dict(needs=needs, profiles=profiles, records=[]))
            path.write_text(json.dumps(spec))
        dialogue.begin(self.root, self.project, cap=cap)
        dialogue.respond(self.root, 'yes', fixture=True)
        self.q = Queue(self.root / 'run.db')

    def board(self, state=None):
        snap = state or self.q.snapshot()
        return supervision(self.root, snap, progress(self.root, state=snap))

    def submit(self, name, body=None):
        snap = self.q.snapshot()
        task = snap['tasks'][name]
        file, = snap['plan']['jobs'][name]['files']
        text = body or (self.project / 'reference' / file).read_text()
        return self.q.submit(name, dict(ticket=task['ticket'], files={file: text}))

    def verify(self, name, body=None):
        return self.q.check(name, 'quality', self.submit(name, body))

    def fail(self, name):
        task = self.q.snapshot()['tasks'][name]
        self.q.fail_build(name, task['builder'], task['ticket'], 'TIMEOUT')

    def test_snapshot_is_read_only_and_rejects_stale_progress(self):
        self.start(cap=1)
        state = self.q.snapshot()
        report = progress(self.root, state=state)
        before = deepcopy((state, report))
        first = supervision(self.root, state, report)
        self.assertEqual(first['ready'], ['a'])
        self.assertEqual(first, self.board())
        self.assertEqual((state, report), before)
        self.assertEqual(self.q.snapshot(), state)
        self.fail('a')
        with self.assertRaises(ValueError):
            supervision(self.root, self.q.snapshot(), report)
        self.assertEqual(self.board()['ready'], ['b'])

    def test_independent_branch_survives_terminal_sibling_failure(self):
        self.start('delegation')
        self.fail('b')
        first = self.board()
        self.assertEqual(first['ready'], ['a'])
        self.assertFalse(first['replan_allowed'])
        self.assertTrue(first['new_approval_required'])
        root, = first['escalations']
        self.assertEqual(root['reason'], 'TIMEOUT')
        self.assertEqual(root['blocked_descendants'], ['e', 'f'])
        self.assertEqual(root['route'], ['engineering-1', 'engineering', 'chief'])
        candidate = self.verify('a')['candidate']
        second = self.board()
        self.assertEqual(second['ready'], ['c', 'd'])
        self.assertEqual(second['preserved'], {'a': candidate})
        for edge in second['handoffs']:
            self.assertEqual(edge['source'], candidate if edge['producer'] == 'a' else None)
        dispatch(self.root)
        self.assertEqual(self.board()['ready'], ['c', 'd'])
        self.assertEqual(self.q.snapshot()['tasks']['a']['attempt'], 1)

    def test_shared_blocker_and_unexecuted_hidden_checks(self):
        self.start()
        self.verify('a', 'def count(text): return 0\n')
        self.verify('b', 'def minimum(target):\n    if type(target) is not int: raise ValueError\n    return target\n')
        result = self.board()
        self.assertTrue(result['replan_allowed'])
        self.assertEqual(result['integration']['status'], 'NOT_TESTED')
        self.assertEqual(result['ready'], [])
        a, b = result['escalations']
        for alert in [a, b]:
            self.assertEqual(alert['blocked_descendants'], ['c'])
        self.assertEqual(a['evidence']['failed_public_methods'], ['test_build_log.BuildCheck.test_public'])
        self.assertEqual(a['evidence']['hidden'], 'NOT_TESTED')
        self.assertEqual(b['evidence']['public'], 'PASS')
        self.assertEqual(b['evidence']['hidden'], 'FAIL')
        self.assertEqual(b['evidence']['failed_public_methods'], [])
        for private in ['test_private', 'def minimum', 'Traceback', 'ValueError', 'ticket']:
            self.assertNotIn(private, json.dumps(result))

    def test_refusal_does_not_leak_review_text_or_start_tests(self):
        self.start()
        self.q.request_changes('a', 'quality', self.submit('a'), 'sensitive review note')
        row = self.board()
        self.assertEqual(row['tasks']['a']['review'], 'CHANGES_REQUESTED')
        self.assertEqual(row['tasks']['a']['public'], 'NOT_TESTED')
        self.assertNotIn('sensitive', json.dumps(row))
        self.assertEqual(row['ready'], ['b'])

    def routed_review(self, name, body=None):
        snap = self.q.snapshot()
        destination = self.root / ('proposals/' + name + '-1.json')
        file, = snap['plan']['jobs'][name]['files']
        src = body or (self.project / 'reference' / file).read_text()
        answer = dict(ticket=snap['tasks'][name]['ticket'], files={file: src})
        with patch.object(worker.providers, 'propose', return_value=answer):
            worker.generate(self.q, snap, name, self.config, destination, profile='primary')
        handle = self.q.submit(name, answer, worker='provider-' + name)
        self.q.check(name, 'quality', handle)
        return answer

    def test_receipt_drift_withholds_an_accepted_handoff(self):
        self.start(routed=True)
        answer = self.routed_review('a')
        self.routed_review('b')
        self.assertEqual(self.board()['ready'], ['c'])
        path = self.root / 'receipts/a-1.json'
        receipt = dialogue.read(path)
        self.assertEqual(self.board()['tasks']['a']['receipt_id'], digest(receipt))
        for corrupt in ['wrong', None]:
            if corrupt:
                path.write_text(json.dumps(dict(receipt, candidate=corrupt)))
            else:
                path.unlink()
            result = self.board()
            self.assertEqual(result['evidence_gaps'], ['a'])
            self.assertEqual(result['ready'], [])
            self.assertNotIn('a', result['preserved'])
            self.assertIsNone(next(e for e in result['handoffs'] if e['producer']=='a')['source'])
            self.assertEqual(result['tasks']['a']['review'], 'UNVERIFIED')
            self.assertIsNone(result['tasks']['a']['receipt_id'])
            self.assertNotIn(answer['ticket'], json.dumps(result))

    def test_reservation_survives_restart_without_assuming_worker_liveness(self):
        self.start()
        a = self.q.snapshot()['tasks']['a']
        self.q.pickup('a', a['builder'], a['ticket'], 'provider-a', generated=True, seconds=4)
        pending = self.board()
        self.assertEqual(pending['tasks']['a']['stage'], 'PROVIDER_RESERVED')
        self.assertEqual(pending['ready'], ['b'])
        self.assertFalse(pending['replan_allowed'])
        clock = pending['tasks']['a']['lease_until']
        expired = Queue(self.root / 'run.db', clock=lambda: clock).snapshot()
        report = self.board(expired)
        self.assertEqual(report['tasks']['a']['stage'], 'EXPIRED')
        self.assertEqual(report['escalations'][0]['reason'], 'EXPIRED')
        self.assertEqual(report['tasks']['a']['hidden'], 'NOT_TESTED')
        self.assertEqual(report['ready'], ['b'])

    def test_verified_components_are_distinct_from_failed_integration(self):
        self.start()
        # Both build_log tests pass but a blank log is miscounted.
        self.verify('a', "def count(text): return max(1, text.count('PASS'))\n")
        self.verify('b')
        dispatch(self.root)
        self.verify('c')
        before = self.board()
        self.assertEqual(len(before['preserved']), 3)
        self.assertEqual(before['integration']['status'], 'NOT_TESTED')
        self.assertEqual(before['next_owner'], 'quality')
        self.assertEqual(self.q.join('quality')['status'], 'FAIL')
        after = self.board()
        self.assertEqual(after['preserved'], before['preserved'])
        self.assertEqual(after['integration']['status'], 'FAIL')
        self.assertEqual(after['escalations'][0]['reason'], 'INTEGRATION_FAILED')
        missing = self.q.snapshot()
        missing.pop('integration')
        self.assertEqual(self.board(missing)['integration']['status'], 'UNVERIFIED')
        self.assertTrue(after['new_approval_required'])
        self.assertNotIn('test_blank', json.dumps(after))

    def test_full_success_and_stale_source_detection(self):
        self.start()
        for name in 'abc':
            dispatch(self.root)
            self.verify(name)
        passed = self.q.join('quality')
        success = self.board()
        self.assertEqual(success['integration'], dict(status='PASS', candidate=passed['candidate']))
        self.assertEqual(success['next_owner'], 'human')
        self.assertFalse(success['new_approval_required'])
        missing = self.q.snapshot()
        del missing['integration']['suites']['integrated']
        self.assertEqual(self.board(missing)['integration']['status'], 'UNVERIFIED')
        stale = self.q.snapshot()
        stale['tasks']['a']['proposal']['files']['build_log.py'] += '# stale'
        report = self.board(stale)
        self.assertEqual(report['evidence_gaps'], ['a', 'c'])
        self.assertEqual(list(report['preserved']), ['b'])
        self.assertEqual(report['integration']['status'], 'UNVERIFIED')
        self.assertEqual(report['next_owner'], 'programme')

    def test_missing_packet_is_a_recoverable_gap_without_retry(self):
        self.start()
        path = self.root / 'outbox/a-1.json'
        packet = path.read_bytes()
        path.unlink()
        first = self.board()
        self.assertEqual(first['ready'], ['b'])
        self.assertEqual(first['evidence_gaps'], ['a'])
        self.assertFalse(first['new_approval_required'])
        dispatch(self.root)
        self.assertEqual(path.read_bytes(), packet)
        self.assertEqual(self.board()['ready'], ['a', 'b'])

    def test_only_approved_route_fields_are_projected(self):
        self.start(routed=True)
        report = progress(self.root)['supervision']
        self.assertEqual(report['tasks']['a']['assignment'],
                         dict(profile='primary', mode='TRIAL', skills=['counting']))
        self.assertNotIn('offline', json.dumps(report))
        self.assertNotIn('fingerprint', json.dumps(report))

    def test_rejected_provider_receipt_reconciles_against_submission_event(self):
        self.start(routed=True)
        self.routed_review('a', 'def count(text): return 0\n')
        board = progress(self.root)['supervision']
        root, = board['escalations']
        receipt = dialogue.read(self.root / 'receipts/a-1.json')
        self.assertEqual(root['evidence']['receipt_id'], digest(receipt))
        self.assertEqual(root['evidence']['public'], 'FAIL')
        self.assertNotIn('a', board['preserved'])
        self.assertEqual(board['ready'], ['b'])

    def test_expired_integration_never_claims_execution_or_success(self):
        self.start()
        state = self.q.snapshot()
        state.update(state='BLOCKED', joins=1)
        state['events'].append(dict(action='JOIN_EXPIRED', at=state['events'][0]['at'] + 900))
        board = self.board(state)
        self.assertEqual(board['integration'], dict(status='EXPIRED'))
        self.assertEqual(board['escalations'][-1]['reason'], 'INTEGRATION_EXPIRED')
        self.assertTrue(board['new_approval_required'])

    def test_failed_build_receipt_must_match_the_event_and_route(self):
        self.start(routed=True)
        with patch.object(worker.providers, 'propose', side_effect=TimeoutError('sensitive')):
            with self.assertRaises(TimeoutError):
                worker.generate(self.q, self.q.snapshot(), 'a', self.config,
                                self.root / 'proposals/a-1.json', profile='primary')
        file = self.root / 'receipts/a-1.json'
        receipt = dialogue.read(file)
        original = self.q.snapshot()
        complete = self.board(original)
        self.assertEqual(complete['evidence_gaps'], [])
        self.assertEqual(complete['escalations'][0]['evidence']['receipt_id'], digest(receipt))
        self.assertEqual(complete['tasks']['a']['review'], 'NOT_TESTED')
        self.assertNotIn('sensitive', json.dumps(complete))

        def rejected(state):
            board = self.board(state)
            self.assertEqual(board['evidence_gaps'], ['a'])
            self.assertEqual(board['ready'], ['b'])
            self.assertIsNone(board['tasks']['a']['receipt_id'])
            self.assertEqual(board['escalations'][0]['blocked_descendants'], ['c'])
            self.assertIsNone(board['escalations'][0]['evidence']['receipt_id'])
            self.assertEqual(board['next_owner'], 'programme')

        for change in [dict(ticket='different'), dict(task='b'), dict(status='REQUEST_FAILED'),
                       dict(route=dict(receipt['route'], profile='wrong')), dict(handoffs={'x': 1})]:
            with self.subTest(change=change):
                changed = dict(receipt, **change)
                file.write_text(json.dumps(changed))
                state = deepcopy(original)
                # Recompute the local digest to exercise the independent event checks.
                state['tasks']['a']['receipt_id'] = digest(changed)
                rejected(state)
        file.write_text(json.dumps(dict(receipt, elapsed_seconds=0)))
        rejected(original)
        file.unlink()
        rejected(original)

    def test_routed_pass_needs_consistent_counters_and_review_event(self):
        self.start(routed=True)
        self.routed_review('a')
        self.routed_review('b')
        original = self.q.snapshot()
        self.assertEqual(self.board(original)['ready'], ['c'])
        for key, value in [('errors', 1), ('skipped', 2), ('expected', 1), ('failures', 1),
                           ('ran', True), ('runner_exit', 1), ('error_ids', ['wrong']),
                           ('ids', ['unrelated']), ('subtests', ['wrong'])]:
            with self.subTest(field=key):
                state = deepcopy(original)
                result = state['tasks']['a']['history'][0]
                result['private'][key] = value
                event = next(e for e in state['events'] if e['action'] == 'CHECKED' and e['task'] == 'a')
                event['check_id'] = digest(result)
                board = self.board(state)
                self.assertEqual(list(board['preserved']), ['b'])
                self.assertEqual(board['ready'], [])
                self.assertIn('a', board['evidence_gaps'])
                self.assertEqual(board['tasks']['a']['hidden'], 'UNVERIFIED')
                self.assertTrue(any(a['reason'] == 'EVIDENCE_GAP' for a in board['escalations']))
        changed = deepcopy(original)
        changed['tasks']['a']['history'][0]['public']['log'] = 'different'
        self.assertEqual(self.board(changed)['tasks']['a']['review'], 'UNVERIFIED')

    def test_routed_integration_needs_matching_counts_and_join_event(self):
        self.start(routed=True)
        for task in 'abc':
            dispatch(self.root)
            self.routed_review(task)
        self.assertEqual(self.q.join('quality')['status'], 'PASS')
        original = self.q.snapshot()
        self.assertEqual(self.board(original)['integration']['status'], 'PASS')
        for key, value in [('failures', 1), ('errors', 1), ('skipped', 1), ('ran', 0),
                           ('unexpected', 1), ('failed_ids', ['wrong']), ('baseline_ids', [])]:
            with self.subTest(field=key):
                state = deepcopy(original)
                state['integration']['suites']['integrated'][key] = value
                joined = next(e for e in state['events'] if e['action'] == 'JOINED')
                joined['integration_id'] = digest(state['integration'])
                board = self.board(state)
                self.assertEqual(board['integration']['status'], 'UNVERIFIED')
                self.assertEqual(board['escalations'][-1]['reason'], 'INTEGRATION_EVIDENCE_GAP')
                self.assertEqual(board['next_owner'], 'programme')
        changed = deepcopy(original)
        changed['integration']['suites']['integrated']['log'] = 'different'
        self.assertEqual(self.board(changed)['integration']['status'], 'UNVERIFIED')
