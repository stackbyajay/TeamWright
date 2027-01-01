"""Recovery review. Exercise local scheduling only, without executing proposals."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from aura.dialogue import begin, current, respond
from aura.engineering import ROOT
from aura.manager import dispatch
from aura.queue import Queue


class RecoveryReview(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.run = self.root / 'run'
        self.db = self.run / 'run.db'
        begin(self.run, ROOT / 'examples/recovery')

    def test_only_agreement_written_can_resume_before_first_queue(self):
        with patch.object(Queue, 'create', side_effect=InterruptedError):
            with self.assertRaises(InterruptedError):
                respond(self.run, 'yes')
        self.assertTrue((self.run / 'requirements.json').is_file())
        self.assertFalse(self.db.exists())
        self.assertFalse((self.run / 'outbox').exists())
        status = respond(self.run, 'yes')
        self.assertEqual([t['attempt'] for t in status['tasks'].values()], [1, 0, 1])

    def check_lost_database(self, *, keep_packets):
        original = respond(self.run, 'yes')
        self.db.rename(self.root / 'saved.db')
        if not keep_packets:
            (self.run / 'outbox').rename(self.root / 'saved-outbox')
        with self.assertRaises(ValueError):
            current(self.run)
        with self.assertRaises(ValueError):
            respond(self.run, 'yes')
        self.assertFalse(self.db.exists(), 'new tickets created despite prior dispatch')
        (self.root / 'saved.db').rename(self.db)
        self.assertEqual(dispatch(self.run), original)

    def test_missing_database_cannot_reissue_existing_tickets(self):
        self.check_lost_database(keep_packets=True)

    def test_missing_database_and_outbox_cannot_reset_prior_attempts(self):
        self.check_lost_database(keep_packets=False)
