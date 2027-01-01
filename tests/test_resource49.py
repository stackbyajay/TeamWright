"""Process-level contention tests using only the reviewed offline PCM fixture."""
from argparse import Namespace
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import multiprocessing
import os
from pathlib import Path
import secrets
import tempfile
import time
import unittest
from unittest.mock import patch

from aura import __main__ as cli
from aura import dialogue, resource, routing
from aura.pool import run_wave
from aura.queue import Queue
from tools.check_capacity48 import fixture
from tools.check_supervision47 import offline


def hold_fixture(packet, profile):
    root = Path(os.environ['AURA_TEST_RESOURCE49'])
    (root / 'started').touch()
    until = time.monotonic() + 15
    while not (root / 'resume').exists():
        if time.monotonic() >= until:
            raise TimeoutError('test coordinator failed to resume')
        time.sleep(.02)
    return offline(packet, profile)


def _holder(policy, member, ready, done):
    with resource.admission(policy, member):
        ready.set()
        done.wait(15)


class Resources(unittest.TestCase):
    def setUp(self):
        self.group = 'pcm_' + secrets.token_hex(5)
        self.device = dict(name=self.group, slots=1)
        self.team = dict(project_id=self.group, roster={'one':'core','two':'core'},
                         resource=self.device)
        # Remove only the private test groups after all their processes stop.
        self.addCleanup(self.cleanup_groups)

    def cleanup_groups(self):
        root = resource._directory()
        for path in root.glob(self.group + '.*'):
            path.unlink()
        for group in (self.group, self.group + '_other'):
            for label in ('one', 'two', 'signals', 'validation'):
                (root / ('member.' + resource.digest([group, label]))).unlink(missing_ok=True)

    def test_bad_caps_and_labels(self):
        for record in (None, [], {}, {'slots':1}, dict(self.device, a=True),
                       *(dict(self.device,slots=v) for v in (True, 0, 5, 1.0)),
                       *(dict(self.device,name=v) for v in (None, '', 'ABC', 'gpu/0', 'x'*65))):
            with self.subTest(record=record), self.assertRaises(ValueError):
                resource.validate(record)

    def test_every_active_limit_blocks_conflicting_admission_until_idle(self):
        for slots in range(1, 5):
            rule = dict(self.device, slots=slots)
            with ExitStack() as live:
                live.enter_context(resource.guard(rule))
                for other in set(range(1, 5)) - {slots}:
                    with self.assertRaises(resource.ResourceBusy):
                        live.enter_context(resource.guard(dict(self.device, slots=other)))
                for _ in range(slots-1):
                    live.enter_context(resource.guard(rule))
                with self.assertRaises(resource.ResourceBusy):
                    live.enter_context(resource.guard(rule))

    def test_member_is_project_scoped_even_without_device(self):
        policy = dict(self.team)
        del policy['resource']
        with resource.admission(policy, 'one'):
            with self.assertRaisesRegex(resource.ResourceBusy, 'member'):
                with resource.admission(policy, 'one'):
                    self.fail()
            with resource.admission(policy, 'two'):
                with resource.admission(dict(policy, project_id=self.group+'_other'), 'one'):
                    pass

    def test_exception_and_partial_acquisition_release_slots(self):
        with self.assertRaisesRegex(RuntimeError, 'fixture failure'):
            with resource.admission(self.team, 'one'):
                raise RuntimeError('fixture failure')
        with resource.admission(self.team, 'one'):
            with self.assertRaises(resource.ResourceBusy):
                with resource.admission(self.team, 'two'):
                    self.fail()
            with resource.admission(dict(project_id=self.group, roster=self.team['roster']), 'two'):
                pass
        with resource.admission(self.team, 'two'):
            pass

    def test_killed_process_releases_both_locks(self):
        ctx = multiprocessing.get_context('spawn')
        ready, done = ctx.Event(), ctx.Event()
        job = ctx.Process(target=_holder, args=(self.team, 'one', ready, done))
        job.start()
        try:
            self.assertTrue(ready.wait(8))
            with self.assertRaisesRegex(resource.ResourceBusy, 'member'):
                with resource.admission(self.team, 'one'):
                    self.fail()
            with self.assertRaisesRegex(resource.ResourceBusy, 'shared resource'):
                with resource.admission(self.team, 'two'):
                    self.fail()
        finally:
            if job.is_alive():
                job.kill()
            job.join()
            job.close()
        with resource.admission(self.team, 'one'):
            pass

    def start(self, *, pause=False, other_project=False, slots=1):
        folder=Path(self.enterContext(tempfile.TemporaryDirectory()))
        project,cfg=fixture(folder)
        spec=dialogue.read(project/'design.json')
        descriptors = spec['routing']['profiles']
        if pause:
            old = 'tools.check_supervision47:offline'
            adapter = 'tests.test_resource49:hold_fixture'
            cfg.write_text(cfg.read_text().replace(old, adapter, 1))
            config=dict(kind='custom', model='signals', adapter=adapter)
            descriptors['signals']=routing.describe(config,descriptors['signals']['trial_skills'])
            spec['capacity']['profiles']['signals']['fingerprint']=descriptors['signals']['fingerprint']
        project_id=self.group + ('_other' if other_project else '')
        spec['management']=dict(project_id=project_id, roster={k:'core' for k in descriptors},
                                resource=dict(self.device,slots=slots))
        (project/'design.json').write_text(json.dumps(spec))
        run=folder/'run'
        self.assertEqual(dialogue.begin(run,project)['status'],'AWAITING_CONFIRMATION')
        dialogue.respond(run,'yes',fixture=True)
        return run,cfg

    def test_cross_mission_hold_and_resume_preserve_ticket_and_budget(self):
        first, first_cfg = self.start(pause=True)
        second, cfg = self.start(other_project=True)
        q = Queue(second/'run.db')
        args = Namespace(command='supervise', run=second, config=cfg, manager=None, task='a')
        with patch.dict(os.environ, {'AURA_TEST_RESOURCE49':str(first.parent)}), ThreadPoolExecutor(1) as pool:
            job = pool.submit(run_wave,first,None,routing_file=first_cfg,task_id='a')
            try:
                end = time.monotonic() + 8
                while not (first.parent/'started').exists():
                    self.assertLess(time.monotonic(), end)
                    time.sleep(.02)
                with patch.object(cli,'output') as emit:
                    self.assertEqual(cli.parallel(args),1)
                report = emit.call_args.args[0]
                self.assertEqual(report['outcomes'], {'a':'RESOURCE_BUSY'})
                case, = report['supervision']['recovery']['cases']
                self.assertEqual((case['owner'],case['cause'],case['alternative_reason']),
                                 ('programme','RESOURCE_BUSY','WAIT_FOR_RESOURCE'))
                state=q.snapshot()
                ticket=state['tasks']['a']['ticket']
                self.assertNotIn('worker',state['tasks']['a'])
                self.assertFalse(any(e['action']=='PICKUP' for e in state['events']))
                self.assertFalse((second/'receipts/a-1.json').exists())
            finally:
                (first.parent/'resume').touch()
            self.assertEqual(job.result(), {'a':'AWAITING_INSPECTION'})
        self.assertEqual(run_wave(second,None,routing_file=cfg,task_id='a'), {'a':'AWAITING_INSPECTION'})
        self.assertEqual(run_wave(second,None,routing_file=cfg,task_id='a'), {})
        pickups=[e['ticket'] for e in q.snapshot()['events'] if e['action']=='PICKUP']
        self.assertEqual(pickups, [ticket])

    def test_occupied_member_does_not_block_different_idle_member(self):
        run,cfg = self.start(slots=2)
        with resource.admission(dict(self.team, roster={'signals':'core'},
                                     resource=dict(self.device, slots=2)), 'signals'):
            result = run_wave(run,None,routing_file=cfg)
            self.assertEqual(result, {'a':'RESOURCE_BUSY','b':'AWAITING_INSPECTION'})
        self.assertEqual(run_wave(run,None,routing_file=cfg), {'a':'AWAITING_INSPECTION'})
