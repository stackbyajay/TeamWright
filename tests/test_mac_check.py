"""Portable validation cannot silently shrink or excuse a broken test."""
from types import SimpleNamespace
import unittest
from tools import mac_check as check


class PortableCheck(unittest.TestCase):
    def test_unique_sorted_inventory(self):
        self.assertEqual(check.fingerprint(['b','a']), check.fingerprint(['a','b']))
        for names in [[],['a','a']]:
            with self.assertRaises(ValueError):
                check.fingerprint(names)

    def test_no_source_inventory_substitution(self):
        with self.assertRaisesRegex(ValueError,'original'):
            check.check_inventory(['tests.test_one.A.test_x'], ['tests.test_one.A.test_x'])

    def test_method_identity_matters_at_equal_counts(self):
        self.assertNotEqual(check.fingerprint(['a','b']), check.fingerprint(['a','c']))
        self.assertFalse(check.complete(['a','b'], self.result(ids=['a','c'])))

    def result(self, **updates):
        fields = dict(wasSuccessful=lambda: True, skipped=[], expectedFailures=[],
                      testsRun=2, ids=['a','b'])
        return SimpleNamespace(**{**fields, **updates})

    def test_all_selected_methods_must_pass(self):
        self.assertTrue(check.complete(['a','b'],self.result()))
        for override in (dict(testsRun=1), dict(ids=['a']), dict(ids=['a','a']),
                         dict(wasSuccessful=lambda:False)):
            self.assertFalse(check.complete(['a','b'], self.result(**override)))

    def test_skips_are_not_successes(self):
        for key in ('skipped','expectedFailures'):
            self.assertFalse(check.complete(['a','b'],self.result(**{key:['skipped']})))

    def test_network_and_process_guard(self):
        for event in ('socket.connect','socket.getaddrinfo','subprocess.Popen','os.system',
                      'os.posix_spawn','os.fork','os.exec'):
            with self.assertRaises(PermissionError):
                check.guard(event,())
        check.guard('open',())
        events = []
        with self.assertRaises(PermissionError):
            check.audited_guard(events)('socket.connect',())
        self.assertEqual(events, ['socket.connect'])

    def test_setup_projection_matches_class_not_module(self):
        names = ['tests.test_exercises51.IsolatedVerifier.test_a',
                 'tests.test_exercises51.PacketTests.test_b',
                 'tests.test_trace62.TraceTests.test_c',
                 'tests.test_dispatch813.Runner.test_d']
        self.assertEqual(check.setup_groups(names), [1,1,0])

    def test_objective_portable_denominator(self):
        self.assertEqual(check.BASE[0],2664)
        self.assertEqual(check.PORTABLE[0],194)
        self.assertNotEqual(check.BASE[1],check.PORTABLE[1])

    def test_no_sandbox_command_or_full_study(self):
        self.assertIn('test_review_study.ReviewStudy', check.SELECT)
        self.assertFalse({'test_review_study','test_review_study.StudyCommand',
                          'test_trial_sandbox','test_trace_solution'} & set(check.SELECT))

    def test_discovery_reports_fixture_errors_as_incomplete(self):
        class Unavailable(unittest.TestCase):
            @classmethod
            def setUpClass(cls):
                raise RuntimeError('no isolation')
            def test_one(self):
                pass
        suite = unittest.TestSuite([Unavailable('test_one')])
        result = unittest.TestResult()
        suite.run(result)
        self.assertEqual((result.testsRun, len(result.errors)), (0,1))
        self.assertFalse(check.complete(['test_one'],result))
