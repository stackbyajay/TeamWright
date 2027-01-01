import json
import unittest
from aura.pcm_trace80 import investigate, assess_stereo, rail_positions

X = [0,32767,-32768,0,42,32767]
OBS = [[2],[1,5]]
PROBE = [0,1,2,-32768]


def record(**fields):
    value = dict(block=0, local=2, expected=1, probe=1, cause='C')
    return 'DIAGNOSIS = ' + json.dumps(dict(value, **fields))


class Trace(unittest.TestCase):
    def test_endpoints(self):
        self.assertEqual(rail_positions([-32767,32766,-32768,32767], 2), [[1],[1]])

    def test_unknown(self):
        self.assertEqual(investigate(X, 2, [[2],[1,6]])['status'], 'UNKNOWN')

    def test_no_failure(self):
        for x, obs in (([], [[],[]]), (X, [[1],[0,2]])):
            res = investigate(x, 2, obs)
            self.assertEqual(res['status'], 'NO_FAILURE')
            self.assertIsNone(res['mechanism'])

    def test_distinguish_bytes(self):
        self.assertEqual(investigate(X, 2, [[4],[2,10]])['mechanism'], 'byte')

    def test_three_channels(self):
        self.assertEqual(investigate([0,1,32767,-32768,2,3], 3, [[3],[],[2]])['mechanism'],
                         'interleaved_sample')

    def test_mono_units_indistinguishable(self):
        self.assertEqual(investigate([0,-32768], 1, [[1]])['status'], 'NO_FAILURE')

    def test_ambiguous_skip(self):
        out = investigate([32767,0], 2, [[],[]])
        self.assertEqual(out['status'], 'AMBIGUOUS')
        self.assertIsNone(out['mechanism'])
        self.assertIsNone(out['conflicts']['frame']['observed'])

    def test_wrong_claim(self):
        result = assess_stereo(record(cause='B', block=1, expected=0), X, OBS, PROBE)
        self.assertEqual(result['mismatches'], ['block','cause','expected'])
        self.assertEqual(result['counterexamples']['swap'],
                         dict(channel=0, event=0, observed=2, predicted=0))
        self.assertEqual(result['status'], 'REJECT')
        self.assertFalse(result['repair_authorized'])

    def test_correct_numbers_wrong_cause(self):
        for cause in 'ABD':
            self.assertEqual(assess_stereo(record(cause=cause), X, OBS, PROBE)['mismatches'], ['cause'])

    def test_consistent_does_not_release(self):
        result = assess_stereo(record(), X, OBS, PROBE)
        self.assertEqual(result['status'], 'CONSISTENT')
        self.assertFalse(result['repair_authorized'])

    def test_swap_distinguished(self):
        res = assess_stereo(record(cause='B', local=0), X, [[0,2],[1]], PROBE)
        self.assertEqual(res['status'], 'CONSISTENT')

    def test_one_probe_event(self):
        for p in ([], [0,-32768,0,32767]):
            with self.assertRaises(ValueError):
                assess_stereo(record(), X, OBS, p)

    def test_inert_answer(self):
        for source in (record(probe=True), record()+'\nprint(1)', record().replace('{','{"cause":"A",')):
            with self.assertRaises(ValueError):
                assess_stereo(source, X, OBS, PROBE)

    def test_strict_input(self):
        for x,c in (([False],1), ([0],True), ([0],2), ([],0), ([],33), ([0]*4097,1),
                    ([-32769],1), ([32768],1), ([1.0],1)):
            with self.assertRaises(ValueError):
                rail_positions(x,c)

    def test_strict_output(self):
        for bad in ([[]], [[],[True]], [[None],[]], [[],[-1]], [[0]*4097,[]], [[],[3.0]]):
            with self.assertRaises(ValueError):
                investigate(X, 2, bad)

    def test_missing_hit(self):
        failure = investigate(X, 2, [[1],[0]])['conflicts']['frame']
        self.assertEqual(failure, dict(channel=1,event=1,observed=None,predicted=2))
