"""Read-only recovery decisions over the routed summary fixture and original queue."""
from copy import deepcopy
import json
import shutil
import unittest
from unittest.mock import patch

from aura import dialogue, manager, recovery, routing, worker
from aura.queue import Queue
from aura.progress import progress
from tests import test_supervision47 as fixtures


class Recovery(unittest.TestCase):
    def setUp(self):
        # Reuse the reviewed 0.4.7 offline transport and inspected source controls.
        self.team = fixtures.Supervision()
        self.addCleanup(self.team.doCleanups)
        self.team.start(routed=True)
        self.q, self.root = self.team.q, self.team.root

    def read(self, state=None):
        state = state or self.q.snapshot()
        board = progress(self.root, state=state)['supervision']
        return recovery.advice(state, board)

    def simulate_timeout(self):
        with patch.object(worker.providers, 'propose', side_effect=TimeoutError('private endpoint')):
            with self.assertRaises(TimeoutError):
                worker.generate(self.q, self.q.snapshot(), 'a', self.team.config,
                                self.root / 'proposals/a-1.json', profile='primary')

    def all_modules(self, count=None):
        self.team.routed_review('a', count)
        self.team.routed_review('b')
        manager.dispatch(self.root)
        self.team.routed_review('c')

    def test_timeout_keeps_sibling_and_does_not_reassign(self):
        self.simulate_timeout()
        state = self.q.snapshot()
        board = progress(self.root, state=state)['supervision']
        before = deepcopy((state, board))
        decision = recovery.advice(state, board)
        self.assertEqual(board['ready'], ['b'])
        issue, = decision['cases']
        self.assertEqual((issue['cause'], issue['blocked']), ('TIMEOUT', ['c']))
        self.assertEqual(issue['owner'], state['plan']['organisation']['assignments']['a']['manager'])
        self.assertEqual(issue['alternative_reason'], 'NO_CAPACITY_RECORD')
        self.assertEqual(issue['alternatives'], [])
        self.assertTrue(decision['approval_required_for_changes'])
        self.assertNotIn('private endpoint', json.dumps(decision))
        self.assertEqual((state, board), before)
        self.assertEqual(self.q.snapshot(), state)
        self.team.routed_review('b')
        held = self.read()
        self.assertEqual(held['retained'], ['b'])
        self.assertEqual(held['integration_gate'], 'WITHHELD')
        self.assertEqual(self.q.snapshot()['tasks']['c']['attempt'], 0)

    def test_only_ranked_alternatives_in_the_approved_record(self):
        project = shutil.copytree(self.team.project, self.root.parent / 'sized')
        path = project / 'design.json'
        spec = dialogue.read(path)
        profiles = spec['routing']['profiles']
        for key in ('backup', 'fast', 'slow'):
            profiles[key] = routing.describe(dict(self.team.config, model=key), ['counting'])
        records = {label: dict(fingerprint=profiles[label]['fingerprint'], source='fixture',
                               startup_ms=1, output_milli_tps=rate, prompt_milli_tps=1000,
                               timeout_seconds=60, max_output_tokens=1024, evidence='a'*64)
                   for label, rate in [('primary', 3000), ('backup', 1000), ('fast', 2000), ('slow', 1)]}
        spec['capacity'] = dict(max_parallel_calls=2, reserve_ms=10, profiles=records,
                                demand={k: dict(prompt_tokens=5, output_tokens=15)
                                        for k in spec['routing']['needs']})
        path.write_text(json.dumps(spec))
        self.root = self.root.parent / 'sized-run'
        dialogue.begin(self.root, project)
        dialogue.respond(self.root, 'yes', fixture=True)
        self.q = Queue(self.root / 'run.db')
        self.simulate_timeout()
        state = self.q.snapshot()
        board = progress(self.root, state=state)['supervision']
        item, = board['recovery']['cases']
        self.assertEqual(item['alternatives'], ['fast', 'backup'])
        self.assertIsNone(item['alternative_reason'])
        self.assertNotIn('forecast_ms', json.dumps(item))
        self.assertEqual(self.q.snapshot(), state)
        row = state['plan']['scope']['recommendation']['capacity']['tasks']['a']
        for invalid in (dict(profile='wrong'), dict(status='UNKNOWN'), dict(alternatives=['slow'])):
            copy = deepcopy(state)
            copy['plan']['scope']['recommendation']['capacity']['tasks']['a'].update(invalid)
            rejected, = recovery.advice(copy, board)['cases']
            self.assertEqual(rejected['alternative_reason'], 'RECONCILE_EVIDENCE')
            self.assertEqual(rejected['alternatives'], [])
        row['alternatives'] = []
        self.assertEqual(recovery.advice(state, board)['cases'][0]['alternative_reason'], 'NO_OTHER_FIT')

    def test_missing_failed_receipt_takes_precedence_over_timeout(self):
        self.simulate_timeout()
        (self.root / 'receipts/a-1.json').unlink()
        recovery_plan = self.read()
        self.assertEqual(recovery_plan['integration_gate'], 'UNVERIFIED')
        case, = recovery_plan['cases']
        self.assertEqual((case['cause'], case['owner']), ('EVIDENCE_GAP', 'programme'))
        self.assertEqual(case['blocked'], ['c'])
        self.assertEqual(case['alternatives'], [])
        self.assertEqual(case['alternative_reason'], 'RECONCILE_EVIDENCE')

    def test_hidden_failure_distinguished_from_transport_and_bound_to_manager(self):
        self.team.routed_review('a', 'def count(text): return 0\n')
        self.team.routed_review('b', 'def minimum(target):\n    if type(target) is not int: raise ValueError\n    return target\n')
        decision = self.read()
        self.assertEqual(decision['integration_gate'], 'WITHHELD')
        self.assertEqual([case['task'] for case in decision['cases']], ['a', 'b'])
        for case in decision['cases']:
            self.assertEqual(case['cause'], 'IMPLEMENTATION_FAILED')
            self.assertEqual(case['blocked'], ['c'])
        for private in ('test_private', 'def minimum', 'ticket', 'Traceback', 'ValueError'):
            self.assertNotIn(private, json.dumps(decision))

    def test_invalid_type_error_in_hidden_check_is_a_candidate_failure(self):
        self.team.routed_review('b', ("def minimum(target):\n    if target is None: return 1/0\n"
                                     "    if type(target) is not int or target < 0: raise ValueError\n"
                                     "    return target\n"))
        decision = self.read()
        case, = decision['cases']
        self.assertEqual(case['cause'], 'IMPLEMENTATION_FAILED')
        self.assertNotIn('ZeroDivisionError', json.dumps(decision))
        self.assertNotIn('test_private', json.dumps(decision))

    def test_no_join_without_reconciled_components_and_final_checks(self):
        self.all_modules()
        self.assertEqual(self.read()['integration_gate'], 'READY')
        self.assertEqual(self.q.join('quality')['status'], 'PASS')
        complete = self.read()
        self.assertEqual(complete['integration_gate'], 'COMPLETE')
        self.assertEqual(complete['cases'], [])
        path = self.root / 'receipts/a-1.json'
        receipt = path.read_bytes()
        path.unlink()
        broken = self.read()
        self.assertEqual(broken['integration_gate'], 'UNVERIFIED')
        self.assertEqual(broken['retained'], ['b'])
        self.assertIn('INTEGRATION_EVIDENCE_GAP', [c['cause'] for c in broken['cases']])
        path.write_bytes(receipt)
        self.assertEqual(self.read(), complete)

    def test_failed_join_is_a_quality_case_and_keeps_components(self):
        self.all_modules("def count(text): return max(1, text.count('PASS'))\n")
        self.assertEqual(self.q.join('quality')['status'], 'FAIL')
        result = self.read()
        self.assertEqual(result['integration_gate'], 'FAILED')
        self.assertEqual(result['retained'], ['a', 'b', 'c'])
        failure, = result['cases']
        self.assertEqual((failure['owner'], failure['cause']), ('quality', 'INTEGRATION_FAILED'))
        self.assertNotIn('test_blank', json.dumps(result))
        damaged = self.q.snapshot()
        del damaged['integration']
        decision = self.read(damaged)
        self.assertEqual(decision['integration_gate'], 'UNVERIFIED')
        problem, = decision['cases']
        self.assertEqual(problem['cause'], 'INTEGRATION_EVIDENCE_GAP')
        self.assertEqual(problem['alternatives'], [])

    def test_expired_join_withholds_acceptance(self):
        state = self.q.snapshot()
        state.update(state='BLOCKED', joins=1)
        state['events'].append(dict(action='JOIN_EXPIRED', at=state['events'][0]['at']+900))
        result = self.read(state)
        self.assertEqual(result['integration_gate'], 'FAILED')
        self.assertEqual(result['cases'][-1]['cause'], 'INTEGRATION_EXPIRED')

    def test_profile_hold_proposes_restoration_before_pickup(self):
        state = self.q.snapshot()
        board = progress(self.root, state=state)['supervision']
        board['escalations'].append(dict(task='a', owner='programme', reason='PROFILE_UNAVAILABLE'))
        case, = recovery.advice(state, board)['cases']
        self.assertEqual(case['cause'], 'PROFILE_UNAVAILABLE')
        self.assertEqual(case['alternative_reason'], 'RESTORE_APPROVED_PROFILE')
        self.assertEqual(case['alternatives'], [])

    def test_cancelled_run_is_never_ready_or_complete(self):
        original = self.q.snapshot()
        stale = progress(self.root, state=original)['supervision']
        self.q.cancel()
        self.assertEqual(self.read()['integration_gate'], 'CANCELLED')
        with self.assertRaises(ValueError):
            recovery.advice(self.q.snapshot(), stale)

    def test_changed_project_withholds_ready_and_withdraws_complete(self):
        self.all_modules()
        path = self.team.project / 'design.json'
        saved = path.read_bytes()
        changed = dialogue.read(path)
        changed['goal'] += ' with a new output'
        path.write_text(json.dumps(changed))
        view = progress(self.root)
        self.assertFalse(view['join_ready'])
        self.assertEqual(view['supervision']['recovery']['integration_gate'],'UNVERIFIED')
        self.assertEqual(view['supervision']['recovery']['cases'][0]['cause'],'APPROVAL_EVIDENCE_GAP')
        with self.assertRaises(ValueError):
            self.q.join('quality')
        path.write_bytes(saved)
        self.assertEqual(self.read()['integration_gate'],'READY')
        self.assertEqual(self.q.join('quality')['status'],'PASS')
        for missing in ('turns/00000001.json','project.json'):
            p=self.root / missing
            original=p.read_bytes()
            p.unlink()
            summary=progress(self.root)
            self.assertFalse(summary['supervision']['approval_current'])
            self.assertEqual(summary['supervision']['recovery']['integration_gate'],'UNVERIFIED')
            self.assertEqual(summary['progress']['verified'],0)
            self.assertEqual(summary['programme']['teams']['chief']['verified'],0)
            p.write_bytes(original)
            self.assertEqual(self.read()['integration_gate'],'COMPLETE')

    def test_approval_loss_clears_dispatch_and_review_indicators(self):
        (self.root/'project.json').unlink()
        report=progress(self.root)
        self.assertEqual(report['supervision']['ready'],[])
        self.assertEqual(report['dispatchable'],[])
        self.assertFalse(report['join_ready'])

    def test_stale_open_board_cannot_drive_recovery(self):
        state=self.q.snapshot()
        before=progress(self.root,state=state)['supervision']
        self.team.routed_review('a')
        self.assertEqual(self.q.snapshot()['state'],state['state'])
        with self.assertRaises(ValueError):
            recovery.advice(self.q.snapshot(),before)

    def test_receipt_loss_reconciles_team_counts(self):
        self.all_modules()
        self.q.join('quality')
        (self.root/'receipts/a-1.json').unlink()
        report=progress(self.root)
        for team in (report['programme']['teams']['chief'],report['groups']['chief']):
            self.assertEqual(team['verified'],1)
            self.assertEqual(team['blockers'],['a','c'])

    def test_incomplete_failure_record_blocks_replan(self):
        self.simulate_timeout()
        self.team.routed_review('b')
        self.assertEqual(self.q.snapshot()['state'],'BLOCKED')
        for missing in ('outbox/a-1.json','receipts/a-1.json'):
            p=self.root/missing
            saved=p.read_bytes()
            p.unlink()
            report=progress(self.root)
            self.assertFalse(report['supervision']['replan_allowed'])
            self.assertFalse(report['programme']['replan_allowed'])
            alert=report['supervision']['escalations'][0]
            self.assertEqual((alert['owner'],alert['reason']),('programme','EVIDENCE_GAP'))
            event=report['programme']['escalations'][0]
            self.assertEqual((event['reason'],event['owner']),('EVIDENCE_GAP','programme'))
            with self.assertRaisesRegex(ValueError,'reconcile'):
                dialogue.replan(self.root,self.root.parent/'next')
            p.write_bytes(saved)
            self.assertTrue(progress(self.root)['supervision']['replan_allowed'])
