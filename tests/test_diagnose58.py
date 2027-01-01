"""Public diagnostic controls using only historical public contracts."""
from copy import deepcopy
import hashlib
import json
import subprocess
import unittest
from unittest.mock import patch

from aura import cases56, diagnose58 as d, session57


PUBLIC = session57.public_only(cases56.CASES['mix'])
GOOD = cases56.REFERENCE['mix']


def consumer(body):
    source = 'def mix_audio(a,b,limit):\n    ' + body
    return d.inspect(PUBLIC, dict(GOOD, mix_audio=source), 'mix_audio')


class PublicEvidence(unittest.TestCase):
    def test_reject_full_case_extra_rows_and_unexpected_fields_before_launch(self):
        extra = deepcopy(PUBLIC)
        extra['public_checks']['clip'] *= 2
        nested = deepcopy(PUBLIC)
        nested['parts'][0]['checks'] = []
        wrong = deepcopy(PUBLIC)
        wrong['public_checks']['clip'][0][1] = {'checks': []}
        with patch.object(d.subprocess, 'run') as run:
            for case in (cases56.CASES['mix'], extra, nested, wrong):
                with self.assertRaises(ValueError):
                    d.inspect(case, GOOD, 'clip')
            with self.assertRaises(ValueError):
                d.inspect(PUBLIC, dict(GOOD, extra='x'), 'clip')
            self.assertEqual(d.inspect(PUBLIC, {}, 'mix_audio')['reason'], 'PREREQUISITE')
            self.assertEqual(d.inspect(PUBLIC, {}, 'clip')['reason'], 'MISSING_SOURCE')
            run.assert_not_called()

    def test_only_requested_example_sent_and_no_host_parser(self):
        source = 'def clip(x, limit): return x'
        with patch.object(d.ast, 'parse', side_effect=AssertionError('host parser')), \
                patch.object(d.subprocess, 'run', wraps=subprocess.run) as run:
            result = d.inspect(PUBLIC, dict(GOOD, clip=source), 'clip')
        self.assertEqual(result, dict(status='FAIL', reason='WRONG_ANSWER', actual=-8, expected=-5))
        self.assertEqual(run.call_count, 1)
        self.assertEqual(json.loads(run.call_args.kwargs['input']),
                         [[['clip', 2, source]], PUBLIC['public_checks']['clip']])
        self.assertEqual(run.call_args.args[0][1:4], ['-I', '-S', '-B'])
        self.assertEqual(run.call_args.kwargs['env'], {})

    def test_correct_value_does_not_hide_missing_shadowed_or_discarded_helper(self):
        for body, reason in (
            ('return [clip(x+y,limit) for x,y in zip(a,b)]', 'MISSING_HELPER_CALL'),
            ('pair_sums = pair_sums(a,b)\n    return pair_sums', 'SHADOWED_HELPER'),
            ('sums=pair_sums\n    sums(a,b)\n    return [clip(7,4),clip(-2,4)]',
             'UNUSED_HELPER_RESULT'),
            ('x=pair_sums(a,b)\n    return [clip(7,4),clip(-2,4)]', 'UNUSED_HELPER_RESULT'),
        ):
            with self.subTest(body=body):
                self.assertEqual(consumer(body),
                                 dict(status='FAIL', reason=reason, helpers=['pair_sums']))

    def test_read_only_shadow_blocks_dispatch_to_consumer(self):
        src = 'def clip(x,limit): pair_sums=x; return min(limit,max(-limit,pair_sums))'
        result = d.inspect(PUBLIC, dict(GOOD, clip=src), 'mix_audio')
        self.assertEqual(result, dict(status='BLOCKED', reason='SHADOWED_HELPER',
                                      owner='clip', helpers=['pair_sums']))

    def test_aliased_use_passes_and_wrong_result_is_observed(self):
        start = 'sums=pair_sums\n    clamp=clip\n    return [clamp(v,limit) for v in sums(a,b)]'
        self.assertEqual(consumer(start), dict(status='PASS', reason='PUBLIC_EXAMPLE_PASSED'))
        self.assertEqual(consumer(start + '[::-1]'),
                         dict(status='FAIL', reason='WRONG_ANSWER', actual=[-2,4], expected=[4,-2]))
        self.assertNotIn('fromkeys', d.grader.base._METHODS)

    def test_syntax_subset_runtime_and_bounded_return(self):
        for body, reason, details in (
            ('[', 'INVALID_PYTHON', {}),
            ('x.unlisted_method()', 'UNSUPPORTED_SYNTAX', {}),
            ('int("never forward this")', 'RUNTIME_EXCEPTION', dict(exception='ValueError')),
            ('"never forward this"', 'WRONG_ANSWER', dict(actual=dict(type='str', length=18),
                                                         expected=-5)),
            ('[0]*10000', 'WRONG_ANSWER', dict(actual=dict(type='list', length=10000), expected=-5)),
            ('-5.0', 'WRONG_ANSWER', dict(actual=-5.0, expected=-5)),
        ):
            with self.subTest(body=body):
                out = d.inspect(PUBLIC, {'clip': 'def clip(x,n): return '+body}, 'clip')
                self.assertEqual(out, dict(status='UNSUPPORTED' if reason=='UNSUPPORTED_SYNTAX'
                                           else 'FAIL', reason=reason, **details))
                self.assertNotIn('never forward', json.dumps(out, allow_nan=False))

    def test_fingerprints_ignore_formatting_but_preserve_invalid_text(self):
        with patch.object(d.ast, 'parse', side_effect=AssertionError('host parser')):
            first = d.fingerprint(GOOD['clip'])
            self.assertEqual(first, d.fingerprint(
                '# same\ndef clip(x,limit): return min(limit,max(-limit,x))'))
            self.assertNotEqual(first, d.fingerprint('def clip(x,limit): return x'))
            invalid = 'def clip(x,limit): return ['
            self.assertEqual(d.fingerprint(invalid), hashlib.sha256(invalid.encode()).hexdigest())

    def test_infrastructure_errors_never_fall_back_to_host(self):
        for code in (0, 47, 61, d._READY):
            with patch.object(d.subprocess, 'run', return_value=subprocess.CompletedProcess([],code)):
                self.assertEqual(d.inspect(PUBLIC, GOOD, 'clip')['status'], 'ERROR')
                with self.assertRaises(ValueError):
                    d.fingerprint(GOOD['clip'])
        with patch.object(d.subprocess, 'run', side_effect=subprocess.TimeoutExpired('x', 5)):
            self.assertEqual(d.inspect(PUBLIC, GOOD, 'clip')['reason'], 'VERIFIER_TIMEOUT')
