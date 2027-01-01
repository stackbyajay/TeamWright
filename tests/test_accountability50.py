"""Durable history using independently checked local fixture runs."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import secrets
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import accountability as ledger, dialogue, manager, peer_review, routing, worker, workforce
from aura.engineering import digest
from aura.queue import Queue
from tests import test_supervision47 as fixtures


class Accountability(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.store = self.home/'workforce.sqlite'
        workforce.create(self.store)
        self.project_id = 'stats_'+secrets.token_hex(6)
        self.count = 0

    def start(self, model='offline', *, approved_fixture=True, require_peers=False):
        self.count += 1
        folder = self.home/str(self.count)
        f = fixtures.Supervision()
        f.root = folder/'run'
        f.project = shutil.copytree(fixtures.FIXTURES/'summary', folder/'project')
        path = f.project/'design.json'
        spec = dialogue.read(path)
        f.config = dict(kind='custom', model=model, adapter='tests.pool_adapter:offline')
        needs = {c['module']:['counting'] for c in spec['contracts']}
        spec['routing'] = dict(needs=needs, profiles={'primary':routing.describe(f.config,['counting'])},
                               records=[])
        spec['management'] = dict(project_id=self.project_id,roster={'primary':'core'})
        if require_peers:
            spec['review'] = dict(required=True, owners=['alice', 'bob'])
        path.write_text(json.dumps(spec))
        dialogue.begin(f.root,f.project)
        dialogue.respond(f.root,'yes',fixture=approved_fixture)
        f.q = Queue(f.root/'run.db')
        return f

    def capture(self, f):
        with workforce.connection(self.store,write=True) as db:
            return ledger.capture(db,f.root)

    def report(self, key=None):
        with workforce.connection(self.store) as db:
            return ledger.summary(db,key or self.project_id)

    def blocked(self):
        f = self.start()
        f.routed_review('a')
        manager.dispatch(f.root)
        f.routed_review('b', 'def minimum(target):\n    if type(target) is not int: raise ValueError\n    return target\n')
        self.assertEqual(f.q.snapshot()['state'],'BLOCKED')
        return f

    def peer_component(self, f, name, *, veto=False):
        manager.dispatch(f.root)
        snap = f.q.snapshot()
        module, = snap['plan']['jobs'][name]['files']
        answer = dict(ticket=snap['tasks'][name]['ticket'],
                      files={module: (f.project/'reference'/module).read_text()})
        with patch.object(worker.providers, 'propose', return_value=answer):
            worker.generate(f.q, snap, name, f.config, f.root/'proposals'/f'{name}-1.json', profile='primary')
        key = f.q.submit(name, answer, worker='provider-' + name)
        f.q.peer_review(name, 'alice', key, 'APPROVE', 'Reviewed the interface')
        if veto:
            f.q.peer_review(name, 'bob', key, 'REQUEST_CHANGES', 'Recheck invalid targets')
        else:
            f.q.peer_review(name, 'bob', key, 'APPROVE', 'Reviewed the edge cases')
            self.assertEqual(f.q.check(name, 'quality', key)['status'], 'PASS')

    def test_peer_component_veto_preserves_timing_and_blocked_dependency(self):
        f = self.start(require_peers=True)
        self.peer_component(f, 'a')
        self.peer_component(f, 'b', veto=True)
        report = ledger.retrospective.report(f.root)
        self.assertEqual(report['overall']['outcome'], 'FAILED')
        self.assertEqual(report['tasks']['b']['outcome'], 'FAILED')
        self.assertIsNotNone(report['tasks']['b']['actual_seconds'])
        self.assertEqual(report['tasks']['c']['blocked_by'], ['b'])
        row = self.capture(f)
        self.assertEqual((row['stage'], row['integration']), ('BLOCKED', 'NOT_TESTED'))
        self.assertEqual(row['assignments'][1]['review'], 'CHANGES_REQUESTED')
        self.assertEqual(row, self.capture(f))
        self.assertEqual(self.report()['records'], [row])

    def test_peer_integration_veto_records_a_closed_failure_without_running_join(self):
        f = self.start(require_peers=True)
        for name in 'abc':
            self.peer_component(f, name)
        key = peer_review.integration_handle(f.q.snapshot())
        f.q.peer_review(None, 'alice', key, 'REQUEST_CHANGES', 'Review the combined contract')
        row = self.capture(f)
        self.assertEqual((row['stage'], row['outcome']), ('BLOCKED', 'FAILED'))
        self.assertEqual(row['integration'], 'NOT_TESTED')
        self.assertEqual([t['review'] for t in row['assignments']], ['PASS'] * 3)
        self.assertEqual(self.report()['programme'][0]['integrated'], 0)
        self.assertEqual(row, self.capture(f))

    def test_successful_delivery_is_read_only_and_idempotent(self):
        f = self.start()
        for k in 'abc':
            manager.dispatch(f.root)
            f.routed_review(k)
        self.assertEqual(f.q.join('quality')['status'],'PASS')
        before = f.q.snapshot()
        first = self.capture(f)
        self.assertEqual(first,self.capture(f))
        self.assertEqual(before, f.q.snapshot())
        report = self.report()
        self.assertEqual(report['records'],[first])
        member, = report['members']['primary']
        self.assertEqual(member['attribution'],'PROVISIONAL')
        self.assertEqual(member['fingerprint'],digest(f.config))
        self.assertEqual(member['assigned_skills'],['counting'])
        self.assertEqual(member['mode'],'FIXTURE')
        self.assertEqual(member['verified'],3)
        self.assertEqual(member['review_pass_fraction'],1)
        self.assertEqual(member['timed_completions'],3)
        programme, = report['programme']
        self.assertEqual((programme['integrated'],programme['peak_reserved']),(1,1))
        self.assertTrue(0 <= programme['reservation_fraction'] <= 1)
        for hidden in ('Traceback','private_baseline','ticket','test_private','def count'):
            self.assertNotIn(hidden,json.dumps(report))

    def test_failed_and_dependency_blocked_are_different_populations(self):
        f = self.blocked()
        row = self.capture(f)
        self.assertEqual(row['integration'],'NOT_TESTED')
        self.assertEqual(row['assignments'][2]['blocked_by'],['b'])
        report = self.report()
        lead, = report['managers']['engineering']
        self.assertEqual((lead['verified'],lead['failed'],lead['blocked'],lead['planned']),(1,1,1,3))
        self.assertEqual(lead['reviewed'],2)
        self.assertEqual(lead['timed_completions'],1)
        self.assertEqual(lead['review_pass_fraction'],0.5)
        self.assertEqual(report['programme'][0]['timed_completions'],0)
        self.assertIsNone(report['programme'][0]['mean_absolute_range_error_seconds'])
        self.assertEqual(self.report('other')['members'],{})

    def test_different_model_never_inherits_history_group(self):
        for model in ('first','second','second'):
            f = self.start(model, approved_fixture=False)
            f.q.cancel()
            row = self.capture(f)
            self.assertEqual((row['source'],row['mode']),('operator','FIXTURE'))
        first, second = self.report()['members']['primary']
        self.assertEqual((first['cancelled'],second['cancelled']),(3,6))
        self.assertNotEqual(first['fingerprint'],second['fingerprint'])
        self.assertIsNone(second['review_pass_fraction'])

    def test_bad_approval_and_open_run_do_not_write(self):
        f = self.start()
        with self.assertRaisesRegex(ValueError,'closed'):
            self.capture(f)
        f.q.cancel()
        next((f.root/'turns').glob('*.json')).unlink()
        with self.assertRaises(ValueError):
            self.capture(f)
        self.assertEqual(self.report()['records'],[])

    def test_missing_receipt_cannot_rewrite_or_rescore_history(self):
        f = self.blocked()
        saved = self.capture(f)
        (f.root/'receipts/b-1.json').unlink()
        with self.assertRaises(ValueError):
            self.capture(f)
        self.assertEqual(self.report()['records'],[saved])

    def test_same_mission_with_different_events_conflicts(self):
        f=self.start()
        f.q.cancel()
        self.capture(f)
        with f.q.transaction() as (state, _):
            state['events'][-1]['at'] += 0.0001
        with self.assertRaises(ValueError):
            self.capture(f)
        self.assertEqual(len(self.report()['records']),1)

    def test_concurrent_capture_preserves_one_record_and_rejects_tampered_store(self):
        f = self.start()
        f.q.cancel()
        with ThreadPoolExecutor(max_workers=3) as pool:
            rows = list(pool.map(self.capture,[f]*3))
        self.assertEqual(len({r['id'] for r in rows}),1)
        self.assertEqual(len(self.report()['records']),1)
        with workforce.connection(self.store,write=True) as db:
            db.execute("UPDATE accountability SET body='{}'")
        with self.assertRaises(ValueError):
            self.report()

    def test_tail_truncation_cannot_silently_erase_a_run(self):
        f = self.start()
        f.q.cancel()
        self.capture(f)
        with workforce.connection(self.store,write=True) as db:
            db.execute("DELETE FROM accountability")
        with self.assertRaisesRegex(ValueError,'truncated'):
            self.report()

    def test_cross_organisation_and_mismatched_employee_binding_rejected(self):
        f=self.start()
        f.q.cancel()
        observed=ledger.retrospective.report(f.root)
        state=f.q.snapshot()
        group=state['plan']['scope']['recommendation']['management']
        with workforce.connection(self.store,write=True) as db:
            org=workforce.organisation(db)
            group['workforce']=dict(organisation='not-current',
                employees={'primary':dict(epoch=1,fingerprint=digest(f.config))})
            with (patch.object(ledger.retrospective,'_snapshot',return_value=state),
                  patch.object(ledger.retrospective,'report',return_value=observed)):
                with self.assertRaisesRegex(ValueError,'another organisation'):
                    ledger.capture(db,f.root)
                group['workforce']['organisation']=org
                with patch.object(workforce,'binding',return_value=dict(fingerprint='changed')):
                    with self.assertRaisesRegex(ValueError,'employee history'):
                        ledger.capture(db,f.root)
        self.assertEqual(self.report()['records'],[])

    def test_historical_assignment_resolves_original_epoch_after_model_change(self):
        # Isolate the ledger lookup from the independent onboarding checks.
        f=self.start()
        f.q.cancel()
        observed=ledger.retrospective.report(f.root)
        state=f.q.snapshot()
        group=state['plan']['scope']['recommendation']['management']
        with workforce.connection(self.store,write=True) as db:
            old=workforce.enrol(db,self.project_id,'primary',routing.describe(f.config,['counting']))
            replacement=routing.describe(dict(f.config,model='replacement'),['counting'])
            workforce.enrol(db,self.project_id,'primary',replacement,previous=old['id'])
            group['workforce']=dict(organisation=workforce.organisation(db),
                employees={'primary':dict(id=old['id'],epoch=old['epoch'],fingerprint=old['fingerprint'])})
            with (patch.object(ledger.retrospective,'_snapshot',return_value=state),
                  patch.object(ledger.retrospective,'report',return_value=observed)):
                ledger.capture(db,f.root)
        row,=self.report()['members']['primary']
        self.assertEqual((row['attribution'],row['model'],row['epoch']),('BOUND','offline',1))
        self.assertEqual(row['fingerprint'],old['fingerprint'])

    def test_range_error_uses_nearest_boundary_and_excludes_incomplete_work(self):
        for seconds, status, error in [(29.5,'EARLY',30.5),(90,'ON_TIME',0),(120,'ON_TIME',0),
                                       (130,'LATE',10),(90,'FAILED',None),(None,'BLOCKED',None)]:
            row = ledger._timing(dict(estimate_minutes=[1,2],actual_seconds=seconds,outcome=status))
            self.assertEqual(row['absolute_range_error_seconds'],error)

    def test_cli_records_survive_reopen(self):
        f=self.start()
        f.q.cancel()
        parser=ArgumentParser()
        ledger.add_cli(parser.add_subparsers(required=True))
        def run(operation,value):
            args=parser.parse_args(['accountability',operation,str(self.store),str(value)])
            return args.handler(args)
        row=run('capture',f.root)
        self.assertEqual(run('show',self.project_id)['records'],[row])
