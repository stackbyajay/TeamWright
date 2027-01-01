import json
from pathlib import Path
from tempfile import TemporaryDirectory
from shutil import copytree
from unittest import TestCase
from aura.audit import audit
from aura.engineering import ROOT


class Audit(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)/'saved'
        self.project = ROOT/'examples/pcm'
        copytree(ROOT/'evidence/pcm',self.folder)
        self.record = self.folder/'evidence.json'

    def test_direct(self):
        observed = audit(self.project,self.folder)
        self.assertEqual(observed['test_methods'],17)
        self.assertEqual(observed['rerun'],'NOT_TESTED')

    def test_stale_source(self):
        (self.folder/'candidate/periods.py').write_text('pass')
        with self.assertRaises(ValueError):
            audit(self.project,self.folder)

    def test_inconsistent_evidence(self):
        original = self.record.read_text()
        for kind in ('inventory','missing','skip','rejected','plan','reviewer','ticket'):
            data = json.loads(original)
            join = data['integration']
            size = data['tasks']['size']
            if kind=='inventory':
                join['suites']['integrated']['ids'] = []
            if kind=='missing':
                del join['suites']['integrated']
            if kind=='skip':
                join['suites']['size/public']['skipped'] = 1
            if kind=='rejected':
                size['history'][-1]['status'] = 'FAIL'
            if kind=='plan':
                data['plan']['goal']='other'
            if kind=='reviewer':
                join['reviewer']=size['builder']
            if kind=='ticket':
                size['proposal']['ticket']='stale'
            self.record.write_text(json.dumps(data))
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                audit(self.project,self.folder)

    def test_false_pass_cases(self):
        text = self.record.read_text()
        for kind in ('exit','zero','timeout','joined','isolated','bool','events','final','attempt','submit'):
            data = json.loads(text)
            t = data['tasks']['size']
            last = t['history'][-1]
            both = data['integration']['suites']['size/public']
            if kind=='exit':
                last['baseline']['runner_exit']=1
            elif kind=='zero':
                last['baseline']['ran']=0
            elif kind=='timeout':
                last['private_baseline']['status']='TIMEOUT'
            elif kind=='joined':
                both.update(ids=['stale'], baseline_ids=['stale'], ran=1)
            elif kind=='isolated':
                for key in ('public','baseline'):
                    last[key].update(ids=['old'],ran=1)
            elif kind=='bool':
                both['failures']=False
            elif kind=='events':
                data['events']=[]
            elif kind=='final':
                data['events'][-1]['status']='FAIL'
            elif kind=='attempt':
                t['attempt']=0
            elif kind=='submit':
                next(e for e in data['events'] if e['action']=='SUBMIT')['candidate']='old'
            self.record.write_text(json.dumps(data))
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                audit(self.project,self.folder)
