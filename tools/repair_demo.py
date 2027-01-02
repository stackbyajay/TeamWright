"""Replay the pinned label defect with public checks and a synthetic control only."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from aura import feedback85
from aura.engineering import require
from aura.repair_session import RepairSession
from aura.verified_findings import PracticeJob
from tools.demo84 import CORRECT


TESTS = """import unittest
import encode_rows as encoder
from ink_bits import ink_bits
from pack_byte import pack_byte

encoder.ink_bits = ink_bits
encoder.pack_byte = pack_byte


class Label(unittest.TestCase):
    def test_threshold(self):
        self.assertEqual(ink_bits([127, 128, 129], 128), [1, 0, 0])

    def test_short_byte(self):
        self.assertEqual(pack_byte([0, 1, 1, 0, 0]), 0x60)

    def test_single(self):
        self.assertEqual(encoder.encode_rows([[128, 127]], 128), [0x40])

    def test_rows(self):
        self.assertEqual(encoder.encode_rows([[128, 127], [128, 255]], 128), [0x40, 0])
"""


def replay(home):
    trace = feedback85.measure()
    files = feedback85.baseline()
    del files['printer.py']
    encoder = 'encode_rows.py'
    ids = tuple('test_label.Label.test_' + case for case in ('threshold', 'short_byte', 'single', 'rows'))
    job = PracticeJob('label', 'Start every row on a byte boundary.', files,
                      {'test_label.py': TESTS}, ids, 'fixture', 'public-checks')
    locks = {'ink_bits.py': [ids[0]], 'pack_byte.py': [ids[1]]}
    session = RepairSession(home, job, components=locks, limit=2)
    start = session.start()
    base = start['revision']
    require(start['failed'] == [ids[3]] and start['protected'] == sorted(locks), 'baseline drift')

    # A seeded mistake drops short groups, breaking a previously working single row.
    bad = {**files, encoder: files[encoder].replace('if group:', 'if len(group) == 8:')}
    rolled = session.attempt('drop-short', base, bad)
    event = rolled['history'][-1]
    require(event['outcome'] == 'REGRESSION' and event['regressed'] == [ids[2]], 'missed regression')
    require(rolled['revision'] == base and rolled['files'] == files, 'rollback failed')

    blocked = {}
    with patch('aura.engineering.run_suite', side_effect=AssertionError('rejected edit executed')):
        for ticket, candidate, reason in (
            ('original', files, 'IDENTICAL repeat of baseline'),
            ('original-comment', {**files, encoder: '# attempt 2\n' + files[encoder]},
             'COSMETIC repeat of baseline'),
            ('exact', bad, 'IDENTICAL repeat of drop-short'),
            ('cosmetic', {**bad, encoder: '# retry\n' + bad[encoder]}, 'COSMETIC repeat of drop-short'),
            ('helper', {**files, 'ink_bits.py': files['ink_bits.py'].replace('<', '<=')},
             'protected component changed'),
        ):
            try:
                session.attempt(ticket, base, candidate)
            except ValueError as exc:
                require(str(exc) == reason, 'unexpected refusal')
                blocked[ticket] = reason
        require(len(blocked) == 5 and session.current() == rolled, 'rejection changed state')

    control = {**files, encoder: CORRECT[encoder]}
    end = session.attempt('synthetic-control', base, control)
    require(end['files'] == control and not end['failed'] and end['remaining'] == 0 and
            end['next_action'] == 'INDEPENDENT_REVIEW', 'control failed')
    return dict(public_trace=trace, tests=len(ids), protected=start['protected'], blocked=blocked,
                rollback_sha256=rolled['revision'], regressed=event['regressed'],
                runs=[dict(ticket=r['ticket'], outcome=r['outcome'], source_sha256=r['public']['source'])
                      for r in end['history']], next_action=end['next_action'],
                model_calls=0, qualification=False)


if __name__ == '__main__':
    with TemporaryDirectory() as tmp:
        print(json.dumps(replay(Path(tmp) / 'session'), sort_keys=True))
