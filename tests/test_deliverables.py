"""Offline checks for output coverage before a design can be offered."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from aura import dialogue
from aura.design import preview
from aura.engineering import ROOT


class Deliverables(unittest.TestCase):
    def setUp(self):
        self.spec = dialogue.read(ROOT / 'examples/fieldlog/design.json')
        for name in ('lead', 'propose', '_request'):
            provider = self.enterContext(patch('aura.providers.' + name))
            self.addCleanup(provider.assert_not_called)

    def blocked(self, spec):
        result = preview(spec)
        self.assertEqual(result['status'], 'NEEDS_REVISION')
        self.assertFalse(result['dispatched'])
        self.assertEqual(result['delegation']['first_after_confirmation'], [])
        blockers = result['recommendation']['blockers']
        self.assertTrue(blockers)
        self.assertEqual(result['forecast']['approval_reasons'], blockers)
        return result['recommendation']['coverage']

    def test_fieldlog_incomplete_designs(self):
        # All six graphs have valid owners, known inputs and no cycles.
        report, windows, samples = self.spec['contracts']
        debug = dict(report, produces='unused_debug', reads=['text'], check='Print each record.')
        cases = [
            ('remove report', [], ['report'], ['samples', 'windows']),
            ('rename report', [dict(report, produces='summary')], ['report'],
             ['samples', 'summary', 'windows']),
            ('read raw inputs', [dict(report, reads=['text', 'intervals'])], [], ['samples', 'windows']),
            ('omit windows', [dict(report, reads=['samples'])], [], ['windows']),
            ('bypass windows', [dict(report, reads=['samples', 'intervals'])], [], ['windows']),
            ('unused output in report owner', [report, debug], [], ['unused_debug']),
        ]
        for label, units, missing, unused in cases:
            with self.subTest(case=label):
                spec = dict(self.spec, contracts=units + [windows, samples])
                legacy = preview(spec)
                self.assertEqual(legacy['status'], 'DRAFT')
                self.assertNotIn('coverage', legacy['recommendation'])
                coverage = self.blocked(dict(spec, deliverables=['report']))
                self.assertEqual(coverage['targets'], ['report'])
                self.assertEqual(coverage['missing'], missing)
                self.assertEqual(coverage['unused'], unused)
                self.assertEqual(coverage['contributes_to'], {
                    u['produces']: [] if u['produces'] in unused else ['report']
                    for u in spec['contracts']
                })

    def test_extra_targets_need_producers_even_when_all_work_contributes(self):
        coverage = self.blocked(dict(self.spec, deliverables=['report', 'totals', 'chart']))
        self.assertEqual(coverage['missing'], ['chart', 'totals'])
        self.assertEqual(coverage['unused'], [])
        self.assertEqual(coverage['contributes_to'], {
            'samples': ['report'], 'windows': ['report'], 'report': ['report']})

    def test_two_independent_exports_are_valid_without_a_join_task(self):
        spec = dict(self.spec, contracts=self.spec['contracts'][1:],
                    deliverables=['windows', 'samples'])
        result = preview(spec)
        self.assertEqual(result['status'], 'DRAFT')
        self.assertFalse(result['dispatched'])
        self.assertEqual(result['delegation']['first_after_confirmation'], ['a', 'b'])
        self.assertEqual(result['recommendation']['coverage']['contributes_to'],
                         {'samples': ['samples'], 'windows': ['windows']})

    def test_multiple_targets_with_internal_steps_and_shared_inputs(self):
        # A normalized sample contributes to both exports, including two
        # paths into report. Window processing only contributes to report.
        report, windows, samples = self.spec['contracts']
        count = dict(samples, produces='count', reads=['samples'], check='Count valid samples.')
        report = dict(report, reads=['samples', 'windows', 'count'])
        contracts = [report, count, windows, samples]
        for rows in (contracts, contracts[::-1]):
            spec = dict(self.spec, contracts=rows, deliverables=['report', 'count'])
            original = deepcopy(spec)
            result = preview(spec)
            self.assertEqual(spec, original)
            self.assertEqual(result['status'], 'DRAFT')
            self.assertFalse(result['dispatched'])
            self.assertEqual(result['delegation']['first_after_confirmation'], ['a', 'b'])
            self.assertEqual(result['delegation']['waiting_for_dependencies'], ['c'])
            self.assertEqual(result['recommendation']['blockers'], [])
            coverage = result['recommendation']['coverage']
            self.assertEqual(coverage['targets'], ['count', 'report'])
            self.assertEqual(coverage['missing'], [])
            self.assertEqual(coverage['unused'], [])
            self.assertEqual(coverage['contributes_to'], {
                'samples': ['count', 'report'], 'count': ['count', 'report'],
                'windows': ['report'], 'report': ['report']})

    def test_deliverables_require_distinct_interface_names(self):
        for value in (None, 'report', [], ['report', 'report'], [''], [True], [[]],
                      ['Report'], ['my-report'], ['1report'], ['x' * 65],
                      [f'output_{n}' for n in range(49)]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                preview(dict(self.spec, deliverables=value))
