"""Test independent freight oracles without contacting a provider."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from aura import design, dialogue
from aura.engineering import run_suite
from tools import check_team49 as freight


class Freight(unittest.TestCase):
    def test_shortage_requires_validation_and_a_public_brief(self):
        with TemporaryDirectory() as tmp:
            project, _ = freight.setup(Path(tmp))
            spec = dialogue.read(project/'design.json')
            draft = design.preview(spec)
            self.assertEqual(draft['status'], 'DRAFT')
            team = draft['recommendation']['management']
            self.assertEqual(team['temporary_assignments'], ['compliance'])
            self.assertEqual(len(team['active_members']), 4)
            self.assertEqual(team['assigned']['c'], team['assigned']['d'])
            spec['management']['brief'] = []
            self.assertEqual(design.preview(spec)['status'], 'NEEDS_REVISION')
            spec['management']['roster']['compliance'] = 'unavailable'
            blocked = design.preview(spec)
            gap, = blocked['recommendation']['management']['shortages']
            self.assertEqual(gap['required_skills'], ['validation'])
            self.assertEqual(blocked['status'], 'NEEDS_REVISION')
            self.assertFalse(blocked['dispatched'])

    def test_public_green_does_not_mask_rejected_boolean(self):
        with TemporaryDirectory() as tmp:
            project, _ = freight.setup(Path(tmp), broken=True)
            def check(stage):
                suite = 'test_freight_limit.py'
                return run_suite({'freight_limit.py': freight.MUTANT},
                                 {suite: (project/stage/suite).read_text()})
            self.assertEqual(check('public')['status'], 'PASS')
            checked = check('private')
            self.assertEqual(checked['status'], 'FAIL')
            self.assertEqual(checked['failed_ids'], ['test_freight_limit.Contract.test_bool'])

    def test_independent_distance_oracle_rejects_wrong_peak_and_excess(self):
        files = {'freight_'+name+'.py': code for name, code in freight.REFERENCE.items()}
        suite = {'test_integrated.py': freight.INTEGRATED}
        self.assertEqual(run_suite(files, suite)['status'], 'PASS')
        for target, before, after in [
            ('peak', 'key=lambda row: row[2]', 'key=lambda row: (row[2], row[0])'),
            ('report', '(stop - start) * (load - limit)', 'load - limit'),
            ('loads', 'if delta == 0:', 'if delta <= 0:'),
        ]:
            with self.subTest(target=target):
                filename = 'freight_'+target+'.py'
                changed = dict(files)
                changed[filename] = files[filename].replace(before, after)
                self.assertNotEqual(changed[filename], files[filename])
                result = run_suite(changed, suite)
                self.assertEqual(result['status'], 'FAIL')
                self.assertEqual(result['failed_ids'], ['test_integrated.Route.test_independent_distance_oracle'])
