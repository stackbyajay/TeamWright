"""Separate the local reader, customer answers and permission to start."""
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import patch

from aura import conversation as lead, local_intake as intake, ollama_stream, review_store
from aura.__main__ import main
from aura.engineering import digest

MODEL = 'fixture:1'
INFO = dict(model=MODEL, digest='a'*64, size=42, ollama='fixture')
ASK = 'Show a red dot when mail arrives. Keep the sound off.'
FULL = ASK + ' For example, one new message should show a dot.'


def record(message, **fields):
    answer = dict(goal='', when='', preserve='', example='', unclear=[])
    answer.update(fields)
    sha = review_store.sha(intake.request(MODEL, message))
    plan = digest(dict(identity=INFO, requests={'request':sha}))
    row = dict(sha256=sha, dispatched=True, status='COMPLETED', reason='stop',
               answer=answer, usage=dict(prompt=18, generated=20, cached=0))
    return dict(identity=INFO, results={'request':row}, plan=plan, attempts=1, status='FINISHED')


class LocalLead(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))/'discussion'

    def begin(self, text, **answers):
        return lead.begin_recorded(self.home, text, record(text, **answers), 'request')

    def test_local_model_is_opt_in(self):
        with patch.object(intake, 'collect', side_effect=AssertionError):
            self.assertEqual(lead.begin(self.home, ASK)['status'], 'NEEDS_INPUT')
            with self.assertRaises(ValueError):
                lead.begin(self.home, exercise='unused', ollama=MODEL)

    def test_missing_example_and_stale_confirmation(self):
        view = self.begin(ASK, example=ASK)
        self.assertEqual(list(view['questions']), ['example'])
        with self.assertRaises(ValueError):
            lead.reply(self.home, 'yes', turn=1)
        view = lead.reply(self.home, 'If one message arrives I should see a dot.', turn=1)
        self.assertEqual(view['status'], 'AWAITING_CONFIRMATION')
        self.assertEqual(view['source']['digest'], INFO['digest'])
        with self.assertRaises(ValueError):
            lead.reply(self.home, 'yes', turn=1)
        self.assertFalse((self.home/'work.json').exists())
        lead.reply(self.home, 'yes', turn=2)
        self.assertEqual(lead.confirmed(self.home)['approved_turn'], 2)
        with self.assertRaises(ValueError):
            lead.reply(self.home, 'yes', turn=2)

    def test_repeated_quote_cannot_fill_every_field(self):
        text = 'The app should flash'
        view = self.begin(text, **dict.fromkeys(intake.SLOTS, text))
        self.assertEqual(list(view['questions']), ['when', 'preserve', 'example'])

    def test_invalid_quote_and_invented_details(self):
        view = self.begin(FULL, when='unknown', preserve='Keep the car locked')
        self.assertEqual(list(view['questions']), ['when'])
        self.assertEqual(view['facts']['preserve'], 'Keep the sound off.')
        self.assertNotIn('car locked', view['restatement'])

    def test_uncertainty_cannot_be_auto_approved(self):
        view = self.begin(FULL, unclear=['example'])
        self.assertIn('example', view['questions'])
        self.assertEqual(lead.reply(self.home, 'pause', turn=1)['status'], 'PAUSED')
        with self.assertRaises(ValueError):
            lead.reply(self.home, 'go ahead', turn=2)

    def test_single_sentence_conflict_replaced(self):
        text = ('Launch the helper. One person says only when I log in, but another says '
                'only when I open a file. Keep the window size. For example, file 9 should open.')
        view = self.begin(text, goal='Launch the helper', when='when I log in')
        self.assertIn('log in', view['prompt'])
        self.assertIn('open a file', view['prompt'])
        self.assertNotIn('log in', view['restatement'])
        view = lead.reply(self.home, 'Only when I open a file.', turn=1)
        self.assertEqual(view['status'], 'AWAITING_CONFIRMATION')
        self.assertNotIn('log in', view['restatement'])
        self.assertIn('open a file', view['restatement'])

    def test_conflicting_offsets_in_same_request(self):
        view = self.begin('Send one alert 15 minutes before boarding or 5 minutes before boarding. '
                          'Keep text messages off. For example, flight 6 should show one alert.')
        self.assertEqual(list(view['questions']), ['when'])
        self.assertIn('15 minutes', view['prompt'])
        view = lead.reply(self.home, '5 minutes before boarding.', turn=1)
        self.assertNotIn('15 minutes', view['restatement'])
        self.assertEqual(view['status'], 'AWAITING_CONFIRMATION')

    def test_retention_conflict_is_not_handed_to_developer(self):
        text = ('Merge records when I click Join. Keep both notes but discard the second note. '
                'For example, rows A and B should become a single row.')
        view = self.begin(text)
        self.assertEqual(list(view['questions']), ['preserve'])
        with self.assertRaises(ValueError):
            lead.reply(self.home, 'yes', turn=1)
        view = lead.reply(self.home, 'Keep both notes.', turn=1)
        self.assertNotIn('discard', view['restatement'])
        self.assertEqual(view['status'], 'AWAITING_CONFIRMATION')

    def test_source_example_survives_different_quote_marks(self):
        text = ASK + " For example, the folder 'Work' should have a dot."
        view = self.begin(text, example='the folder Work should have a dot')
        self.assertEqual(view['status'], 'AWAITING_CONFIRMATION')
        self.assertIn("'Work'", view['facts']['example'])

    def test_explicit_change_cancels_offer(self):
        view = self.begin(FULL)
        self.assertEqual(view['status'], 'AWAITING_CONFIRMATION')
        view = lead.reply(self.home, 'Yes, but only when I sign in.', turn=1)
        self.assertIn('example', view['questions'])
        with self.assertRaises(ValueError):
            lead.reply(self.home, 'yes', turn=1)
        self.assertFalse((self.home/'work.json').exists())

    def test_embedded_yes_cannot_create_work(self):
        self.begin('Yes. ' + FULL + ' Proceed.')
        self.assertFalse((self.home/'work.json').exists())
        with self.assertRaises(ValueError):
            lead.confirmed(self.home)

    def test_extra_approval_field_rejected(self):
        body = intake.request(MODEL, FULL)
        with self.assertRaises(ValueError):
            ollama_stream.validate_answer(body, json.dumps(record(FULL, approved=True)['results']['request']['answer']))

    def test_changed_reading_or_incomplete_attempt(self):
        for mutate in (dict(status='INTERRUPTED'), dict(reason='length'), dict(dispatched=False),
                       dict(sha256='0'*64), dict(usage=dict(prompt=2,cached=0,generated=500))):
            saved = record(FULL)
            saved['results']['request'].update(mutate)
            with self.subTest(mutate=mutate), self.assertRaises(ValueError):
                lead.begin_recorded(self.home, FULL, saved, 'request')
        with self.assertRaises(ValueError):
            lead.begin_recorded(self.home, ASK, record(FULL), 'request')
        self.assertFalse((self.home/'discussion').exists())

    def test_remote_models_and_mismatched_pin_blocked(self):
        with patch.object(intake, '_metadata', return_value={'models':[]}):
            for name in ('fake:cloud', 'local', 'local:1', 'url://remote:1'):
                with self.assertRaises(ValueError):
                    intake.discover(name)
        with patch.object(intake, '_metadata', side_effect=[{'models':[dict(name=MODEL)]},
                                                            {'remote_host':'remote'}]):
            with self.assertRaises(ValueError):
                intake.discover(MODEL)
        with patch.object(intake, 'discover', return_value=INFO), self.assertRaises(ValueError):
            intake.collect(self.home, MODEL, {'request':FULL}, pin='b'*64)
        self.assertFalse(self.home.exists())

    def test_cli_early_yes_keeps_chat_open(self):
        out = StringIO()
        with patch.object(intake, 'collect', return_value=record(ASK)) as collect, \
             patch('builtins.input', side_effect=['Yes!', 'quit']), redirect_stdout(out):
            main(['discuss', str(self.home), '--request', ASK, '--ollama', MODEL, '--chat'])
        self.assertIn('answer the question first', out.getvalue())
        self.assertEqual(lead.current(self.home)['status'], 'NEEDS_INPUT')
        collect.assert_called_once()
        self.assertFalse((self.home/'work.json').exists())

    def test_interrupted_after_model_receipt_only_one_post(self):
        posts = []
        class Endpoint(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                posts.append((self.path, self.rfile.read(int(self.headers['Content-Length']))))
                self.send_response(200)
                self.end_headers()
                msg = dict(role='assistant', content=json.dumps(record(ASK)['results']['request']['answer']))
                self.wfile.write(json.dumps(dict(model=MODEL, done=True, done_reason='stop',
                                  prompt_eval_count=38, eval_count=21, message=msg)).encode()+b'\n')

        server = ThreadingHTTPServer(('127.0.0.1',0), Endpoint)
        self.addCleanup(server.server_close)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 3)
        self.addCleanup(server.shutdown)
        with patch.object(intake, 'PORT', server.server_port), patch.object(intake, 'discover', return_value=INFO):
            with patch.object(lead, '_record', side_effect=OSError), self.assertRaises(OSError):
                lead.begin(self.home, ASK, ollama=MODEL)
            with self.assertRaises(ValueError):
                lead.begin(self.home, FULL, ollama=MODEL)
            view = lead.begin(self.home, ASK, ollama=MODEL)
            self.assertIn('example', view['questions'])
            with self.assertRaises(ValueError):
                lead.begin(self.home, ASK, ollama=MODEL)
        self.assertEqual(posts, [('/api/chat', intake.request(MODEL, ASK))])
        self.assertFalse((self.home/'work.json').exists())
