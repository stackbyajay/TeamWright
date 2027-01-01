"""Offline registry advice. Provider replies in fixture imports are simulated."""
from contextlib import closing, redirect_stderr, redirect_stdout
import io
import json
import sqlite3
from unittest import TestCase
from unittest.mock import patch

from aura import coding, model_advice, registry
from aura.engineering import digest
from tests import test_registry52 as fixtures


class ModelAdvice(TestCase):
    def setUp(self):
        self.fixture = fixtures.Registry()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.db = self.fixture.db

    def load_coding(self, blocked=False):
        folder = self.fixture._coding(blocked=blocked)
        with patch.object(coding.exercises51, 'grade', return_value=dict(status='PASS', reason='test')):
            registry.ingest(self.db, 'coding', folder, fixtures.code_fixture.DATA)
        return registry.report(self.db)['runs'][0]

    def load_transfer(self, changes=None):
        registry.ingest(self.db, 'transfer', self.fixture._transfer(changes))

    def test_cli_mixed_coding_read_only(self):
        run = self.load_coding()
        before = self.db.read_bytes()
        output = io.StringIO()
        with patch('sys.argv', ['model_advice', str(self.db), 'python-functions']), \
                redirect_stdout(output), patch.object(registry.providers, '_request') as send:
            model_advice.main()
            send.assert_not_called()
        result = json.loads(output.getvalue())
        self.assertEqual(result, model_advice.advise(self.db, 'python-functions'))
        self.assertEqual(self.db.read_bytes(), before)
        self.assertEqual(result['authority'], 'ADVISORY_ONLY')
        self.assertEqual(result['decision'], 'SUPERVISED_TRIAL_ONLY')
        candidate, = result['candidates']
        observation, = candidate['evidence']
        self.assertEqual(observation['record'], run['record'])
        expected = dict(solved=22, failed=1, ungraded=2, blocked=0, planned=25)
        self.assertEqual({k: observation['counts'][k] for k in expected}, expected)
        self.assertNotIn('127.0.0.1', output.getvalue())

    def test_ungraded_and_contradictory_runs_stay_held(self):
        run = self.load_coding(blocked=True)
        result = model_advice.advise(self.db, 'python-functions')
        self.assertEqual(result['decision'], 'HOLD')
        self.assertEqual(result['held'][0]['evidence'][0]['counts']['ungraded'], 25)
        # A later import may be older. A success cannot erase an earlier HOLD.
        self.load_coding()
        result = model_advice.advise(self.db, 'python-functions')
        self.assertEqual(result['candidates'], [])
        held, = result['held']
        self.assertEqual(len(held['evidence']), 2)
        self.assertIn(run['record'], [row['record'] for row in held['evidence']])

    def test_zero_solutions_even_with_positive_label(self):
        run = self.load_coding()
        obs = run['observations'][0]
        for current in (obs['overall'], *obs['suites'].values()):
            current.update(solved=0, failed=current['graded'])
        registry._save(self.db, dict(run, record=digest('failed')))
        self.assertEqual(model_advice.advise(self.db, 'python-functions')['decision'], 'HOLD')

    def test_inconsistent_solved_counts_do_not_promote(self):
        run = self.load_coding()
        run['observations'][0]['overall'].update(graded=0, completed=0, attempts=0)
        registry._save(self.db, dict(run, record=digest('inconsistent')))
        with self.assertRaisesRegex(ValueError, 'inconsistent coding counts'):
            model_advice.advise(self.db, 'python-functions')

    def test_timeout_mislabeled_as_success_does_not_promote(self):
        self.load_transfer()
        run = registry.report(self.db)['runs'][0]
        run['observations'][1]['steps'][0].update(response='TIMEOUT', observed='UNVERIFIED')
        registry._save(self.db, dict(run, record=digest('timeout')))
        with self.assertRaisesRegex(ValueError, 'inconsistent transfer result'):
            model_advice.advise(self.db, 'handoff-recipient')

    def test_distinct_configurations_with_same_name_are_unranked(self):
        run = self.load_coding()
        obs = run['observations'][0]
        obs.update(configuration=digest('other'), profile=digest('threads'), threads=4)
        registry._save(self.db, dict(run, record=digest('second')))
        result = model_advice.advise(self.db, 'python-functions')
        self.assertEqual(len(result['candidates']), 2)
        self.assertTrue(all(len(c['evidence']) == 1 for c in result['candidates']))
        self.assertNotIn('winner', result)
        obs.update(threads=8)
        registry._save(self.db, dict(run, record=digest('third')))
        with self.assertRaisesRegex(ValueError, 'conflicting'):
            model_advice.advise(self.db, 'python-functions')

    def test_control_and_application_failures_never_promote_recipient(self):
        self.load_transfer({2: fixtures.transfer_fixture.REFERENCE[4], 4: '{"left":18,"right":54}'})
        source = model_advice.advise(self.db, 'handoff-source')
        self.assertEqual(source['decision'], 'SUPERVISED_TRIAL_ONLY')
        recipient = model_advice.advise(self.db, 'handoff-recipient')
        self.assertEqual(recipient['decision'], 'HOLD')
        held, = recipient['held']
        self.assertNotEqual(held['configuration'], source['candidates'][0]['configuration'])
        row, = held['evidence']
        self.assertEqual(row['checks'], {'control': 'FAIL', 'new-induction': 'PASS', 'apply': 'FAIL'})
        self.assertEqual(row['transfer_status'], 'INCONCLUSIVE')

    def test_no_recall_or_application_and_no_recipient(self):
        self.load_transfer({1: '{}'})
        self.assertEqual(model_advice.advise(self.db, 'handoff-source')['decision'], 'HOLD')
        self.assertEqual(model_advice.advise(self.db, 'handoff-recipient')['decision'], 'NEEDS_EVIDENCE')
        self.load_transfer({3: '{"answers":["12","27"]}'})
        result = model_advice.advise(self.db, 'handoff-recipient')
        self.assertEqual(result['decision'], 'HOLD')
        self.assertEqual(result['held'][0]['evidence'][0]['checks']['apply'], 'NOT_TESTED')

    def test_success_is_scoped_to_role_and_exact_class(self):
        self.load_transfer()
        self.assertEqual(model_advice.advise(self.db, 'handoff-recipient')['decision'],
                         'SUPERVISED_TRIAL_ONLY')
        for task in ('python-functions', 'python-functions-complex', 'manager', 'handoff'):
            result = model_advice.advise(self.db, task)
            self.assertEqual(result['decision'], 'NEEDS_EVIDENCE')
            self.assertEqual(result['candidates'], [])
        with self.assertRaises(ValueError):
            model_advice.advise(self.db, ' ')

    def test_missing_and_changed_registry_fail_closed(self):
        with self.assertRaises(sqlite3.OperationalError):
            model_advice.advise(self.db, 'python-functions')
        self.assertFalse(self.db.exists())
        self.load_transfer()
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE registry_v1 SET seal='changed'")
        with patch('sys.argv', ['model_advice', str(self.db), 'handoff-source']), \
                redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
            model_advice.main()
        self.assertEqual(exc.exception.code, 2)
