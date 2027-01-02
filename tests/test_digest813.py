"""Release checks for the observation register and independent control cases."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from copy import deepcopy

from aura import knowledge, workforce
from tools import research_register as register, mutation813, qualify813, digest813_checks


class Digest(TestCase):
    def test_record_and_sources(self):
        d=register.read()
        self.assertEqual(register.render(d),register.MARKDOWN.read_text())
        self.assertEqual(len({x['link'] for x in d['entries'] if 'arxiv.org/abs/' in x['link']}),4)
        self.assertTrue(all('2027-01-01' in register.lesson(d,x)[0] for x in d['entries']))

    def test_second_digest_is_separate_and_replayable(self):
        source, output = register.REGISTERS['002']
        doc = register.read(source)
        self.assertEqual(register.render(doc), output.read_text())
        self.assertEqual(doc['reviewed'], '2027-01-02')
        self.assertEqual(len(doc['entries']), 5)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'lessons.sqlite'
            workforce.create(path)
            register.stage(path, register.read())
            self.assertEqual(register.stage(path, doc), 5)
            self.assertEqual(register.stage(path, doc), 0)

    def test_no_silent_publication_duplicate_or_rewrite(self):
        doc=register.read()
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'trial.sqlite'
            workforce.create(path)
            self.assertEqual(register.stage(path,doc),len(doc['entries']))
            self.assertEqual(register.stage(path,doc),0)
            changed=deepcopy(doc)
            changed['entries'][0]['gap']='Change scope after staging.'
            with self.assertRaisesRegex(ValueError,'conflict'):
                register.stage(path,changed)
            with workforce.connection(path) as db:
                snap=knowledge.snapshot(db,register.SCOPE)
                self.assertEqual(snap['private'],[])
                self.assertEqual(snap['public'],[])
                self.assertEqual(len(knowledge.history(db,register.SCOPE,'D001-01')),1)

    def test_reference_labels_and_no_output_reuse(self):
        result=mutation813.check()
        self.assertEqual(result['reused_output']['verdict'],'FAIL')
        self.assertEqual(result['capped_offset'],dict(computed=2,recorded=2))

    def test_panels_have_no_provider_or_budget(self):
        plan=qualify813.prepare()
        self.assertEqual(plan['live_status'],'NOT_RUN')
        self.assertIsNone(plan['live_success_rate'])
        self.assertEqual([len(p['assignments']) for p in plan['panels']],[10,10])
        self.assertEqual(plan['twenty_task_budget']['authorized_microusd'],0)
        self.assertEqual(plan['twenty_task_budget']['maximum_microusd'],7208960)
        self.assertEqual(plan['ten_task_budget']['maximum_microusd'],3604480)

    def test_role_boundaries(self):
        for task in qualify813.tasks.public_tasks():
            task.update(secret='private',cause='forbidden',reviewer='forbidden')
            task['public']['answer_key']='forbidden'
            for stage in ('diagnose','repair'):
                p=qualify813.packet(task,stage)
                self.assertNotIn('forbidden',str(p))
                self.assertNotIn('private',str(p))
                self.assertEqual('probes' in p['task'],stage=='diagnose')
                self.assertEqual('rival' in p['task'],stage=='diagnose')
            with self.assertRaises(ValueError):
                qualify813.packet(task,'dispatch')

    def test_bad_controls_and_broken_submissions(self):
        trial=digest813_checks.run()
        self.assertEqual(trial['bad_references_rejected'],20)
        self.assertEqual(trial['bad_starters_rejected'],20)
        self.assertEqual(trial['protocol']['missed'],[])
