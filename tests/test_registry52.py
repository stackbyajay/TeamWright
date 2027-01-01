"""Synthetic protocol tests for the offline registry. No remote or local inference."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout, closing
import io
import json
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from aura import benchmark, coding, registry
from aura.engineering import digest
from tests import test_coding51 as code_fixture, test_transfer51 as transfer_fixture


class Registry(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / 'observations.sqlite'

    def _fixture(self, module, name):
        # Reuse the full reservation, model-metadata and provider simulation.
        case = getattr(module, name)()
        self.addCleanup(case.doCleanups)
        case.setUp()
        return case

    def _coding(self, blocked=False):
        case = self._fixture(code_fixture, 'Coding')
        if blocked:
            case.send.side_effect = [code_fixture.reply('{"answers":["X"]}')]
        with redirect_stdout(io.StringIO()):
            benchmark.run(case.folder, case.home, case.key, code_fixture.DATA)
        case.send.side_effect = AssertionError('unexpected inference')
        return case.folder

    def _transfer(self, changes=None):
        case = self._fixture(transfer_fixture, 'Transfer')
        for index, answer in (changes or {}).items():
            case.out[index] = answer
        case.trial()
        return case.folder

    def test_coding_independent_replay_preserves_errors_and_version(self):
        folder = self._coding()
        def grade(root, task, body):
            status = {'HumanEval/10': 'FAIL', 'MBPP/2': 'ERROR'}.get(task, 'PASS')
            return dict(status=status, reason='fixture')
        with patch.object(coding.exercises51, 'grade', side_effect=grade) as verifier:
            add = registry.ingest(self.db, 'coding', folder, code_fixture.DATA)
            self.assertEqual(add['status'], 'ADDED')
            replica = shutil.copytree(folder, self.root / 'replica')
            repeat = registry.ingest(self.db, 'coding', replica, code_fixture.DATA)
            self.assertEqual(repeat['status'], 'UNCHANGED')
            self.assertEqual(verifier.call_count, 44)
            with self.assertRaisesRegex(ValueError, 'saved score'):
                (replica / 'score.json').write_text('{"solved":25}')
                registry.ingest(self.db, 'coding', replica, code_fixture.DATA)
            (folder / '05.start').unlink()
            with self.assertRaises(ValueError):
                registry.ingest(self.db, 'coding', folder, code_fixture.DATA)
        record, = registry.report(self.db)['runs']
        observation, = record['observations']
        metrics = observation['overall']
        self.assertEqual((metrics['planned'], metrics['attempts'], metrics['completed']), (25, 25, 23))
        self.assertEqual((metrics['solved'], metrics['failed'], metrics['ungraded']), (20, 2, 3))
        self.assertEqual(metrics['completion_rate'], 23/25)
        self.assertEqual(metrics['verified_share'], 20/25)
        self.assertEqual(observation['suites']['MBPP']['ungraded'], 1)
        self.assertEqual(observation['suites']['HumanEval']['timed_out'], 0)
        self.assertIsNone(metrics['tokens_per_second'])
        self.assertIsNone(record['cost']['billed_usd'])
        self.assertEqual(observation['model'], code_fixture.MODEL)
        self.assertNotIn('127.0.0.1', json.dumps(record))
        self.assertNotIn('messages', json.dumps(record))

    def test_failed_induction_withholds_interpretation_and_grades(self):
        folder = self._coding(blocked=True)
        registry.ingest(self.db, 'coding', folder, code_fixture.DATA)
        obs, = registry.report(self.db)['runs'][0]['observations']
        self.assertEqual(obs['guidance'], 'HOLD')
        self.assertEqual(obs['overall']['blocked'], 25)
        for field in ('completion_rate', 'median_response_seconds', 'verified_share'):
            self.assertIsNone(obs['overall'][field])

    def test_negative_induction_duration_never_enters_history(self):
        folder = self._coding(blocked=True)
        proof = json.loads((folder / 'induction.json').read_text())
        receipt = json.loads((folder / 'receipt.json').read_text())
        for duration in (-137, True):
            proof['seconds'] = duration
            receipt['induction'] = digest(proof)
            (folder / 'induction.json').write_text(json.dumps(proof))
            (folder / 'receipt.json').write_text(json.dumps(receipt))
            with self.assertRaisesRegex(ValueError, 'induction duration'):
                registry.ingest(self.db, 'coding', folder, code_fixture.DATA)
            self.assertFalse(self.db.exists())

    def test_transfer_recall_pass_does_not_mask_application_failure(self):
        trial = self._transfer({2: transfer_fixture.REFERENCE[4], 4: '{"left":18,"right":54}'})
        registry.ingest(self.db, 'transfer', trial)
        record, = registry.report(self.db)['runs']
        source, target = record['observations']
        self.assertNotEqual(source['configuration'], target['configuration'])
        self.assertEqual(target['guidance'], 'HOLD')
        self.assertEqual(record['transfer']['status'], 'INCONCLUSIVE')
        self.assertEqual([s['outcome'] for s in target['steps']], ['FAIL', 'PASS', 'FAIL'])
        self.assertEqual(target['steps'][0]['observed'], 'PASS')
        self.assertEqual(target['steps'][0]['expected'], 'MISSING')
        self.assertIsNone(target['steps'][1]['generated'])
        self.assertEqual(target['steps'][2]['generated'], 22)

    def test_no_unobserved_recipient_or_partial_overwrite(self):
        trial = self._transfer({1: '{}'})
        registry.ingest(self.db, 'transfer', trial)
        result = registry.report(self.db)
        self.assertEqual(len(result['runs'][0]['observations']), 1)
        (trial / 'record.json').write_text('{}')
        with self.assertRaises((ValueError, KeyError)):
            registry.ingest(self.db, 'transfer', trial)
        self.assertEqual(registry.report(self.db), result)

    def test_concurrent_repeat_and_corrupt_database(self):
        trial = self._transfer()
        with ThreadPoolExecutor(max_workers=2) as executor:
            outcomes = executor.map(lambda _: registry.ingest(self.db, 'transfer', trial), range(2))
            self.assertEqual(sorted(row['status'] for row in outcomes), ['ADDED', 'UNCHANGED'])
        record, = registry.report(self.db)['runs']
        self.assertEqual(record['transfer']['status'], 'PASS')
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE registry_v1 SET payload='{}'")
        with self.assertRaises((KeyError, ValueError)):
            registry.report(self.db)
        with self.assertRaises(ValueError):
            registry.ingest(self.db, 'transfer', trial)

    def test_unrelated_store_and_curated_profile(self):
        trial = self._transfer()
        with self.assertRaisesRegex(ValueError, 'dedicated registry'):
            registry.ingest(trial / 'team.sqlite', 'transfer', trial)
        config = transfer_fixture.ONE
        model = transfer_fixture.metadata(config)
        for wrong in (dict(model, name='wrong'), dict(model, digest=''), dict(model, ollama=None)):
            with self.assertRaises(ValueError):
                registry._profile(config, wrong)
        with self.assertRaises(ValueError):
            registry._profile(dict(config, key_env='MY_TOKEN'), model)
        with self.assertRaises(sqlite3.OperationalError):
            registry.report(self.db)
        self.assertFalse(self.db.exists())
