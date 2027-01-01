import json
import tempfile
from pathlib import Path
import unittest

from aura.dialogue import begin, respond
from aura.engineering import ROOT
from aura.manager import dispatch
from aura.queue import Queue


class Review(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path=Path(folder.name)
        self.q=Queue(self.path/'run.db')
        begin(self.path,ROOT/'examples/pcm')
        respond(self.path,'yes')

    def submit(self):
        ticket=self.q.snapshot()['tasks']['size']['ticket']
        return self.q.submit('size',dict(ticket=ticket,files={'pcm_size.py':'def sample(): return 0'}))

    def test_feedback_is_bound_to_review(self):
        handle=self.submit()
        for who,key,why in [('quality','old','stale'),('engineer-size',handle,'self'),('quality',handle,' ')]:
            with self.assertRaises(ValueError):
                self.q.request_changes('size',who,key,why)
        first=self.q.snapshot()
        result=self.q.request_changes('size','quality',handle,'Render a case and check its text')
        self.assertEqual(result['execution'],'NOT_TESTED')
        self.assertEqual(self.q.snapshot()['tasks']['size']['history'][0]['returned'],
                         first['tasks']['size']['proposal'])
        self.assertEqual(result['status'],'CHANGES_REQUESTED')
        dispatch(self.path)
        packet=json.loads((self.path/'outbox/size-2.json').read_text())
        self.assertIn('Render a case',packet['brief'])
        self.assertNotEqual(packet['ticket'],first['tasks']['size']['ticket'])
        self.assertEqual(self.q.snapshot()['tasks']['period'],first['tasks']['period'])
        self.submit()
        with self.assertRaises(ValueError):
            self.q.request_changes('size','quality',handle,'stale')

    def test_feedback_consumes_attempt(self):
        for i in range(3):
            self.q.request_changes('size','quality',self.submit(),'missing case')
            dispatch(self.path)
        t=self.q.snapshot()['tasks']['size']
        self.assertEqual(t['state'],'BLOCKED')
        self.assertEqual(t['attempt'],3)
        self.assertEqual(len(t['history']),3)
