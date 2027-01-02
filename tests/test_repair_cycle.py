"""Public repair-cycle checks using a deterministic, non-executing adapter."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from aura.engineering import digest
from aura.repair_cycle import attempt, review


SOURCE = 'def magnitude(x):\n    if x >= 0:\n        return x\n    return +x\n'
FIXED = SOURCE.replace('return +x', 'return -x')
REGRESSION = FIXED.replace('return x', 'return x or 1')
NOTE = 'Negate the negative branch and keep zero unchanged.'


def observe(files, inputs):
    """Model just the fixture functions without loading submitted Python."""
    lines = files['size.py'].splitlines()
    rows = {}
    for name, x in inputs.items():
        line = 3 if x >= 0 else 4
        value = {'return x': x, 'return x or 1': x or 1,
                 'return +x': x, 'return -x': -x}[lines[line - 1].strip()]
        rows[name] = dict(actual=value, lines=[2, line])
    return rows


def diagnose(request):
    return dict(line=4, operation=request['source'].splitlines()[3],
                cause='Unary plus preserves a negative sign.', forecast=request['probe'],
                control='Positive inputs must still pass through.')


def repair(request):
    rows = request['source'].splitlines(keepends=True)
    rows[request['diagnosis']['line'] - 1] = '    return -x\n'
    return ''.join(rows)


class RepairCycleTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name) / 'trial'
        self.files = {'size.py': SOURCE, 'other.py': 'count = 1\n'}
        self.plan = dict(brief='Return the magnitude.', module='size.py', author='writer',
                         diagnostician='analyst', repairer='editor', reviewer='checker',
                         public=dict(negative=dict(input=-2, expected=2),
                                     positive=dict(input=4, expected=4)),
                         probe=dict(challenge=dict(input=-7, expected=7)),
                         private=dict(zero=dict(input=0, expected=0),
                                      unseen=dict(input=-13, expected=13)))

    def trial(self, **changes):
        options = dict(home=self.home, plan=self.plan, files=self.files, observe=observe,
                       diagnose=diagnose, repair=repair, trusted=True)
        return attempt(**{**options, **changes})

    def vote(self, report, **changes):
        options = dict(home=self.home, plan=self.plan, files=self.files, observe=observe,
                       trusted=True, reviewer='checker', expected=digest(report),
                       decision='ACCEPT', note=NOTE)
        return review(**{**options, **changes})

    def read(self, name):
        return json.loads((self.home / (name + '.json')).read_bytes())

    def test_commit_prediction_before_probe_and_only_show_workers_public_data(self):
        def measure(files, inputs):
            if 'challenge' in inputs and files == self.files:
                self.assertEqual(self.read('diagnosis')['forecast'], -7)
                self.assertFalse((self.home / 'candidate.json').exists())
            return observe(files, inputs)

        def explain(request):
            self.assertFalse((self.home / 'prediction.json').exists())
            self.assertEqual(request, dict(brief=self.plan['brief'], module='size.py',
                source=SOURCE, public=self.plan['public'], hint=None, probe=-7,
                measurements=observe(self.files, {'negative': -2, 'positive': 4})))
            return diagnose(request)

        def correct(request):
            self.assertEqual(self.read('prediction')['diagnosis'], digest(request['diagnosis']))
            expected = dict(analyst.call_args.args[0], diagnosis=self.read('diagnosis'))
            self.assertEqual(request, expected)
            return repair(request)

        analyst, editor = Mock(side_effect=explain), Mock(side_effect=correct)
        report = self.trial(observe=measure, diagnose=analyst, repair=editor)
        analyst.assert_called_once()
        editor.assert_called_once()
        self.assertEqual(report['attempts'], 1)
        self.assertEqual(report['fixed'], ['challenge', 'negative', 'unseen'])
        self.assertEqual(report['preserved'], ['positive', 'zero'])
        self.assertEqual(report['status'], 'READY_FOR_REVIEW')
        self.assertFalse((self.home / 'review.json').exists())

    def test_wrong_forecast_or_unobserved_operation_spends_attempt_without_edit(self):
        changes = [dict(forecast=-8), dict(forecast=-7.0), dict(operation='    return -x'),
                   dict(line=3, operation='        return x'), dict(line=True),
                   dict(cause=' '), dict(control='')]
        for index, fields in enumerate(changes):
            home = self.home.with_name(str(index))
            editor = Mock(side_effect=repair)
            with self.subTest(fields=fields):
                with self.assertRaises(ValueError):
                    self.trial(home=home, diagnose=lambda r: dict(diagnose(r), **fields),
                               repair=editor)
                editor.assert_not_called()
                self.assertFalse((home / 'candidate.json').exists())
                with self.assertRaises(FileExistsError):
                    self.trial(home=home)

    def test_probe_must_fail_on_the_predicted_line(self):
        def missed_line(files, inputs):
            rows = observe(files, inputs)
            if 'challenge' in rows:
                rows['challenge']['lines'] = [2]
            return rows

        editor = Mock(side_effect=repair)
        with self.assertRaises(ValueError):
            self.trial(observe=missed_line, repair=editor)
        self.plan['probe']['challenge']['expected'] = -7
        with self.assertRaises(ValueError):
            self.trial(home=self.home.with_name('passing'), repair=editor)
        editor.assert_not_called()

    def test_private_regression_holds_even_when_every_failure_was_fixed(self):
        report = self.trial(repair=lambda _: REGRESSION)
        self.assertEqual(report['status'], 'HOLD')
        self.assertEqual(report['fixed'], ['challenge', 'negative', 'unseen'])
        self.assertEqual(report['failed'], ['zero'])
        self.assertEqual(report['regressed'], ['zero'])
        with self.assertRaises(ValueError):
            self.vote(report)
        self.assertFalse((self.home / 'review.json').exists())
        self.assertNotIn('lesson', self.vote(report, decision='REJECT'))

    def test_unusable_edits_never_get_a_result_or_second_chance(self):
        for index, (edit, error) in enumerate([(SOURCE, ValueError), (self.files, ValueError),
                                               ('def broken(', SyntaxError)]):
            home = self.home.with_name(str(index))
            editor = Mock(return_value=edit)
            with self.subTest(edit=edit):
                with self.assertRaises(error):
                    self.trial(home=home, repair=editor)
                editor.assert_called_once()
                self.assertFalse((home / 'result.json').exists())
                with self.assertRaises(FileExistsError):
                    self.trial(home=home)

    def test_review_remeasures_both_sources_and_issues_a_pinned_lesson(self):
        report = self.trial()
        replay = Mock(side_effect=observe)
        vote = self.vote(report, observe=replay)
        expected = [(source, inputs) for source in (SOURCE, FIXED)
                    for inputs in ({'negative': -2, 'positive': 4}, {'challenge': -7},
                                   {'zero': 0, 'unseen': -13}) for _ in range(2)]
        self.assertEqual([(files['size.py'], inputs) for files, inputs in
                          (call.args for call in replay.call_args_list)], expected)
        self.assertEqual(vote, self.read('review'))
        self.assertEqual(vote['result'], digest(report))
        self.assertEqual(vote['decision'], 'ACCEPT')
        self.assertEqual(vote['lesson'], dict(origin=digest(SOURCE),
                                              operation='    return +x', advice=NOTE))
        self.assertEqual(vote['lesson_pin'], digest(vote['lesson']))

    def test_independent_replay_detects_changed_private_observation(self):
        report = self.trial()

        def changed(files, inputs):
            rows = observe(files, inputs)
            if 'unseen' in rows and files == self.files:
                rows['unseen']['actual'] = -14  # Still fails, but differs from the baseline.
            return rows

        with self.assertRaises(ValueError):
            self.vote(report, observe=changed)
        other = self.home.with_name('changed')
        alternate = self.trial(home=other, observe=changed)
        self.assertEqual(report['fixed'], alternate['fixed'])
        self.assertNotEqual(digest(report), digest(alternate))
        # Even a matching replacement receipt must not validate the old result pin.
        (self.home / 'baseline.json').write_bytes((other / 'baseline.json').read_bytes())
        with self.assertRaises(ValueError):
            self.vote(report, observe=changed)
        self.assertFalse((self.home / 'review.json').exists())

    def test_rejection_is_final_even_after_clean_replay(self):
        report = self.trial()
        vote = self.vote(report, decision='REJECT', note='Check the explanation again.')
        self.assertEqual(vote['decision'], 'REJECT')
        self.assertNotIn('lesson', vote)
        self.assertNotIn('lesson_pin', vote)
        with self.assertRaises(ValueError):
            self.vote(report)
        self.assertEqual(self.read('review'), vote)

    def test_worker_and_adapter_input_mutation_cannot_change_receipts(self):
        plan, files = deepcopy(self.plan), deepcopy(self.files)

        def measure(copy, inputs):
            rows = observe(copy, inputs)
            copy.clear()
            inputs.clear()
            return rows

        def explain(request):
            request['public']['negative']['expected'] = -2
            request['measurements']['negative']['lines'].clear()
            return diagnose(request)

        def correct(request):
            self.assertEqual(request['public'], plan['public'])
            self.assertEqual(request['measurements']['negative']['lines'], [2, 4])
            request['diagnosis']['cause'] = 'Changed'
            return repair(request)

        report = self.trial(observe=measure, diagnose=explain, repair=correct)
        self.assertEqual((self.plan, self.files), (plan, files))
        self.assertEqual(self.vote(report)['decision'], 'ACCEPT')

    def test_changed_receipts_and_duplicate_json_fields_block_review(self):
        report = self.trial()
        for name in ('original', 'public', 'diagnosis', 'prediction', 'baseline',
                     'candidate', 'result'):
            with self.subTest(name=name):
                path = self.home / (name + '.json')
                original = path.read_bytes()
                path.write_text(json.dumps(dict(self.read(name), extra=True)))
                with self.assertRaises(ValueError):
                    self.vote(report)
                path.write_bytes(original)
        path = self.home / 'result.json'
        path.write_text('{"attempts": 1,' + path.read_text()[1:])
        with self.assertRaises(ValueError):
            self.vote(report)
        self.assertFalse((self.home / 'review.json').exists())

    def test_replaced_module_never_reaches_replay_adapter(self):
        report = self.trial()
        files = self.read('candidate')
        files['size.py'] = REGRESSION
        (self.home / 'candidate.json').write_text(json.dumps(files))
        adapter = Mock(side_effect=observe)
        with self.assertRaises(ValueError):
            self.vote(report, observe=adapter)
        adapter.assert_not_called()

    def test_pins_review_authority_and_contract_are_required(self):
        report = self.trial()
        for changes in [dict(expected='stale'), dict(reviewer='editor'), dict(note=' '),
                        dict(trusted=1), dict(decision='approve'),
                        dict(files={**self.files, 'other.py': 'count = 2\n'}),
                        dict(plan=dict(self.plan, brief='Changed'))]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.vote(report, **changes)
        self.assertFalse((self.home / 'review.json').exists())

    def test_transfer_only_to_a_new_source_with_one_matching_operation(self):
        vote = self.vote(self.trial())
        lesson = dict(lesson=vote['lesson'], lesson_pin=vote['lesson_pin'])
        new = SOURCE.replace('magnitude', 'distance')
        ambiguous = new + 'def another(x):\n    return +x\n'
        for index, source in enumerate((new, SOURCE, ambiguous, SOURCE.replace('+x', 'x'))):
            with self.subTest(source=source):
                options = dict(home=self.home.with_name(str(index)),
                               files={'size.py': source}, **lesson)
                analyst, editor = Mock(side_effect=diagnose), Mock(side_effect=repair)
                report = self.trial(**options, diagnose=analyst, repair=editor)
                self.assertEqual(report['hint_supplied'], source == new)
                expected = NOTE if source == new else None
                for worker in (analyst, editor):
                    self.assertEqual(worker.call_args.args[0]['hint'], expected)
                self.assertFalse((options['home'] / 'review.json').exists())
                if source == new:
                    with self.assertRaises(ValueError):
                        self.vote(report, home=options['home'], files=options['files'])
                    # The same advice from another source has a different identity.
                    substitute = dict(vote['lesson'], origin=digest(SOURCE + '\n'))
                    with self.assertRaises(ValueError):
                        self.vote(report, **dict(options, lesson=substitute,
                                                 lesson_pin=digest(substitute)))
                    self.assertEqual(self.vote(report, **options)['decision'], 'ACCEPT')

    def test_lesson_can_guide_a_worker_without_carrying_approval(self):
        vote = self.vote(self.trial())
        files = {'size.py': SOURCE + '\n'}

        def apply_advice(request):
            return repair(request) if request['hint'] == NOTE else REGRESSION

        control = self.trial(home=self.home.with_name('control'), files=files, repair=apply_advice)
        self.assertEqual(control['status'], 'HOLD')
        home = self.home.with_name('guided')
        guided = self.trial(home=home, files=files, repair=apply_advice,
                            lesson=vote['lesson'], lesson_pin=vote['lesson_pin'])
        self.assertEqual(guided['status'], 'READY_FOR_REVIEW')
        self.assertFalse((home / 'review.json').exists())

    def test_missing_or_altered_lesson_does_not_start_a_trial(self):
        vote = self.vote(self.trial())
        home = self.home.with_name('transfer')
        for lesson, pin in [(None, vote['lesson_pin']), (vote['lesson'], None),
                            (dict(vote['lesson'], advice='Changed'), vote['lesson_pin'])]:
            with self.subTest(lesson=lesson), self.assertRaises(ValueError):
                self.trial(home=home, lesson=lesson, lesson_pin=pin)
        self.assertFalse(home.exists())

    def test_invalid_contracts_and_untrusted_adapters_fail_before_observation(self):
        adapter = Mock(side_effect=observe)
        repeated = {'again': self.plan['public']['negative']}
        collision = {'negative': dict(input=3, expected=3)}
        for changes in [dict(trusted=1), dict(plan=dict(self.plan, reviewer='ＥＤＩＴＯＲ')),
                        dict(plan=dict(self.plan, probe=repeated)),
                        dict(plan=dict(self.plan, private=collision))]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.trial(observe=adapter, **changes)
        adapter.assert_not_called()
        self.assertFalse(self.home.exists())

    def test_public_examples_need_both_failure_and_control(self):
        for index, (negative, positive) in enumerate([(-2, 4), (2, -4)]):
            self.plan['public']['negative']['expected'] = negative
            self.plan['public']['positive']['expected'] = positive
            analyst = Mock(side_effect=diagnose)
            with self.subTest(expected=(negative, positive)), self.assertRaises(ValueError):
                self.trial(home=self.home.with_name(str(index)), diagnose=analyst)
            analyst.assert_not_called()

    def test_measurements_must_be_complete_and_stable(self):
        rows = observe(self.files, {'negative': -2, 'positive': 4})
        changed = deepcopy(rows)
        changed['positive']['lines'] = [2]
        for index, responses in enumerate(([{}], [rows, changed])):
            analyst = Mock(side_effect=diagnose)
            with self.subTest(responses=responses), self.assertRaises(ValueError):
                self.trial(home=self.home.with_name(str(index)), diagnose=analyst,
                           observe=Mock(side_effect=responses))
            analyst.assert_not_called()
