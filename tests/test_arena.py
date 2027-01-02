"""Use a complementary pair and a clean solo control in two miniature projects."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import arena as a
from aura.engineering import ROOT, digest


NAMES = ['low', 'mid', 'high', 'total']


def implementation(factor, slots='ABCD', wrong=''):
    snippets = [f'def {label}(x): return x*{factor+i+int(k in wrong)}'
                for i,(k,label) in enumerate(zip('ABC',NAMES))]
    snippets.append('def total(x): return low(x)+mid(x)+high(x)')
    return '\n'.join(b for k,b in zip('ABCD',snippets) if k in slots)+'\n'


def projects(root):
    plan = dict(campaign='a-b', baseline='fixed', cases=[], max_ms=100, max_bytes=2000)
    for n,name in enumerate(('east','west'), 2):
        plan['cases'].append(dict(case=name,cohort=name,names=NAMES,split=['AB','CD']))
        folder = root/name
        for group in ('public','private'):
            (folder/group).mkdir(parents=True)
        (folder/'public/brief.md').write_text(f'Scale by {n}, {n+1}, {n+2} and sum.')
        (folder/'private/reference.py').write_text(implementation(n))
        for path,x in [('public/test_public.py',1), ('private/test_hidden.py',-2),
                       ('private/test_join.py',5)]:
            module = 'import unittest, solution\n'
            for k,label,value in zip('ABCD',NAMES,[n,n+1,n+2,3*n+3]):
                if x==5 and k!='D':
                    continue
                module += (f'class {k}(unittest.TestCase):\n    def test_{label}(self):\n'
                           f'        self.assertEqual(solution.{label}({x}),{x*value})\n')
            (folder/path).write_text(module)
    return plan


def ballot():
    return json.dumps({s:dict(pick='tie',why='Two similar attempts') for s in a.SLOTS})


def answers(root, reg):
    rows = {}
    for n, name in enumerate(('east','west'),2):
        entries = rows[name] = {}
        for i,stage in enumerate(a.STAGES):
            parents = {k:entries[k] for k in a.PARENTS.get(stage,())}
            task = a.issue(root,reg,name,stage,expected=reg['study_id'],parents=parents)
            if stage=='planner':
                body = json.dumps(dict(groups=['BC','AD'], why='Balance the three scaling functions.'))
            elif stage.startswith('judge'):
                body = ballot()
            else:
                body = implementation(n, task['slots'], {'x':'B','y':'A','author':'C'}.get(stage,''))
            worker = name+'-'+('author' if stage=='revision' else stage)
            entries[stage] = a.receipt(task,body,expected=task['packet_id'],worker=worker,
                                       start_ns=(i+1)*1000000, end_ns=(i+2)*1000000)
    return rows


class ArenaTests(unittest.TestCase):
    def simulate(self, source, suite):
        # Deliberately simple unit double. The CLI test below uses real isolated execution.
        tags = 'D' if 'total(5)' in suite else 'ABCD'
        return {f'test_hidden.{s}.one': 'return None' not in source for s in tags}

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.plan = projects(self.root)
        self.trace = self.enterContext(patch.object(a.fault_trace, 'trace_solution',
                                                    side_effect=self.simulate))
        self.reg = a.freeze(self.root,self.plan,trusted=True)
        self.rows = answers(self.root,self.reg)
        self.trace.reset_mock()

    def options(self):
        return dict(study_id=self.reg['study_id'],evidence_id=digest(self.rows),trusted=True)

    def select(self, **flags):
        return a.select(self.root,self.reg,self.rows,**{**self.options(), **flags})

    def score(self, selection=None):
        return a.score(self.root,self.plan,self.reg,self.rows,**self.options(),
                       selection_id=selection or self.select()['selection_id'])

    def alter(self, stage, **values):
        entry = self.rows['east'][stage]
        entry.update(values)
        entry.pop('receipt_id')
        entry['receipt_id']=digest(entry)

    def test_anonymous_judges_see_opposite_orders(self):
        entries = self.rows['east']
        parents = {k:entries[k] for k in ('x','y')}
        tasks = [a.issue(self.root,self.reg,'east',k,expected=self.reg['study_id'],parents=parents)
                 for k in ('judge1','judge2')]
        self.assertEqual(tasks[0]['first'],tasks[1]['second'])
        self.assertNotEqual(tasks[0]['first'],tasks[0]['second'])
        for task in tasks:
            self.assertFalse({'worker','reference','join','hidden','split','controls'} & set(task))
            self.assertNotIn('east-x',json.dumps(task))
        self.assertEqual(tasks[0]['parents'],tasks[1]['parents'][::-1])

    def test_ties_retain_whole_function_provenance(self):
        item = self.select()['cases']['east']
        self.assertEqual(item['split'],['BC','AD'])
        self.assertEqual(item['choice']['owners'],dict(A='x',B='y',C='x',D='y'))
        for entry in item['origins'].values():
            self.assertEqual(entry['receipt'],self.rows['east'][entry['owner']]['receipt_id'])
        self.assertEqual(set(item['initial']),{'author','x','y'})

    def test_wrong_campaign_id_does_not_collapse_punctuation(self):
        # Paperclip's hiring journey at a0f09c67 checks exact delegation identities.
        plan = dict(self.plan, campaign='ab')
        self.reg = a.freeze(self.root,plan,trusted=True)
        self.trace.reset_mock()
        with self.assertRaisesRegex(ValueError,'issued task'):
            self.select()
        self.trace.assert_not_called()

    def test_missing_losing_candidate_is_not_a_smaller_contest(self):
        del self.rows['west']['x']
        with self.assertRaises(ValueError):
            self.select()
        self.trace.assert_not_called()

    def test_arm_swap_even_for_same_split(self):
        left = self.rows['east']
        left['one'],left['right'] = left['right'],left['one']
        with self.assertRaises(ValueError):
            self.select()

    def test_exact_evidence_and_approval_before_running(self):
        for override in [dict(trusted=1),dict(study_id='bad'),dict(evidence_id='bad')]:
            with self.assertRaises(ValueError):
                self.select(**override)
        self.trace.assert_not_called()

    def test_every_case_file_checked_first(self):
        (self.root/'west/private/test_join.py').write_text('changed')
        with self.assertRaisesRegex(ValueError,'changed'):
            self.select()
        self.trace.assert_not_called()

    def test_pin_before_hidden_scores(self):
        with self.assertRaises(ValueError):
            self.score('stale')
        self.assertTrue(all('total(1)' in call.args[1] for call in self.trace.call_args_list))

    def test_cannot_decide_a_split_after_receiving_the_implementation(self):
        self.alter('planner',body=json.dumps(dict(groups=['AB','CD'],why='changed')))
        with self.assertRaises(ValueError):
            self.select()

    def test_task_ordering_and_actors(self):
        original = deepcopy(self.rows)
        for role, values in [('judge1',dict(start_ns=1)), ('one',dict(start_ns=1)),
                             ('revision',dict(worker='somebody')),
                             ('judge2',dict(worker='Ｅast-X')), ('two',dict(worker='west-y'))]:
            self.rows = deepcopy(original)
            self.alter(role,**values)
            with self.assertRaises(ValueError):
                self.select()
        self.trace.assert_not_called()

    def test_all_elapsed_time_counts_even_when_parallel(self):
        self.alter('judge2', start_ns=10000000, end_ns=11000000)
        self.alter('judge1', end_ns=107000000)
        exact = self.score()['cases']['east']['marks']['arena']
        self.assertEqual(exact['cost']['worker_ms'],100)
        self.assertTrue(exact['solved'])
        self.alter('judge1', end_ns=107000001)
        report = self.score()
        marks = report['cases']['east']['marks']
        self.assertTrue(marks['arena']['clean'])
        self.assertFalse(marks['arena']['solved'])
        self.assertTrue(marks['arena']['cost']['over'])
        self.assertEqual(report['pairs']['arena_vs_solo']['losses'],1)

    def test_payload_includes_reviewers_losers_and_planner(self):
        chosen = self.select()['cases']['east']
        for arm,roles in a.ROLES.items():
            cost = chosen['costs'][arm]
            self.assertEqual(cost['worker_ms'],len(roles))
            self.assertEqual(cost['bytes'],sum(len(self.rows['east'][r]['body'].encode()) for r in roles))
        self.alter('judge2',body=ballot()+' '*2000)
        self.assertFalse(self.score()['cases']['east']['marks']['arena']['solved'])

    def test_input_mutation_between_validation_and_execution_has_no_effect(self):
        selection = self.select()['selection_id']
        def mutate(source, suite):
            (self.root/'west/private/test_hidden.py').write_text('changed')
            return self.simulate(source,suite)
        self.trace.side_effect=mutate
        self.assertTrue(self.score(selection)['ranked'])

    def test_invalid_submission_retained_never_ranked(self):
        task = a.issue(self.root,self.reg,'east','left',expected=self.reg['study_id'],parents={})
        bad = a.receipt(task,'def low(:',expected=task['packet_id'],worker='invalid',
                        start_ns=1,end_ns=2)
        self.assertEqual(bad['status'],'HOLD')
        self.rows['east']['left'] = bad
        result = self.score()
        self.assertFalse(result['ranked'])
        self.assertNotIn('pairs',result)
        self.assertEqual(result['cases']['east']['marks']['baseline']['rejected'],['left'])
        self.assertTrue(result['cases']['west']['marks']['baseline']['solved'])

    def test_malformed_ballot_fails_closed(self):
        parents = {k:self.rows['east'][k] for k in ('x','y')}
        task = a.issue(self.root,self.reg,'east','judge1',expected=self.reg['study_id'],parents=parents)
        bad = a.receipt(task,'{"A": 1, "A": 2}',expected=task['packet_id'],worker='voter',
                        start_ns=10500000,end_ns=11000000)
        self.rows['east']['judge1'] = bad
        result = self.score()
        self.assertFalse(result['ranked'])
        self.assertIsNone(result['cases']['east']['choice'])

    def test_rejected_plan_cannot_spawn_children(self):
        task = a.issue(self.root,self.reg,'east','planner',expected=self.reg['study_id'],parents={})
        plan = a.receipt(task,'{"groups":["AB","BD"],"why":"overlap"}',
                         expected=task['packet_id'],worker='p',start_ns=1,end_ns=2)
        with self.assertRaisesRegex(ValueError,'rejected parent'):
            a.issue(self.root,self.reg,'east','one',expected=self.reg['study_id'],parents={'planner':plan})

    def test_only_whole_set_leads_count(self):
        rows = [dict(cohort=group,marks={'arena':dict(solved=x),'solo':dict(solved=y)})
                for group,x,y in [('a',True,False),('b',True,False),('b',False,True)]]
        self.assertFalse(a._compare(rows,'arena','solo')['leads_each'])
        self.assertTrue(a._compare(rows[:-1],'arena','solo')['leads_each'])

    def test_new_cohorts_and_positive_limits(self):
        for values in [dict(max_ms=True),dict(max_bytes=0),dict(baseline='guess'),dict(campaign='')]:
            with self.assertRaises(ValueError):
                a.freeze(self.root,dict(self.plan,**values),trusted=True)
        for key,target in [('cohort','east'),('split',['AA','CD']),('names',NAMES[:3])]:
            plan = deepcopy(self.plan)
            plan['cases'][1][key]=target
            with self.assertRaises(ValueError):
                a.freeze(self.root,plan,trusted=True)

    def test_join_check_that_ignores_a_helper(self):
        def ignore(source,suite):
            if 'total(5)' in suite and source.count('return None')==1:
                return {'test_hidden.D.one':True}
            return self.simulate(source,suite)
        self.trace.side_effect = ignore
        with self.assertRaisesRegex(ValueError,'ignored'):
            a.freeze(self.root,self.plan,trusted=True)

    def test_equal_totals_cannot_hide_a_different_public_failure(self):
        phase = False
        def varied(source, suite):
            result = self.simulate(source,suite)
            result['test_hidden.A.one'] = phase
            result['test_hidden.A.two'] = not phase
            return result
        self.trace.side_effect = varied
        self.reg['cases']['east']['controls']['public']['test_hidden.A.two'] = False
        self.reg['cases']['west']['controls']['public']['test_hidden.A.two'] = False
        self.reg.pop('study_id')
        self.reg['study_id'] = digest(self.reg)
        self.rows = answers(self.root, self.reg)
        before = self.select()
        phase = True
        after = self.select()
        self.assertEqual(before['cases']['east']['public'],after['cases']['east']['public'])
        self.assertNotEqual(before['selection_id'],after['selection_id'])
        with self.assertRaisesRegex(ValueError,'retained pin'):
            self.score(before['selection_id'])


class ArenaCli(unittest.TestCase):
    def cli(self, *args, code=0):
        run = subprocess.run([sys.executable,'-BS','-m','aura','arena',*args],cwd=ROOT,
                             capture_output=True,text=True,timeout=90)
        self.assertEqual(run.returncode,code,run.stderr)
        if code != 2:
            return json.loads(run.stdout)

    def test_complementary_defects_and_immutable_records(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        plan, registry, records = (root/f'{n}.json' for n in ('plan','registry','records'))
        plan.write_text(json.dumps(projects(root)))
        self.cli('freeze',root,plan,code=2)
        reg = self.cli('freeze',root,plan,'--output',registry,'--trusted-code')
        self.cli('freeze',root,plan,'--output',registry,'--trusted-code',code=2)
        entries = answers(root,reg)
        records.write_text(json.dumps(entries))
        pins = ['--study-id',reg['study_id']]
        parents, packet = root/'parents.json', root/'packet.json'
        parents.write_text(json.dumps({k:entries['west'][k] for k in ('x','y')}))
        task = self.cli('issue',root,registry,'west','judge1',*pins,'--parents',parents,
                        '--parents-id',self.cli('seal',parents)['evidence_id'],'--output',packet)
        bad = root/'malformed.txt'
        bad.write_text('invalid ballot')
        held = self.cli('record',packet,bad,'--packet-id',task['packet_id'],'--worker','judge',
                        '--start-ns','10','--end-ns','12',code=1)
        self.assertEqual((held['status'],held['body']),('HOLD',bad.read_text()))
        args = [registry,records,*pins,'--evidence-id',self.cli('seal',records)['evidence_id'],
                '--trusted-code']
        chosen = self.cli('select',root,*args)
        report = self.cli('score',root,plan,*args,'--selection-id',chosen['selection_id'])
        self.assertTrue(report['ranked'])
        self.assertFalse(report['pairs']['arena_vs_solo']['leads_each'])
        for name, item in report['cases'].items():
            self.assertEqual(item['choice']['owners'],dict(A='x', B='y', C='x', D='y'))
            self.assertTrue(all(not item['marks'][k]['clean'] for k in ('author','x','y')))
            self.assertTrue(all(item['marks'][k]['solved'] for k in a.ROLES))
            source = chosen['cases'][name]
            self.assertNotIn(source['sources']['arena'],source['initial'].values())
