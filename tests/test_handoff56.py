"""Local, offline helper delivery and dependency-use checks."""
from copy import deepcopy
import json
import subprocess
import unittest
from unittest.mock import patch

from aura import comparison, comparison_grade as original, handoff56 as handoff
from aura.cases56 import CASES, REFERENCE
from aura.engineering import digest


CASE = CASES['mix']
SOURCES = REFERENCE['mix']
ORIGIN = dict(lock=digest('plan'), index=7, previous=digest('previous'))


def producers():
    trial = comparison._arm('mix', CASE, 'dynamic')
    trial['arm'] = 'handoff'
    rows, chain = [], ORIGIN['previous']
    for i, call in enumerate(trial['calls'][:2], ORIGIN['index']):
        name = call['names'][0]
        message = dict(role='assistant', content=json.dumps({name: SOURCES[name]}))
        reply = dict(model=comparison.IDENTITY['name'], message=message, done=True,
                     done_reason='stop', prompt_eval_count=72, prompt_eval_cached_count=0,
                     eval_count=40)
        ticket = comparison._ticket(ORIGIN['lock'], i, trial, call)
        row = dict(ticket=ticket, previous=chain, call=deepcopy(call),
                   status='RECEIVED', seconds=1.0, reply=reply)
        rows.append(row)
        chain = digest(row)
    return trial, rows


