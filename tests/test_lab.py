"""Inspect the real two-ticket exercise and reject inconsistent rework evidence."""
from collections import Counter
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from aura.audit import audit
from aura.engineering import ROOT

# Importing the example must leave its audited file inventory unchanged.
with patch('sys.dont_write_bytecode', True):
    from evidence.lab.candidate.evidence_page import render
    from tools.heat_study import study


LAB = ROOT / 'evidence/lab'
PROJECT = ROOT / 'examples/lab'


class Exercises(unittest.TestCase):
    def test_receipt(self):
        result = audit(PROJECT, LAB)
        self.assertEqual(result['test_methods'], 18)
        self.assertEqual(result['tasks'], 2)

    def test_report(self):
        rows = json.loads((LAB/'cases.json').read_text())
        self.assertEqual(render(rows), (LAB/'AURA-Verification.html').read_text())
        for group, counts in [('Verified', {'PASS':52}),
                              ('Baseline', {'PASS':2, 'FAIL':49, 'ERROR':1}),
                              ('Environment', {'NOT_TESTED':4})]:
            self.assertEqual(Counter(r['status'] for r in rows if group in r['suite']), counts)

    def test_refinement(self):
        table = list(study())
        self.assertEqual(len(table), 6)
        self.assertLess(table[-1][4], 1.34e-5)
        self.assertAlmostEqual(table[-1][3], 21.86353919426719, places=11)


class ReworkAudit(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)/'evidence'
        shutil.copytree(LAB, self.folder)
        self.record = self.folder/'evidence.json'
        self.saved = json.loads(self.record.read_text())
        self.first, self.last = self.saved['tasks']['web']['history']

    def rejected(self):
        self.record.write_text(json.dumps(self.saved))
        with self.assertRaises(ValueError):
            audit(PROJECT, self.folder)

    def test_return_attributes(self):
        for key, value in [('reviewer','engineer-web'), ('execution','PASS'), ('reason','   '),
                           ('reason','a'*2049), ('ticket',self.last['ticket']), ('ticket','x'*32)]:
            with self.subTest(key=key, value=str(value)[:12]):
                old = self.first[key]
                self.first[key] = value
                self.rejected()
                self.first[key] = old

    def test_wrong_review_role_in_both_records(self):
        self.first['reviewer'] = 'outsider'
        self.first_check()['reviewer'] = 'outsider'
        self.rejected()

    def first_check(self):
        return next(e for e in self.saved['events'] if e.get('task')=='web' and e['action']=='CHECK')

    def test_missing_review(self):
        self.saved['events'].remove(self.first_check())
        self.rejected()

    def test_missing_attempt(self):
        events = self.saved['events']
        events.remove(next(e for e in events if e.get('task')=='web' and e['action']=='CLAIM'))
        self.rejected()

    def test_wrong_returned_source(self):
        previous = self.folder/'returned/web-1.json'
        obj = json.loads(previous.read_text())
        obj['files']['evidence_page.py'] += '\n# unrelated change'
        previous.write_text(json.dumps(obj))
        self.rejected()

    def test_absent_returned_source(self):
        (self.folder/'returned/web-1.json').unlink()
        self.rejected()
