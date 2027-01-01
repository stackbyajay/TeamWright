"""Exercise parallel workers without contacting providers or executing proposals."""
from concurrent.futures import ThreadPoolExecutor
import json
import multiprocessing
import os
import subprocess
import sys
from pathlib import Path
import shutil
import tempfile
import time
import unittest
from unittest.mock import patch

from aura import dialogue, worker
from aura.progress import progress
from aura.engineering import ROOT
from aura.pool import run_wave
from aura.queue import Queue


PROJECT = Path(__file__).parent / 'fixtures/summary'
OFFLINE = dict(kind='custom', model='offline-test', timeout=10,
               adapter='tests.pool_adapter:offline')


class Pool(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, AURA_TEST_POOL_DIR=str(self.folder)))
        self.run_dir = self.folder / 'run'
        self.queue = Queue(self.run_dir / 'run.db')

    def start(self, project=PROJECT, cap=None, fixture=True):
        dialogue.begin(self.run_dir, project, cap)
        dialogue.respond(self.run_dir, 'yes', fixture=fixture)

    def test_concurrent_wave_and_duplicate_coordinator(self):
        self.start()
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _: run_wave(self.run_dir, OFFLINE), range(2)))
        self.assertEqual(sum(len(r) for r in results), 2, 'a losing coordinator must not claim a result')
        for name in ('a', 'b'):
            self.assertEqual(sum(r.get(name) == 'AWAITING_INSPECTION' for r in results), 1)
        spans = [tuple(map(int, p.read_text().split())) for p in self.folder.glob('*.py')]
        self.assertEqual(len(spans), 2)
        self.assertNotEqual(spans[0][0], spans[1][0])
        self.assertLess(max(t[1] for t in spans), min(t[2] for t in spans))
        self.assertEqual(run_wave(self.run_dir, OFFLINE), {})
        state = self.queue.snapshot()
        self.assertEqual([t['state'] for t in state['tasks'].values()],
                         ['BUILDING', 'BUILDING', 'QUEUED'])
        self.assertEqual(sum(e['action'] == 'PICKUP' for e in state['events']), 2)
        self.assertEqual(state['joins'], 0)

    def test_lose_race_to_an_already_failed_pickup(self):
        self.start()
        # Pause the first child until a rival has spent and closed ticket A.
        process = multiprocessing.get_context('spawn').Process
        launch = process.start
        def rival(child):
            if not (self.folder / 'build_log.py').exists():
                with self.assertRaisesRegex(ValueError, 'custom adapter failed'):
                    worker.generate(self.queue, self.queue.snapshot(), 'a', dict(OFFLINE, model='reject'),
                                    self.run_dir / 'proposals/a-1.json')
                self.assertEqual(self.queue.snapshot()['tasks']['a']['state'], 'BLOCKED')
            launch(child)
        with patch.object(process, 'start', rival):
            result = run_wave(self.run_dir, dict(OFFLINE, model='valid'))
        self.assertEqual(result, {'b': 'AWAITING_INSPECTION'})
        self.assertEqual(progress(self.run_dir)['tasks']['a']['failure'], 'REQUEST_FAILED')

    def test_manual_pickup_cannot_impersonate_another_provider(self):
        self.start()
        task = self.queue.snapshot()['tasks']['b']
        for label in ('provider-a', 'Provider-A', 'PROVIDER-C'):
            with self.assertRaisesRegex(ValueError, 'reserved provider'):
                self.queue.pickup('b', task['builder'], task['ticket'], label)
        self.queue.pickup('b', task['builder'], task['ticket'], 'engineer-b')
        self.assertEqual(run_wave(self.run_dir, dict(OFFLINE, model='valid')),
                         {'a': 'AWAITING_INSPECTION'})

    def slow_sibling(self, action):
        self.start()
        with ThreadPoolExecutor(1) as pool:
            job = pool.submit(run_wave, self.run_dir, dict(OFFLINE, model='await_sibling'))
            try:
                end = time.monotonic() + 8
                while not (self.run_dir / 'receipts/b-1.json').exists():
                    self.assertLess(time.monotonic(), end)
                    time.sleep(.01)
                action(dialogue.read(self.run_dir / 'proposals/b-1.json'))
            finally:
                (self.folder / 'submitted').touch()
            result = job.result()
            self.assertEqual(result['a'], 'AWAITING_INSPECTION')
            return result['b']

    def test_submitted_sibling_during_wave_is_not_stale(self):
        def submit(reply):
            self.queue.submit('b', reply, worker='provider-b')
        self.assertEqual(self.slow_sibling(submit), 'SUBMITTED')

    def test_rejected_sibling_is_a_real_blocker(self):
        def review(reply):
            handle = self.queue.submit('b', reply, worker='provider-b')
            self.queue.request_changes('b', 'quality', handle, 'wrong implementation')
        self.assertEqual(self.slow_sibling(review), 'BLOCKED')
        self.assertEqual(progress(self.run_dir)['tasks']['b']['stage'], 'BLOCKED')

    def test_damaged_packet_cannot_support_inspection_or_submission(self):
        def damage(reply):
            path = self.run_dir / 'outbox/b-1.json'
            path.write_text(json.dumps(dialogue.read(path)))
        self.assertEqual(self.slow_sibling(damage), 'INVALID_ARTIFACTS')
        self.assertEqual(progress(self.run_dir)['issues'], ['b'])
        with self.assertRaisesRegex(ValueError, 'provider proposal'):
            self.queue.submit('b', dialogue.read(self.run_dir / 'proposals/b-1.json'), worker='provider-b')

    def test_changed_outbox_skips_only_the_unusable_worker(self):
        self.start()
        path = self.run_dir / 'outbox/a-1.json'
        path.write_text(json.dumps(dialogue.read(path)))
        self.assertEqual(run_wave(self.run_dir, dict(OFFLINE, model='valid')),
                         {'b': 'AWAITING_INSPECTION'})
        self.assertNotIn('worker', self.queue.snapshot()['tasks']['a'])
        self.assertFalse((self.folder / 'build_log.py').exists())

    def test_worker_exit_consumes_pickup_without_repeating_on_resume(self):
        self.start()
        result = run_wave(self.run_dir, dict(OFFLINE, model='crash'))
        self.assertEqual(result, {'a': 'INTERRUPTED', 'b': 'AWAITING_INSPECTION'})
        self.assertEqual(run_wave(self.run_dir, OFFLINE), {})
        self.assertEqual(self.queue.snapshot()['tasks']['a']['worker'], 'provider-a')

    def test_custom_worker_deadline_is_a_timeout_and_consumes_one_pickup(self):
        self.start()
        result = run_wave(self.run_dir, dict(OFFLINE, model='slow', timeout=0.5))
        self.assertEqual(result, {'a': 'TIMEOUT', 'b': 'AWAITING_INSPECTION'})
        # Prove that the adapter itself ran. A timeout on import must fail this test.
        self.assertEqual(len((self.folder / 'build_log.py').read_text().split()), 2)
        self.assertEqual(dialogue.read(self.run_dir / 'receipts/a-1.json')['status'], 'TIMEOUT')
        self.assertFalse((self.run_dir / 'proposals/a-1.json').exists())
        self.assertEqual(run_wave(self.run_dir, OFFLINE), {})
        self.assertEqual(sum(e['action'] == 'PICKUP' for e in self.queue.snapshot()['events']), 2)

    def test_late_return_cannot_override_the_deadline(self):
        self.start()
        result = run_wave(self.run_dir, dict(OFFLINE, model='late', timeout=.5))
        self.assertEqual(result, {'a': 'TIMEOUT', 'b': 'AWAITING_INSPECTION'})
        # Prove that the adapter itself ran. A timeout on import must fail this test.
        self.assertEqual(len((self.folder / 'build_log.py').read_text().split()), 3)
        self.assertTrue((self.folder / 'deadline-caught').exists())
        self.assertFalse((self.run_dir / 'proposals/a-1.json').exists())
        self.assertEqual(dialogue.read(self.run_dir / 'receipts/a-1.json')['status'], 'TIMEOUT')
        self.assertEqual(self.queue.snapshot()['tasks']['a']['state'], 'BLOCKED')
        self.assertEqual(run_wave(self.run_dir, OFFLINE), {})

    def test_adapter_output_is_separate_from_cli_result(self):
        self.start()
        config = self.folder / 'settings.toml'
        config.write_text('[profiles.qa]\nkind="custom"\nmodel="noisy"\nadapter="tests.pool_adapter:offline"\n')
        result = subprocess.run([sys.executable, '-B', '-m', 'aura', 'parallel', self.run_dir,
                                 '--profile', 'qa', '--config', config], cwd=ROOT,
                                capture_output=True, text=True, timeout=30, check=True)
        self.assertNotIn('adapter-log', result.stderr)
        self.assertEqual(json.loads(result.stdout)['inspections'], ['a', 'b'])

    def test_failed_request_does_not_discard_sibling(self):
        self.start()
        result = run_wave(self.run_dir, dict(OFFLINE, model='reject'))
        self.assertEqual(result, {'a': 'REQUEST_FAILED', 'b': 'AWAITING_INSPECTION'})
        self.assertEqual(run_wave(self.run_dir, OFFLINE), {})
        self.assertEqual(self.queue.snapshot()['tasks']['a']['state'], 'BLOCKED')

    def test_cap_respected_and_invalid_source_reported(self):
        self.start(cap=1)
        result = run_wave(self.run_dir, dict(OFFLINE, model='invalid'))
        self.assertEqual(result, {'a': 'INVALID_PROPOSAL'})
        self.assertEqual(self.queue.snapshot()['tasks']['b']['state'], 'QUEUED')
        self.assertEqual(run_wave(self.run_dir, dict(OFFLINE, model='valid')),
                         {'b': 'AWAITING_INSPECTION'})
        self.assertEqual(self.queue.snapshot()['tasks']['c']['attempt'], 0)

    def test_unapproved_or_undesignated_runs_refused(self):
        dialogue.begin(self.run_dir, ROOT / 'examples/pcm')
        with self.assertRaises(ValueError):
            run_wave(self.run_dir, OFFLINE)
        dialogue.respond(self.run_dir, 'yes', fixture=True)
        with self.assertRaisesRegex(ValueError, 'single-attempt design'):
            run_wave(self.run_dir, OFFLINE)

    def test_profile_and_approval_checked_before_pickup(self):
        self.start()
        before = self.queue.snapshot()
        for config in ({}, dict(OFFLINE, key_env='TEST_UNUSED_KEY'),
                       dict(kind='ollama', model='stub')):
            with self.assertRaises(ValueError):
                run_wave(self.run_dir, config)
        (self.run_dir / 'turns' / '00000001.json').write_text('{}')
        with self.assertRaisesRegex(ValueError, 'history'):
            run_wave(self.run_dir, OFFLINE)
        self.assertEqual(self.queue.snapshot(), before)

    def test_missing_key_before_dispatch(self):
        self.start(fixture=False)
        before = self.queue.snapshot()
        with patch.dict(os.environ, AURA_TEST_POOL_KEY=''):
            with self.assertRaisesRegex(ValueError, 'environment variable'):
                run_wave(self.run_dir, dict(OFFLINE, key_env='AURA_TEST_POOL_KEY'))
        self.assertEqual(self.queue.snapshot(), before)

    def test_changed_project_and_lost_identity_refused(self):
        project = shutil.copytree(PROJECT, self.folder / 'project')
        self.start(project)
        (project / 'brief_build_log.md').write_text('new requirement')
        with self.assertRaises(ValueError):
            run_wave(self.run_dir, OFFLINE)
        self.assertFalse(any(e['action']=='PICKUP' for e in self.queue.snapshot()['events']))
        (self.run_dir / 'run.identity.json').unlink()
        with self.assertRaisesRegex(ValueError, 'identity'):
            run_wave(self.run_dir, OFFLINE)
