"""Confirm an output-aware plan and exercise a local queue with reference sources."""
from copy import deepcopy
import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
import unittest

from aura import dialogue, manager
from aura.audit import audit
from aura.hierarchy import hierarchy
from aura.intake import prepare, rebuild
from aura.queue import Queue


class DeliveryQueue(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.project = copytree(Path(__file__).parent / 'fixtures/summary', folder / 'project')
        self.run_dir = folder / 'run'
        self.db = self.run_dir / 'run.db'
        self.design = self.project / 'design.json'
        self.spec = dialogue.read(self.design)
        self.save('report')

    def save(self, *targets):
        self.spec['deliverables'] = list(targets)
        self.design.write_text(json.dumps(self.spec))

    def test_missing_target_or_disconnected_work_cannot_start(self):
        for target in ['missing_report', 'minimum']:
            with self.subTest(target=target):
                self.save(target)
                run = self.run_dir / target
                shown = dialogue.begin(run, self.project)
                self.assertEqual(shown['status'], 'NEEDS_REVISION')
                self.assertTrue(shown['approval_reasons'])
                with self.assertRaises(ValueError):
                    dialogue.respond(run, 'yes', fixture=True)
                for name in ('run.db', 'requirements.json', 'outbox'):
                    self.assertFalse((run / name).exists())

    def test_new_targets_require_new_consent_and_cannot_change_afterwards(self):
        prior = dialogue.begin(self.run_dir, self.project)
        self.save('report', 'counts')
        shown = dialogue.respond(self.run_dir, 'yes', fixture=True)
        self.assertIn('notice', shown)
        self.assertNotEqual(prior['scope_id'], shown['scope_id'])
        self.assertFalse(self.db.exists())
        dialogue.respond(self.run_dir, 'yes', fixture=True)
        state = Queue(self.db).snapshot()
        self.assertEqual(state['plan'], rebuild(self.project, state))
        self.save('report')
        with self.assertRaises(ValueError):
            manager.dispatch(self.run_dir)

    def test_hierarchy_rejects_changed_coverage_or_hidden_blockers(self):
        self.save('report', 'unplanned')
        _, report = prepare(self.project)
        hierarchy(report)
        for key, value in [('unused', ['counts']), ('missing', []),
                           ('contributes_to', {}), ('targets', ['report'])]:
            changed = deepcopy(report)
            changed['recommendation']['coverage'][key] = value
            with self.subTest(field=key), self.assertRaises(ValueError):
                hierarchy(changed)
        del report['recommendation']['blockers'][:]
        with self.assertRaises(ValueError):
            hierarchy(report)

    def test_delivery_brief_reaches_consumer_only_after_both_checks(self):
        with (self.project / 'private/test_build_log.py').open('a') as stream:
            stream.write('\n# withheld_marker\n')
        offered = dialogue.begin(self.run_dir, self.project)
        view = hierarchy(offered)
        self.assertEqual(view['handoffs'], [])  # one manager, two direct input edges
        projected = {name: item['delivery'] for name, item in view['assignments'].items()}
        self.assertEqual(projected['a'], dict(
            inputs={}, outputs={'counts': dict(consumers=['c'], targets=['report'])}))
        inputs = projected['c']['inputs']
        self.assertEqual(set(inputs), {'counts', 'minimum'})
        for key, producer, module in [('counts', 'a', 'build_log'), ('minimum', 'b', 'build_target')]:
            check = next(c['check'] for c in self.spec['contracts'] if c['produces'] == key)
            self.assertEqual(inputs[key], dict(task=producer, module=module, check=check))
        dialogue.respond(self.run_dir, 'yes', fixture=True)
        queue = Queue(self.db)
        outbox = self.run_dir / 'outbox'
        for task in 'abc':
            if task != 'c':
                self.assertFalse((outbox / 'c-1.json').exists())
            packet = dialogue.read(outbox / (task + '-1.json'))
            self.assertNotIn('withheld_marker', json.dumps(packet))
            self.assertEqual(json.loads(packet['brief'].rsplit('\nDelivery contract\n', 1)[1]),
                             projected[task])
            filename, = packet['files']
            code = (self.project / 'reference' / filename).read_text()
            proposal = dict(ticket=packet['ticket'], files={filename: code})
            handle = queue.submit(task, proposal)
            self.assertEqual(queue.check(task, 'quality', handle)['status'], 'PASS')
            manager.dispatch(self.run_dir)
        self.assertEqual(queue.join('quality')['status'], 'PASS')
        manager.export(self.run_dir)
        self.assertEqual(audit(self.project, self.run_dir, rerun=True)['rerun'], 'PASS')