class Evidence(unittest.TestCase):
    def setUp(self):
        self.trial, self.rows = producers()

    def test_wrong_task_arm_ticket_request_and_chain_rejected(self):
        for field, value in [('case', 'stock'), ('arm', 'dynamic'), ('index', 8),
                             ('lock', digest('other')), ('call', digest('other'))]:
            rows = deepcopy(self.rows)
            rows[0]['ticket'][field] = value
            rows[1]['previous'] = digest(rows[0])
            with self.subTest(field=field), self.assertRaises(ValueError):
                handoff.manifest(CASE, self.trial, rows, **ORIGIN)
        for field, value in [('call', self.trial['calls'][1]), ('previous', digest('other')),
                             ('seconds', 301), ('status', 'WITHHELD')]:
            rows = deepcopy(self.rows)
            rows[0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                handoff.manifest(CASE, self.trial, rows, **ORIGIN)

    def test_contract_consumer_and_role_must_match(self):
        case = deepcopy(CASE)
        case['parts'][-1]['needs'].reverse()
        trial = deepcopy(self.trial)
        trial['calls'][2]['names'] = ['refill']
        swapped = deepcopy(self.trial)
        swapped['assignment']['assignments']['clip'] = 'sequence'
        for task, entry in [(case, self.trial), (CASE, trial), (CASE, swapped),
                            (CASE, dict(self.trial, arm='fixed')), (CASES['blocks'], self.trial)]:
            with self.assertRaises(ValueError):
                handoff.manifest(task, entry, self.rows, **ORIGIN)

    def test_invalid_reply_is_not_a_failed_public_example(self):
        for status, reply, reason in [('ERROR', None, 'ERROR'), ('TIMEOUT', None, 'TIMEOUT'),
                                      ('RECEIVED', None, 'MISSING_REPLY'),
                                      ('RECEIVED', {}, 'INVALID_RECEIPT')]:
            rows = deepcopy(self.rows)
            for row in rows:
                row.update(status=status, reply=reply)
            rows[1]['previous'] = digest(rows[0])
            with self.subTest(reason=reason):
                result = handoff.manifest(CASE, self.trial, rows, **ORIGIN)
                self.assertEqual((result['status'], result['reason'], result['sources']),
                                 ('ERROR', reason, {}))

    def test_malformed_duplicate_truncated_and_swapped_answers(self):
        for reason, content in [('MALFORMED', '{"clip":"x","clip":"x"}'), ('MALFORMED', '{}'),
                                ('MALFORMED', '{"unknown":"x"}'), ('MALFORMED', '[]'),
                                ('TRUNCATED', '{"clip":"x"}')]:
            rows = deepcopy(self.rows)
            for row in rows:
                row['reply']['message']['content'] = content
                if reason == 'TRUNCATED':
                    row['reply']['done_reason'] = 'length'
            rows[1]['previous'] = digest(rows[0])
            result = handoff.manifest(CASE, self.trial, rows, **ORIGIN)
            self.assertEqual((result['status'], result['reason'], result['sources']),
                             ('BLOCKED', reason, {}))

    def test_only_one_public_input_sent_to_restricted_grader(self):
        projected = {k: CASE[k] for k in ('parts', 'public_checks')}
        with patch.object(original, '_grade_part', return_value=original._result(
                'ERROR', 'ISOLATION_UNAVAILABLE')) as child:
            result = handoff.precheck(projected, 'clip', SOURCES['clip'])
            self.assertEqual(result['status'], 'ERROR')
            child.assert_called_once_with([('clip', 2, SOURCES['clip'])], [[[-8, 5], -5]])
            result = handoff.manifest(CASE, self.trial, self.rows, **ORIGIN)
            self.assertEqual((result['status'], result['sources']), ('ERROR', {}))
        with self.assertRaises(ValueError):
            handoff.precheck(projected, 'mix_audio', SOURCES['mix_audio'])
        with self.assertRaises(ValueError):
            handoff.precheck(dict(projected, public_checks={'clip': []}), 'clip', SOURCES['clip'])

    def test_no_fallback_for_failed_strict_child(self):
        with patch.object(handoff.subprocess, 'run') as child:
            for code in (0, 1, 47, 49, -9):
                child.return_value = subprocess.CompletedProcess([], code)
                self.assertEqual(handoff._integration([], {})['status'], 'ERROR')
            args, kwargs = child.call_args
            self.assertEqual(args[0][1:4], ['-I', '-S', '-B'])
            self.assertEqual(kwargs['env'], {})
            for error in (OSError(), subprocess.TimeoutExpired([], 5)):
                child.side_effect = error
                self.assertEqual(handoff._integration([], {})['status'], 'ERROR')


class IsolatedChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        result = handoff.precheck(CASE, 'clip', SOURCES['clip'])
        if result['reason'] == 'ISOLATION_UNAVAILABLE':
            raise unittest.SkipTest('requires Linux with libseccomp and resource limits')
        if result['status'] != 'PASS':
            raise AssertionError(result)

    def test_public_and_final_references(self):
        for key, case in CASES.items():
            with self.subTest(case=key):
                for part in case['parts'][:2]:
                    name = part['name']
                    row = handoff.precheck(case, name, REFERENCE[key][name])
                    self.assertEqual((row['status'], row['passed'], row['total']), ('PASS', 1, 1))
                score = handoff.grade(case, REFERENCE[key])
                self.assertEqual((score['status'], score['passed'], score['total']), ('PASS', 15, 15))

    def test_manifest_binds_receipts_and_exact_sources(self):
        trial, rows = producers()
        public = {k: CASE[k] for k in ('title', 'parts', 'public_checks')}
        saved = handoff.manifest(public, trial, rows, **ORIGIN)
        self.assertEqual(saved['status'], 'PASS')
        self.assertEqual(saved['sources'], {key: SOURCES[key] for key in ('clip', 'pair_sums')})
        self.assertEqual(handoff.verify_manifest(saved, CASE, trial, rows, **ORIGIN), saved)
        for i, name in enumerate(('clip', 'pair_sums')):
            helper = saved['helpers'][name]
            self.assertEqual(helper['source_id'], digest(SOURCES[name]))
            self.assertEqual(helper['request'], digest(rows[i]['call']))
            self.assertEqual(helper['receipt'], digest(rows[i]))
            self.assertEqual(helper['role'], trial['calls'][i]['role'])
        altered = deepcopy(saved)
        altered['sources']['clip'] += '\n'
        altered['id'] = digest({k: v for k, v in altered.items() if k != 'id'})
        with self.assertRaises(ValueError):
            handoff.verify_manifest(altered, CASE, trial, rows, **ORIGIN)
        rows[1]['seconds'] += 0.1
        with self.assertRaises(ValueError):
            handoff.verify_manifest(saved, CASE, trial, rows, **ORIGIN)

    def test_helper_failure_withholds_both_and_public_pass_earns_no_credit(self):
        trial, rows = producers()
        rows[1]['reply']['message']['content'] = json.dumps({'pair_sums':'def pair_sums(a,b): return []'})
        result = handoff.manifest(CASE, trial, rows, **ORIGIN)
        self.assertEqual((result['status'], result['reason'], result['sources']),
                         ('BLOCKED', 'WRONG_ANSWER', {}))
        source = 'def clip(x, limit): return -5'
        self.assertEqual(handoff.precheck(CASE, 'clip', source)['status'], 'PASS')
        with patch.object(handoff, '_integration') as check:
            score = handoff.grade(CASE, dict(SOURCES, clip=source))
            self.assertEqual(score['parts']['mix_audio']['status'], 'BLOCKED')
            check.assert_not_called()

    def assert_rejected(self, source, reason):
        score = handoff.grade(CASE, dict(SOURCES, mix_audio=source))
        self.assertEqual((score['status'], score['passed'], score['total']), ('FAIL', 10, 15))
        self.assertEqual(score['parts']['mix_audio']['reason'], reason)

    def test_shadowing_by_redefinition_assignment_and_parameter(self):
        for body in ('    def clip(x,n): return min(n,max(-n,x))\n',
                     '    clip = 0\n', '    def extra(clip): return clip\n',
                     '    _ = [clip for clip in a]\n'):
            source = 'def mix_audio(a,b,n):\n' + body + '    return [clip(x,n) for x in pair_sums(a,b)]'
            with self.subTest(body=body):
                self.assert_rejected(source, 'SHADOWED_HELPER')

    def test_both_helpers_must_affect_a_result(self):
        direct = '    return [min(n,max(-n,x+y)) for x,y in zip(a,b)]'
        for body in ('    clip(0,n)\n    pair_sums(a,b)\n' + direct,
                     '    clip(0,n)\n    return [min(n,max(-n,x)) for x in pair_sums(a,b)]',
                     '    pair_sums(a,b)\n    return [clip(x+y,n) for x,y in zip(a,b)]'):
            source = 'def mix_audio(a,b,n):\n' + body
            with self.subTest(body=body):
                self.assertEqual(original.grade(CASE, dict(SOURCES, mix_audio=source))['passed'], 15)
                self.assert_rejected(source, 'UNUSED_HELPER_RESULT')
        self.assert_rejected('def mix_audio(a,b,n):\n' + direct, 'MISSING_HANDOFF')

    def test_calls_on_a_wrong_result_are_insufficient(self):
        source = '''def mix_audio(a,b,n):
    if n == 0:
        clip(0, n)
        pair_sums(a,b)
        return None
    return [min(n,max(-n,x+y)) for x,y in zip(a,b)]
'''
        self.assert_rejected(source, 'MISSING_HANDOFF')

    def test_no_credit_for_empty_only_integration(self):
        for key, body in [
                ('mix','def mix_audio(a,b,n): pair_sums(a,b); clip(0,n); return []'),
                ('labels','def frequent(ids,minimum): first_ids(ids); qualify(ids,2,minimum); return []')]:
            with self.subTest(case=key):
                name=CASES[key]['parts'][2]['name']
                result=handoff.grade(CASES[key],dict(REFERENCE[key],**{name:body}))
                self.assertEqual(result['passed'],10)
                self.assertEqual(result['parts'][name]['reason'],'NO_CORRECT_NONEMPTY_RESULT')

    def test_both_helpers_must_matter_on_one_common_input(self):
        source = '''def mix_audio(a,b,n):
    sums=pair_sums(a,b)
    other=[clip(x+y,n) for x,y in zip(a,b)]
    if n==0:
        return other
    return [min(n,max(-n,x)) for x in sums]
'''
        self.assert_rejected(source, 'UNUSED_HELPER_RESULT')
