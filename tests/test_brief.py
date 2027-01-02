import unittest

from aura.brief import MAX_CHARS, MAX_LINES, parse_brief
from aura.intake import questions


BRIEF = """Goal: Summarise orders
Outcome: One total per day
Constraint: Keep the original rows
Inputs: rows, rates
Deliver: totals
Produce totals from rows, rates | Check both currencies
"""
DECISION = BRIEF.replace('both currencies', '{mode} totals') + 'Ask mode: Which mode? | fast | safe\n'


class Brief(unittest.TestCase):
    def assert_issue(self, source, line, answers=None):
        result = parse_brief(source, answers)
        self.assertTrue(any(i['line'] == line and i['message'] for i in result['issues']),
                        result['issues'])
        return result

    def test_read_literal_brief(self):
        source = """   # Source lines include comments and blanks

  gOAL : Summarise € orders
OUTCOME: One file: daily totals
cOnstraint: Keep rows
Constraint: Use integer cents
Inputs:  rows , rates
Deliver: totals, detail
PrOdUcE detail FROM rows,rates|Reject negatives | elevated
Produce totals from detail | Match detail sum
"""
        expected = dict(goal='Summarise € orders', outcome='One file: daily totals',
                        constraints=['Keep rows', 'Use integer cents'], inputs=['rows', 'rates'],
                        deliverables=['totals', 'detail'], questions={}, answers={}, issues=[],
                        requirements=[
                            dict(produces='detail', reads=['rows', 'rates'], risk='elevated',
                                 check='Reject negatives', line=9),
                            dict(produces='totals', reads=['detail'], risk='standard',
                                 check='Match detail sum', line=10)])
        self.assertEqual(parse_brief(source), expected)
        self.assertEqual(parse_brief(source.replace('\n', '\r\n')), expected)

    def test_explicit_empty_reads_and_inputs(self):
        result = parse_brief(BRIEF.replace('rows, rates', 'none'))
        self.assertEqual(result['issues'], [])
        self.assertEqual(result['inputs'], [])
        self.assertEqual(result['requirements'][0]['reads'], [])

    def test_graph_is_left_to_the_planner(self):
        source = BRIEF.replace('from rows, rates', 'from missing, totals')
        self.assertEqual(parse_brief(source)['issues'], [])

    def test_partial_answers_and_reparse(self):
        source = (DECISION.replace('orders', '{mode} orders')
                  .replace('per day', 'per {unit}')
                  .replace('original', '{mode} original') +
                  'ASK unit: Which period? | calendar day | week\n')
        pending = parse_brief(source, {'unit': 'calendar day'})
        self.assertEqual(pending['issues'], [])
        self.assertEqual(questions(pending['questions'], pending['answers']),
                         {'mode': dict(ask='Which mode?', choices=['fast', 'safe'])})
        self.assertEqual(pending['outcome'], 'One total per calendar day')
        self.assertEqual(pending['requirements'][0]['check'], 'Check {mode} totals')
        self.assertEqual(pending['answers'], {'unit': 'calendar day'})
        answered = parse_brief(source, dict(pending['answers'], mode='safe'))
        self.assertEqual(answered['issues'], [])
        self.assertEqual(answered['goal'], 'Summarise safe orders')
        self.assertEqual(answered['constraints'], ['Keep the safe original rows'])
        self.assertEqual(answered['requirements'][0]['check'], 'Check safe totals')
        self.assertEqual(answered['questions'], pending['questions'])
        self.assertEqual(questions(answered['questions'], answered['answers']), {})

    def test_pending_key_is_not_a_literal_answer(self):
        source = (BRIEF.replace('Check both currencies', '{unknown}') +
                  'Ask unknown: How should missing rates be handled? | Reject | Skip\n')
        pending = parse_brief(source)
        self.assertEqual(pending['issues'], [])
        self.assertEqual(pending['requirements'][0]['check'], '{unknown}')
        answered = parse_brief(source, {'unknown': 'Skip'})
        self.assertEqual(answered['requirements'][0]['check'], 'Skip')

    def test_answers_are_exact_and_literal(self):
        for value in ['SAFe', ' safe', 'safe ', '', 'safe\nGoal: Changed', 'fast | elevated',
                      '{mode}', None, True, ['safe']]:
            with self.subTest(value=value):
                result = self.assert_issue(DECISION, 7, {'mode': value})
                self.assertEqual(result['answers'], {})
                self.assertEqual(result['requirements'][0]['check'], 'Check {mode} totals')
        for answers in [False, [], 'mode=fast', {'Mode': 'fast'}, {4: 'safe'}, {'extra': ''}]:
            with self.subTest(answers=answers):
                self.assert_issue(DECISION, 0, answers)
        source = DECISION.replace('fast', r'\1').replace('{mode}', '{mode}/{mode}')
        result = parse_brief(source, {'mode': r'\1'})
        self.assertEqual(result['issues'], [])
        self.assertEqual(result['requirements'][0]['check'], r'Check \1/\1 totals')

    def test_missing_fields_and_shape(self):
        for number, line in enumerate(BRIEF.splitlines(), 1):
            with self.subTest(number=number):
                self.assert_issue(BRIEF.replace(line, ''), 0)
        for source in ['', '   \n# Only comments\n', None, b'', 0, ['Goal: report']]:
            with self.subTest(source=source):
                result = self.assert_issue(source, 0)
                self.assertEqual(result.keys(), parse_brief(BRIEF).keys())

    def test_duplicates_and_unrecognised_statements(self):
        for line in [*BRIEF.splitlines(), 'Goal: Something else', 'Deliver: costs',
                     'Produce totals from none | New rule', 'Inputs: rows', 'Ouctome: typo',
                     'Approve: yes', 'Run tests', 'Production output', 'Ask mode: Pick | a | b']:
            with self.subTest(line=line):
                self.assert_issue(BRIEF + line, 7)
        self.assert_issue(DECISION + 'ASK mode: Pick | a | b', 8)

    def test_vague_empty_and_invalid_fields(self):
        for number, replacements in [
                (1, ['Goal:', 'Goal: ???', 'Goal: TBD.', 'Goal: not sure', 'Goal: Plan | extra']),
                (2, ['Outcome:', 'Outcome: unknown', 'Outcome: none.', 'Outcome: ___']),
                (3, ['Constraint:', 'Constraint: to be decided']),
                (4, ['Inputs:', 'Inputs: rows,', 'Inputs: a, a', 'Inputs: none, rows']),
                (5, ['Deliver:', 'Deliver: none', 'Deliver: x,x', 'Deliver: a,,b']),
                (6, ['Produce totals from rows', 'Produce totals from | check',
                     'Produce totals from rows,rows | check', 'Produce totals from none | ',
                     'Produce totals from none | TODO', 'Produce totals from none | check |',
                     'Produce totals from rows | check | usual',
                     'Produce totals from rows | check | standard | elevated'])]:
            for line in replacements:
                with self.subTest(line=line):
                    self.assert_issue(BRIEF.replace(BRIEF.splitlines()[number - 1], line), number)

    def test_bad_names(self):
        for bad in ['Rows', 'ø', '9a', '_key', 'x y', 'x-y', '../key', 'x' * 65, '{mode}']:
            for old, number in [('Inputs: rows', 4), ('Deliver: totals', 5),
                                ('Produce totals', 6), ('from rows', 6), ('Ask mode', 7)]:
                with self.subTest(name=bad, field=old):
                    self.assert_issue(DECISION.replace(old, old.split()[0] + ' ' + bad), number)

    def test_malformed_decisions(self):
        for value in ['Which?', 'Which? | x', 'Which? | x | x', 'Which? | x |  | y',
                      '| x | y', 'todo | x | y', 'Which? | x | not sure', 'Which? | {mode} | y',
                      '{other}? | x | y', 'Which? | ' + ' | '.join(map(str, range(33)))]:
            with self.subTest(value=value):
                self.assert_issue(DECISION.replace('Which mode? | fast | safe', value), 7)
        for token in ['{other}', '{}', '{', '}', '{{mode}}', '{Mode}', '{mode.a}', '{mode!s}',
                      '{mode[0]}', '{mode:05}', '{mode}{', 'x}y']:
            with self.subTest(token=token):
                self.assert_issue(DECISION.replace('{mode}', token), 6)

    def test_controls_and_bounds(self):
        for control in ['\x00', '\t', '\x0b', '\x1b', '\r', '\x7f', '\x85', '\u2028', '\u202e']:
            with self.subTest(control=control):
                self.assert_issue(BRIEF + '# comment' + control, 7)
        self.assert_issue('#' * (MAX_CHARS + 1), 0)
        self.assert_issue('\n' * MAX_LINES + BRIEF, 0)
        self.assert_issue(BRIEF.replace('Summarise orders', 'a' * 4097), 1)
        self.assert_issue(BRIEF.replace('Deliver: totals', 'Deliver: ' + ','.join(
            'd' + str(n) for n in range(49))), 5)
        self.assert_issue(BRIEF + ''.join(f'Produce out{n} from none | Verify sum\n'
                                          for n in range(48)), 54)
        choice = 'a' * 4096
        source = DECISION.replace('fast', choice)
        self.assert_issue(source, 6, {'mode': choice})
        self.assert_issue(source.replace('{mode}', '{mode}' * 600), 6, {'mode': choice})
