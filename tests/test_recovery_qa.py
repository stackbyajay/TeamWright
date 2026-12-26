"""Challenge the independent replay using disposable copies of closed records."""
import json
from pathlib import Path
import runpy
import shutil
from tempfile import TemporaryDirectory
import unittest


STUDY = Path(__file__).resolve().parents[1] / 'evidence/recovery-study'
verify = runpy.run_path(str(STUDY / 'qa/verify.py'))['verify']


class RecoveryQA(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        self.trial = shutil.copytree(STUDY / 'trial', Path(tmp) / 'trial')

    def corrupt(self, change, name='positive/evidence.json'):
        path = self.trial / name
        original = path.read_bytes()
        data = json.loads(original)
        change(data)
        path.write_text(json.dumps(data))
        try:
            with self.assertRaises(ValueError):
                verify(self.trial)
        finally:
            path.write_bytes(original)

    def test_fresh_unittest_measurements_match_both_closed_trials(self):
        result = verify(self.trial, rerun=True)
        self.assertEqual(result['rerun'], 'PASS')
        self.assertEqual(result['positive']['attempts'], {'a': 2, 'b': 1, 'c': 1})
        self.assertEqual(result['positive']['state'], 'READY_FOR_REVIEW')
        self.assertEqual(result['negative']['state'], 'BLOCKED')
        self.assertEqual(result['negative']['failures'], ['test_integrated.BuildReport.test_skipped_only'])

    def test_duplicate_pickup_early_dependent_and_stale_ticket(self):
        def early(data):
            events = data['events']
            row = next(e for e in events if e['action'] == 'CLAIM' and e['task'] == 'b')
            events.remove(row)
            pos = next(i for i, e in enumerate(events) if e['action'] == 'CHECKED' and e['task'] == 'a')
            row.update(at=events[pos]['at'], until=events[pos]['at'] + 1020)
            events.insert(pos, row)

        def duplicate(data):
            events = data['events']
            row = next(e for e in events if e['action'] == 'PICKUP' and e['task'] == 'c')
            events.insert(events.index(row), row)

        def stale(data):
            old, new = [e for e in data['events'] if e['action'] == 'CLAIM' and e['task'] == 'a']
            new.update(ticket=old['ticket'])

        def premature(data):
            events = data['events']
            pickup = next(e for e in events if e['action'] == 'PICKUP' and e['task'] == 'a')
            expiry = next(e for e in events if e['action'] == 'EXPIRED')
            expiry.update(at=pickup['until'] - 0.001)

        for edit in (early, duplicate, stale, premature):
            with self.subTest(edit=edit.__name__):
                self.corrupt(edit)

    def test_contradictory_process_or_review_records(self):
        trace = 'positive/trace.json'
        self.corrupt(lambda t: t['steps'][0].update(queue_exists=True), trace)
        self.corrupt(lambda t: t['steps'][1].update(waiting_for={}), trace)
        self.corrupt(lambda t: t['steps'][2].update(deadline=1), trace)
        self.corrupt(lambda t: t['steps'][4].update(returncode=0), trace)
        self.corrupt(lambda t: t['steps'][9].update(ticket=t['steps'][8]['ticket']), trace)
        self.corrupt(lambda t: t['steps'].pop(9), trace)
        self.corrupt(lambda t: t.update(completed='0' * 64), trace)
        self.corrupt(lambda t: t['tasks']['a']['history'][0].update(reviewer='engineer-a'))
        self.corrupt(lambda t: t.update(private_tests={}), 'positive/outbox/b-1.json')

    def test_reject_join_ambiguity_and_edited_bytes(self):
        self.corrupt(lambda t: t.update(joins=2))
        self.corrupt(lambda t: t.update(state='READY_FOR_REVIEW'), 'negative/evidence.json')
        self.corrupt(lambda t: t['integration']['suites']['integrated'].update(
            failed_ids=['test_integrated.BuildReport.test_empty']), 'negative/evidence.json')
        candidate = self.trial / 'positive/candidate/build_log.py'
        candidate.write_bytes(candidate.read_bytes() + b'\n')
        with self.assertRaisesRegex(ValueError, 'candidate bytes'):
            verify(self.trial)
