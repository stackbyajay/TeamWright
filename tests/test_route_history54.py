"""Exercise compact history with simulated benchmark imports and malformed records."""
from contextlib import closing, redirect_stderr, redirect_stdout
import io
import json
import sqlite3
from unittest import TestCase
from unittest.mock import patch

from aura import registry, route_history as routes
from aura.engineering import digest
from tests import test_model_advice53 as fixtures


class History(TestCase):
    def setUp(self):
        self.fixture = fixtures.ModelAdvice()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.db = self.fixture.db

    def test_cli_projects_exact_identities_without_model_access(self):
        run = self.fixture.load_coding()
        self.fixture.load_transfer({4: '{"left":18,"right":54}'})
        original = self.db.read_bytes()
        output = io.StringIO()
        with patch('socket.socket', side_effect=AssertionError('offline only')), \
                patch.object(registry.providers, '_request') as send, redirect_stdout(output):
            routes.main([str(self.db)])
            send.assert_not_called()
        rows = json.loads(output.getvalue())
        self.assertIsNone(routes.validate(rows))
        self.assertEqual(rows, routes.history(self.db))
        self.assertEqual(self.db.read_bytes(), original)
        self.assertNotIn('127.0.0.1', output.getvalue())
        self.assertEqual(len(rows), 3)
        kinds = {r['task']: r for r in rows}
        coding, = run['observations']
        self.assertEqual(kinds['python-functions'],
                         dict(model=coding['model']['name'], provider='ollama',
                              profile=coding['profile'], configuration=coding['configuration'],
                              verdict='SUPERVISED_TRIAL_ONLY', record=run['record'],
                              task='python-functions', solved=22, planned=25))
        source, recipient = kinds['handoff-source'], kinds['handoff-recipient']
        self.assertEqual(source['record'], recipient['record'])
        self.assertEqual((source['solved'], recipient['solved']), (1, 0))
        self.assertEqual(recipient['verdict'], 'HOLD')
        self.assertNotEqual(source['configuration'], recipient['configuration'])

    def test_new_success_does_not_discard_a_hold(self):
        self.fixture.load_coding(blocked=True)
        self.fixture.load_coding()
        rows = routes.history(self.db)
        self.assertEqual([r['record'] for r in rows], sorted(r['record'] for r in rows))
        self.assertEqual([(r['solved'], r['verdict']) for r in sorted(rows, key=lambda r: r['solved'])],
                         [(0, 'HOLD'), (22, 'SUPERVISED_TRIAL_ONLY')])

    def test_bad_source_does_not_create_a_recipient(self):
        self.fixture.load_transfer({1: '{}'})
        row, = routes.history(self.db)
        self.assertEqual((row['task'], row['verdict'], row['solved'], row['planned']),
                         ('handoff-source', 'HOLD', 0, 1))

    def test_duplicate_records_and_conflicting_identities(self):
        self.fixture.load_transfer()
        source, recipient = sorted(routes.history(self.db), key=lambda r: r['task'], reverse=True)
        self.assertIsNone(routes.validate([recipient, source]))
        for row in [source, dict(source, configuration=digest('changed')),
                    dict(recipient, configuration=source['configuration']),
                    dict(recipient, profile=source['profile']),
                    dict(recipient, task='python-functions', planned=25),
                    dict(recipient, model=source['model'])]:
            with self.assertRaises(ValueError):
                routes.validate([source, row])
        with self.assertRaises(ValueError):
            routes.validate([recipient, dict(source, verdict='HOLD', solved=0)])

    def test_invalid_scores_and_unrecognised_authority(self):
        self.assertIsNone(routes.validate([]))
        self.fixture.load_coding()
        base, = routes.history(self.db)
        for edits in (dict(solved=False), dict(solved=0), dict(solved=99), dict(solved=-1),
                      dict(planned=25.0), dict(planned=0), dict(planned=23),
                      dict(model='local-cloud'), dict(task='manager'), dict(profile='x'),
                      dict(configuration=''), dict(provider='hosted'), dict(verdict='QUALIFIED'),
                      dict(dispatch=True), dict(record=None)):
            with self.subTest(fields=edits),self.assertRaises(ValueError):
                routes.validate([dict(base, **edits)])
        for invalid in ([{}], [None], None, '[]', {}, (base,)):
            with self.assertRaises(ValueError):
                routes.validate(invalid)

    def test_consistent_seal_does_not_override_evidence_checks(self):
        run = self.fixture.load_coding()
        run['observations'][0]['overall']['graded'] = 0
        registry._save(self.db, dict(run, record=digest('changed')))
        with self.assertRaisesRegex(ValueError, 'inconsistent coding'):
            routes.history(self.db)

    def test_distinct_binary_and_configuration_with_the_same_model_tag(self):
        run = self.fixture.load_coding()
        obs = run['observations'][0]
        obs['model']['digest'] = digest('another model binary')
        obs['configuration'] = digest('another config')
        registry._save(self.db, dict(run, record=digest('another trial')))
        a, b = routes.history(self.db)
        self.assertEqual(a['profile'], b['profile'])
        self.assertNotEqual(a['configuration'], b['configuration'])
        obs['model']['digest'] = digest('conflicting binary')
        registry._save(self.db, dict(run, record=digest('conflict')))
        with self.assertRaisesRegex(ValueError, 'conflicting archived'):
            routes.history(self.db)

    def test_changed_transfer_summary_cannot_support_a_trial(self):
        self.fixture.load_transfer()
        run, = registry.report(self.db)['runs']
        for i, edit in enumerate([dict(requests=1), dict(requests=5.0),
                                  dict(applied_points=0), dict(application='FAIL')]):
            target = self.db.with_name(f'bad{i}.sqlite')
            registry._save(target, dict(run, transfer=dict(run['transfer'], **edit)))
            with self.subTest(edit=edit), self.assertRaisesRegex(ValueError, 'transfer summary'):
                routes.history(target)

    def test_a_renamed_binary_cannot_prove_a_model_change(self):
        self.fixture.load_transfer()
        run, = registry.report(self.db)['runs']
        source, recipient = run['observations']
        recipient['model']['digest'] = source['model']['digest']
        registry._save(self.db, dict(run, record=digest('same model')))
        with self.assertRaisesRegex(ValueError, 'distinct model binaries'):
            routes.history(self.db)

    def test_unavailable_or_changed_registry_never_returns_an_empty_history(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
            routes.main([str(self.db)])
        self.assertEqual(exc.exception.code, 2)
        self.assertFalse(self.db.exists())
        self.fixture.load_transfer()
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE registry_v1 SET seal='wrong'")
        with self.assertRaises(ValueError):
            routes.history(self.db)
