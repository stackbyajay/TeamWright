"""Single-attempt tests use a private HTTP fixture and synthetic proposal receipts."""
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import patch

from aura import conversation, engineering_trial as trial, local_correction as repair
from aura import local_intake, review_store, runner_health
from aura.engineering import digest
from aura.manager import dump


GOAL = 'Show a warning when battery drops below 20%. Keep the call connected.'
SPEC = 'Use the status bar.'
FEEDBACK = 'The warning was missing.'
MODEL = trial.LARGE
IDENTITY = dict(model=MODEL, digest=trial.WEIGHTS[MODEL], size=100, ollama='fixture')
CODE = dict(python_source='def notify(): pass', unittest_source='def test_low(): assert False',
            readme_markdown='fixture')


def receipt(body, answer):
    return dict(sha256=review_store.sha(body), status='COMPLETED', reason='stop',
                dispatched=True, answer=answer, usage=dict(prompt=40, generated=10, cached=0))


class Repair(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch('pathlib.Path.home', return_value=root))
        self.home = root/'sample'
        view = conversation.begin(self.home, GOAL)
        conversation.reply(self.home, 'yes', turn=view['turn'])
        brief = conversation.confirmed(self.home)
        plan = dict(plan='fixture plan', verification='private diagnostic')
        original = dict(
            binding=dict(identity=IDENTITY, brief=digest(brief), contract=digest(SPEC)),
            stages=dict(plan=receipt(trial.request(brief,SPEC,model=MODEL), plan),
                        implementation=receipt(trial.request(brief,SPEC,plan,model=MODEL), CODE)))
        self.original = self.home/'proposal'/'record.json'
        dump(self.original, original)
        self.args = self.home, SPEC, FEEDBACK
        self.binding, self.body = repair.inspect(*self.args)
        self.pin = digest(self.binding)
        self.posts = []
        self.discovery = self.enterContext(patch.object(local_intake, 'discover', return_value=IDENTITY))
        self.meta = self.enterContext(patch.object(local_intake, '_metadata', return_value={'models': []}))

    def fixture(self):
        posts = self.posts

        class Chat(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                posts.append(self.rfile.read(int(self.headers['Content-Length'])))
                self.send_response(200)
                self.end_headers()
                frame = dict(model=MODEL, done=True, done_reason='stop', prompt_eval_count=80,
                             eval_count=15, message=dict(role='assistant',content=json.dumps(CODE)))
                self.wfile.write(json.dumps(frame).encode()+b'\n')
        host = ThreadingHTTPServer(('127.0.0.1',0),Chat)
        self.addCleanup(host.server_close)
        thread = Thread(target=host.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(host.shutdown)
        self.enterContext(patch.object(local_intake, 'PORT', host.server_port))

    def test_reviewed_terms_and_source_required(self):
        self.assertNotIn(b'private diagnostic', self.body)
        self.assertIn(CODE['python_source'].encode(), self.body)
        self.assertNotIn(CODE['unittest_source'].encode(), self.body)
        for args in [(self.home, SPEC, 'another failure'), (self.home, SPEC+'!', FEEDBACK)]:
            with self.assertRaises(ValueError):
                repair.correct(*args, self.pin)
        self.assertFalse((self.original.parent/'correction.intent').exists())
        self.meta.assert_not_called()

    def test_recover_after_timeout_without_spending_next_request(self):
        self.fixture()
        with runner_health.before_dispatch(IDENTITY) as finish:
            finish('TOTAL_DEADLINE')
        self.meta.side_effect = ValueError('runner unavailable')
        with self.assertRaisesRegex(ValueError, 'unavailable'):
            repair.correct(*self.args, self.pin)
        self.meta.side_effect = None
        with self.assertRaisesRegex(ValueError, 'No loaded model'):
            repair.correct(*self.args, self.pin)
        store = review_store.Store(self.original.parent/'correction')
        try:
            self.assertEqual(store.snapshot()['attempts'], {})
            self.assertEqual(store.read('correction')['status'], 'PENDING')
        finally:
            store.db.close()
        runner_health.confirm_cold_restart(IDENTITY)
        result = repair.correct(*self.args, self.pin)
        self.assertEqual(repair.submission(result, self.binding)['implementation'], CODE['python_source'])
        self.assertEqual(self.posts, [self.body])
        self.assertFalse((runner_health.state_dir()/'interrupted').exists())

    def test_interrupted_receipt_save_recovers_offline_once(self):
        self.fixture()
        prior = self.original.read_bytes()

        def save(path, value):
            if path.name == 'correction.json':
                raise OSError('simulated interruption')
            dump(path, value)

        with patch.object(repair, 'dump', save), self.assertRaises(OSError):
            repair.correct(*self.args, self.pin)
        self.discovery.side_effect = self.meta.side_effect = AssertionError('spent job probed a live server')
        result = repair.correct(*self.args, self.pin)
        self.assertEqual(result, repair.correct(*self.args, self.pin))
        self.assertEqual(self.posts, [self.body])
        self.assertEqual(self.original.read_bytes(), prior)
        bad = deepcopy(result)
        bad['response']['sha256'] = 'f'*64
        with self.assertRaises(ValueError):
            repair.submission(bad, self.binding)
        with self.assertRaises(ValueError):
            repair.correct(self.home, SPEC, 'changed', digest(repair.inspect(self.home,SPEC,'changed')[0]))

    def test_worker_started_but_unspent_rechecks_readiness(self):
        self.fixture()
        journal = self.original.parent/'correction'
        review_store.create(journal, {'correction': self.body}, local_intake.PORT)
        (self.original.parent/'correction.intent').write_text(self.binding['request'])
        store = review_store.Store(journal)
        self.addCleanup(store.db.close)
        with store.edit('correction') as (job, now):
            job.update(status='RUNNING', start=now, heartbeat=now, boot=store.boot, draft='')
        self.meta.side_effect = ValueError('runner unavailable')
        with self.assertRaisesRegex(ValueError, 'unavailable'):
            repair.correct(*self.args, self.pin)
        self.assertEqual(store.snapshot()['attempts'], {})
        self.assertFalse(self.posts)

    def test_open_stage_cannot_freeze_a_receipt(self):
        with patch.object(trial.durable, 'supervise'), self.assertRaisesRegex(ValueError, 'still open'):
            repair.correct(*self.args, self.pin)
        self.assertFalse((self.original.parent/'correction.json').exists())

    def test_model_change_holds_even_on_replay(self):
        self.fixture()
        self.discovery.side_effect = [IDENTITY, dict(IDENTITY, digest='f'*64)]
        for _ in range(2):
            with self.assertRaisesRegex(ValueError, 'Local model changed'):
                repair.correct(*self.args, self.pin)
        self.assertEqual(self.posts, [self.body])
        self.assertFalse((self.original.parent/'correction.json').exists())

    def test_changed_inputs_block_release(self):
        self.fixture()
        def changed(model):
            if self.posts:
                record = json.loads(self.original.read_text())
                record['stages']['implementation']['answer']['python_source'] += '\n'
                self.original.write_text(json.dumps(record))
            return IDENTITY
        self.discovery.side_effect = changed
        with self.assertRaisesRegex(ValueError, 'Changed approval inputs'):
            repair.correct(*self.args, self.pin)
        self.assertEqual(self.posts, [self.body])
        self.assertFalse((self.original.parent/'correction.json').exists())

    def test_concurrent_operator_blocked(self):
        with review_store.lease(self.original.parent, 'proposal') as held:
            self.assertTrue(held)
            with self.assertRaises(ValueError):
                repair.correct(*self.args, self.pin)
        self.meta.assert_not_called()
