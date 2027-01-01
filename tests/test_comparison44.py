"""Exercise the v0.4.4 pipeline on a toy counter. No inference or DMA solutions."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aura.dialogue import read
from aura.engineering import digest
from tools import compare44 as trial
from tests.test_paired_model import GUIDE

RIGHT = 'def increment(n):\n    return n+1\n'
WRONG = 'def increment(n):\n    return 3\n'


def write_fixture(project):
    (project/'base').mkdir(parents=True)
    (project/'public').mkdir()
    (project/'private').mkdir()
    (project/'mission.json').write_text(json.dumps(dict(goal='Increment a counter.',
                                                       tasks=[dict(module='inc',id='a',needs=[])])))
    (project/'brief_inc.md').write_text('Increment any integer by one.')
    (project/'base/inc.py').write_text('def increment(n):\n    return 0\n')
    for file, n in [('public/test_inc.py',2),('private/test_inc.py',7),
                    ('private/test_integrated.py',9)]:
        (project/file).write_text('import unittest\nfrom inc import increment\n'
                                  'class Example(unittest.TestCase):\n'
                                  f'    def test_n(self): self.assertEqual(increment({n}),{n+1})\n')


def fake(profile,body,role,deadline):
    reply=GUIDE if role=='manager' else {'inc.py':RIGHT}
    return dict(name=role,request=body,state='RECEIVED',elapsed=2.,
                response=dict(model=profile['model'],prompt_eval_count=100,prompt_eval_cached_count=0,
                              eval_count=60,done=True,done_reason='stop',
                              message=dict(role='assistant',content=json.dumps(reply))))


class Comparison(unittest.TestCase):
    def setUp(self):
        base=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source,self.root=base/'project',base/'run'
        write_fixture(self.source)
        self.input=(self.source,self.root)
        self.scope=digest(trial.preview(self.source))
        self.enterContext(patch.object(trial,'runtime'))
        self.provider=self.enterContext(patch.object(trial,'timed_call',side_effect=fake))

    def lock(self):
        trial.lock(*self.input,self.scope,'yes')

    def run_arms(self):
        self.lock()
        for arm in trial.ORDER:
            trial.generate(*self.input,arm)
        return trial.handoff(*self.input)[2]

    def permit(self,files):
        for label,entry in files.items():
            trial.review(*self.input,label,digest(entry),'reviewed toy source',True)

    def test_qualified_yes_or_input_drift_cannot_start(self):
        for reply in ['yes with changes','no','proceed','']:
            with self.assertRaises(ValueError):
                trial.lock(*self.input,self.scope,reply)
        self.assertFalse(self.root.exists())
        (self.source/'private/test_inc.py').write_text('# new hidden case')
        with self.assertRaises(ValueError):
            self.lock()
        self.provider.assert_not_called()

    def test_existing_approval_and_both_arms_required(self):
        self.lock()
        with self.assertRaises((ValueError,FileNotFoundError)):
            trial.generate(*self.input,'guided')
        self.provider.assert_not_called()
        trial.generate(*self.input,'solo')
        with self.assertRaises((ValueError,FileNotFoundError)):
            trial.handoff(*self.input)
        self.assertFalse((self.root/'inspection').exists())
        for action in [self.lock, lambda:trial.generate(*self.input,'solo')]:
            with self.assertRaises((ValueError,FileExistsError)):
                action()
        self.provider.assert_called_once()

    def test_hidden_drift_during_manager_stops_engineering(self):
        self.lock()
        trial.generate(*self.input,'solo')
        def drift(*args):
            (self.source/'private/test_inc.py').write_text('# changed during inference')
            return fake(*args)
        self.provider.side_effect=drift
        with self.assertRaises(ValueError):
            trial.generate(*self.input,'guided')
        self.assertEqual(self.provider.call_count,2)
        self.assertFalse((self.root/'guided/engineer.reserved').exists())

    def test_irreversible_reservation_after_crash(self):
        self.lock()
        self.provider.side_effect=RuntimeError('lost transport')
        with self.assertRaises(RuntimeError):
            trial.generate(*self.input,'solo')
        with self.assertRaises(FileExistsError):
            trial.generate(*self.input,'solo')
        self.provider.assert_called_once()

    def test_exact_reviews_before_all_execution(self):
        files=self.run_arms()
        self.assertEqual(sorted(files),['cedar','maple'])
        with self.assertRaises(ValueError):
            trial.review(*self.input,'cedar','unrelated','inspected',True)
        trial.review(*self.input,'cedar',digest(files['cedar']),'decline',False)
        with patch.object(trial,'run_suite') as execute:
            with self.assertRaises(FileNotFoundError):
                trial.grade(*self.input,trusted=True)
            execute.assert_not_called()
        trial.review(*self.input,'maple',digest(files['maple']),'accept',True)
        path=self.root/'reviews/cedar.json'
        path.write_text(json.dumps(dict(read(path),accepted=True)))
        with patch.object(trial,'run_suite',return_value={}) as execute:
            with self.assertRaises((ValueError,KeyError)):
                trial.grade(*self.input,trusted=True)
            execute.assert_not_called()

    def test_replay_and_wrong_source_refused(self):
        files=self.run_arms()
        self.permit(files)
        with self.assertRaises(ValueError):
            trial.grade(*self.input)
        result=trial.grade(*self.input,trusted=True)
        self.assertEqual(result['result'],'BOTH_PASS')
        self.assertEqual(result,trial.grade(*self.input,trusted=True))
        self.assertEqual(result['arms']['guided']['measured']['combined_tokens'],320)
        self.assertEqual(self.provider.call_count,3)
        (self.root/'inspection/maple.json').write_text('{}')
        with self.assertRaises(ValueError):
            trial.grade(*self.input,trusted=True)

    def test_frozen_bad_manager_output_has_no_fallback(self):
        def altered(*args):
            call=fake(*args)
            if call['name']=='manager':
                call['response']['done_reason']='length'
            return call
        self.provider.side_effect=altered
        files=self.run_arms()
        self.assertEqual(self.provider.call_count,2)
        self.assertEqual(len(files),1)
        self.permit(files)
        result=trial.grade(*self.input,trusted=True)
        self.assertEqual(result['result'],'INCONCLUSIVE')
        self.assertEqual(result['arms']['guided']['measured']['output_tokens'],60)

    def test_public_success_does_not_hide_failure(self):
        def alternate(*args):
            call=fake(*args)
            if args[0]['max_tokens']==768:
                call['response']['message']['content']=json.dumps({'inc.py':WRONG})
            return call
        self.provider.side_effect=alternate
        self.permit(self.run_arms())
        result=trial.grade(*self.input,trusted=True)
        self.assertEqual(result['result'],'GUIDED')
        self.assertEqual([r['status'] for r in result['arms']['solo']['tests'].values()],
                         ['PASS','FAIL','FAIL'])

    def test_altered_meter_cannot_reveal_or_grade(self):
        files=self.run_arms()
        self.permit(files)
        path=self.root/'guided/engineer.json'
        call=read(path)
        call['response']['eval_count']+=1
        path.write_text(json.dumps(call))
        with self.assertRaises(ValueError):
            trial.grade(*self.input,trusted=True)

    def test_guided_template_change_invalidates_approval(self):
        self.lock()
        with patch.object(trial.model,'guided', side_effect=lambda p,r:dict(p,brief='Different instructions')):
            with self.assertRaises(ValueError):
                trial.generate(*self.input,'solo')
        self.provider.assert_not_called()

    def test_runner_error_cannot_create_a_winner(self):
        self.permit(self.run_arms())
        actual=trial.run_suite
        def failing(source,tests):
            if 'increment(7)' in next(iter(tests.values())) and failing.once:
                failing.once=False
                return dict(status='ERROR',runner_exit=1,source=digest(source),suite=digest(tests))
            return actual(source,tests)
        failing.once=True
        with patch.object(trial,'run_suite',side_effect=failing):
            report=trial.grade(*self.input,trusted=True)
        self.assertEqual(report['result'],'INCONCLUSIVE')
        self.assertEqual(report['arms']['solo']['grade'],'NOT_TESTED')

    def test_mismatched_runner_source_refused(self):
        self.permit(self.run_arms())
        actual=trial.run_suite
        with patch.object(trial,'run_suite',side_effect=lambda *a:dict(actual(*a),source='unrelated')):
            with self.assertRaises(ValueError):
                trial.grade(*self.input,trusted=True)

    def test_timeout_and_missing_usage_are_never_ranked(self):
        for failure in ('TIMEOUT','UNVERIFIED_METER'):
            with self.subTest(failure=failure):
                self.root=self.root.parent/failure
                self.input=(self.source,self.root)
                def interrupted(*args):
                    entry=fake(*args)
                    if args[0]['max_tokens']==768:
                        if failure=='TIMEOUT':
                            del entry['response']
                            entry.update(state='TIMEOUT',elapsed=600.)
                        else:
                            del entry['response']['eval_count']
                    return entry
                self.provider.side_effect=interrupted
                self.permit(self.run_arms())
                result=trial.grade(*self.input,trusted=True)
                self.assertEqual(result['result'],'INCONCLUSIVE')
                self.assertEqual(result['arms']['solo']['state'],failure)
                self.assertIsNone(result['arms']['solo']['measured'])
                self.assertEqual(result['arms']['guided']['grade'],'PASS')

    def test_refused_source_is_not_executed(self):
        files=self.run_arms()
        for name,source in files.items():
            trial.review(*self.input,name,digest(source),'do not execute',False)
        with patch.object(trial,'run_suite') as suite:
            result=trial.grade(*self.input,trusted=True)
            suite.assert_not_called()
        self.assertEqual(result['result'],'INCONCLUSIVE')

    def test_edited_approval_never_contacts_provider(self):
        self.lock()
        file=self.root/'approval.json'
        approval=read(file)
        approval['scope']['caps']['seconds']+=1
        file.write_text(json.dumps(approval))
        with self.assertRaises(ValueError):
            trial.generate(*self.input,'solo')
        self.provider.assert_not_called()


class Runtime(unittest.TestCase):
    def test_unexpected_runtime_manifest_or_resident_cache(self):
        tags={'models':[dict(name=trial.model.MODEL,digest=trial.model.MANIFEST)]}
        version={'version':trial.model.RUNTIME}
        for sequence in [[{'version':'other'}], [version,{'models':[]}], [version,tags,tags]]:
            with patch.object(trial,'inventory',side_effect=sequence), self.assertRaises(ValueError):
                trial.runtime(polls=1)
        with patch.object(trial,'inventory',side_effect=[version,tags,{'models':[]}]):
            trial.runtime()

        with patch.object(trial,'inventory',side_effect=[version,tags,tags,{'models':[]}]), \
                patch.object(trial.time,'sleep') as pause:
            trial.runtime()
            pause.assert_called_once()
