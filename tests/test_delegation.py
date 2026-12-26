from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest

from aura.__main__ import main
from aura.engineering import ROOT
from aura.lead import review
from aura.organisation import assemble


class Delegation(unittest.TestCase):
    def setUp(self):
        self.plan=json.loads((ROOT/'docs/lead-example.json').read_text())

    def result(self,cap=2):
        return review('Repair the capture modules.',self.plan,cap,None)['delegation']

    def test_one_slot_retains_two_owners(self):
        info=self.result(1)
        self.assertEqual(info['first_after_confirmation'],['size'])
        self.assertEqual(info['waiting_for_capacity'],['period'])
        self.assertEqual(info['waiting_for_dependencies'],[])
        self.assertEqual(info['peak_builders'],1)
        self.assertEqual(set(info['assignments']),{'size','period'})
        self.assertEqual(info['assignments']['period']['owner'],'engineer-period')
        self.assertEqual(info['assignments']['period']['reviewer'],'quality')

    def test_two_slots_do_not_remove_dependency(self):
        self.plan['tasks'][1]['needs']=['size']
        info=self.result()
        self.assertEqual(info['first_after_confirmation'],['size'])
        self.assertEqual(info['waiting_for_capacity'],[])
        self.assertEqual(info['waiting_for_dependencies'],['period'])
        self.assertEqual(info['assignments']['size']['successors'],['period'])
        self.assertEqual(info['assignments']['period']['requires_verified'],['size'])
        self.assertEqual(info['peak_builders'],1)
        self.assertEqual(info['integration_reviewer'],'quality')

    def test_independent_assignments(self):
        info=self.result()
        self.assertEqual(info['first_after_confirmation'],['size','period'])
        self.assertEqual(info['peak_builders'],2)
        self.assertEqual(info['interface_owner'],'engineering')
        self.assertEqual(info['assignments']['size']['files'],['pcm_size.py'])
        self.assertFalse(info['dispatched'])

    def test_single_assignment_no_extra_manager(self):
        self.plan['tasks'].pop()
        info=self.result()
        self.assertEqual(info['interface_owner'],'chief')
        self.assertEqual(info['assignments']['size']['manager'],'chief')

    def test_fan_in_needs_every_parent(self):
        self.plan['tasks'].append(dict(id='summary',module='capture_summary',needs=['size','period'],
                                      brief='Summarise both results',minutes=[1,3]))
        info=self.result(3)
        self.assertEqual(info['waiting_for_dependencies'],['summary'])
        self.assertEqual(info['assignments']['summary']['requires_verified'],['size','period'])
        self.assertEqual(info['first_after_confirmation'],['size','period'])

    def test_unresolved_question_never_suggests_start(self):
        self.plan['questions']={'rate':dict(ask='Which rate?')}
        info=self.result()
        self.assertFalse(info['first_after_confirmation'])
        self.assertEqual(info['unresolved'],['rate'])
        self.assertFalse(info['dispatched'])

    def test_recursive_managers_ignore_parallel_limit(self):
        self.plan['tasks']=[dict(id=f't{i}',module=f'm{i}',needs=[],brief='Single owner',minutes=[1,3])
                            for i in range(12)]
        info=self.result(4)
        tree=assemble(info['assignments'])
        self.assertEqual(len(info['first_after_confirmation']),4)
        for name,task in info['assignments'].items():
            self.assertEqual(task['manager'],tree['assignments'][name]['manager'])
            self.assertNotEqual(task['owner'],task['reviewer'])

    def test_cli_response_preserves_owner_lock(self):
        def cli(*args):
            out=io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(list(map(str,args))),0)
            return json.loads(out.getvalue())
        with tempfile.TemporaryDirectory() as folder:
            run=Path(folder)/'conversation'
            self.assertFalse(cli('new',run,ROOT/'examples/capture_recovery')['delegation']['first_after_confirmation'])
            after=cli('reply',run,'2')
            self.assertEqual(after['delegation'],cli('status',run)['delegation'])
            self.assertEqual(len(after['delegation']['first_after_confirmation']),2)
            paused=cli('reply',run,'No')
            self.assertTrue(paused['delegation']['requires_revision'])
            self.assertFalse(paused['delegation']['first_after_confirmation'])
            self.assertFalse((run/'run.db').exists())
            self.assertFalse((run/'outbox').exists())
