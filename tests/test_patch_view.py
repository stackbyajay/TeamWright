"""Simulated evidence only. Never dispatch a request or run generated code."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from aura.engineering import digest
from tools import patch_view as view
from tools.patch_view import patch_trial as trial


FOLDER = Path('simulated')
MARKER = '</script><img src="file:///unexpected">\u2028<script>alert(1)</script>'
JOB = dict(brief='Preserve all existing passes.', files={'example.py': 'def example():\n    return 0\n'})


def fixture():
    """An invented pair of outcomes for each display path, including a skipped execution."""
    suites = ['module/public', 'module/private', 'integrated']
    controls = {}
    for kind in ('starter', 'reference'):
        controls[kind] = {s: dict(ids=['a', 'b'], failed_ids=['a'] if kind == 'starter' else [],
                                  error_ids=[]) for s in suites}
    policy = dict(source=digest(JOB['files']), contract=digest(JOB['brief']), controls=controls,
                  example=dict(call='example()', observed='0', expected='1'))
    prior = dict(tasks={task: policy for task in trial.study.TASKS})
    scope = dict(protocol=trial.PROTOCOL, frozen=digest(prior))
    records = {trial.SOURCE/'approval.json': dict(scope=prior),
               FOLDER/'approval.json': dict(scope=scope, at='Simulated approval')}
    rows = []
    for size, task in trial.ORDER:
        for n in (1, 2):
            packet = f'{size}-{task}-{n}'
            call = dict(seconds=121.5, state='COMPLETE', tokens=100, prompt_tokens=345)
            row = dict(size=size, task=task, attempt=n, call=call, qualified=False, closed='Simulated',
                       state='TIMEOUT', next='RETRY' if n == 1 else 'ESCALATE')
            rows.append(row)
            if packet == '7b-framing-2':
                row['call'] = dict(seconds=900, state='TIMEOUT')
                continue
            source = 'def example():\n    return 1\n# '+MARKER
            answer = dict(source=source, cause='' if size == '7b' else MARKER)
            response = dict(done=True, message=dict(role='assistant', content=json.dumps(answer)))
            receipt = dict(call=dict(response=response))
            records[FOLDER/'steps'/packet/'patch.json'] = receipt
            row.update(proposed_sha256=trial.base.sha(source.encode()), receipt=digest(receipt),
                       packet=packet, state='REJECTED_BEFORE_EXECUTION')
            folder = FOLDER/'blind'/packet
            safe = packet != '7b-framing-1'
            explained = size == '14b'
            source_review = dict(safe_to_run=safe, rationale='Simulated source notes.')
            cause = dict(mechanism=explained, effect=True, cause_verified=explained, rationale=MARKER)
            records[folder/'source.review.json'] = source_review
            records[folder/'cause.review.json'] = cause
            row.update(source_review=digest(source_review), cause_review=digest(cause),
                       cause_verified=explained)
            if not safe:
                continue
            success = packet in {'7b-pcm-1', '14b-framing-2'}
            cases = {s: {'a': 'PASS', 'b': 'PASS'} for s in suites}
            if not success:
                cases[suites[0]]['b'] = 'ERROR'
                cases[suites[1]]['a'] = 'FAIL'
            qa = dict(cases=cases)
            records[folder/'independent.json'] = qa
            row.update(qa=digest(qa), qualified=success, correct=success, complexity_met=True,
                       state='VERIFIED' if success else 'REJECTED',
                       counts=dict(PASS=6 if success else 4, FAIL=int(not success),
                                   ERROR=int(not success), NOT_TESTED=0),
                       restored=[s+'/a' for s in suites if cases[s]['a'] == 'PASS'],
                       regressions=[] if success else [suites[0]+'/b'])
            if success:
                row['next'] = 'OWNER_REVIEW' if explained else 'EXPLANATION_REQUIRED'
                break
    return records, dict(scope=digest(scope), attempts=rows)


class PatchView(unittest.TestCase):
    def setUp(self):
        self.records, self.summary = fixture()
        self.replay = self.enterContext(patch.object(trial, 'campaign', return_value=self.summary))
        self.enterContext(patch.object(trial.study, 'assignment', return_value=(None, None, JOB)))
        self.enterContext(patch.object(view, 'read', side_effect=self.records.__getitem__))

    def test_replay_first_and_no_dispatch_even_on_failure(self):
        self.replay.side_effect = ValueError('untrusted')
        with self.assertRaisesRegex(ValueError, 'untrusted'):
            view.results(FOLDER)
        self.replay.assert_called_once_with(FOLDER, trusted=False)
        view.read.assert_not_called()

    def test_different_denominators_and_missing_usage(self):
        page = view.results(FOLDER, trusted=True)
        self.replay.assert_called_once_with(FOLDER, trusted=True)
        self.assertEqual(page['models']['7b'], dict(tasks=3, attempts=5, qualified=1, first=1,
                         submitted=4, tested=3, reviewed=4, explained=0, seconds=1386,
                         tokens=None, prompt_tokens=None))
        other = page['models']['14b']
        self.assertEqual([other[k] for k in ('qualified', 'first', 'tested', 'explained', 'tokens')],
                         [1, 0, 6, 6, 600])
        passed, blocked, timeout, failed = page['attempts'][:4]
        self.assertEqual(passed['next'], 'EXPLANATION_REQUIRED')
        self.assertEqual(passed['answer']['cause'], '')
        self.assertFalse(blocked['source']['safe_to_run'])
        self.assertNotIn('answer', timeout)
        for row in (blocked, timeout):
            self.assertTrue({'counts', 'regressions', 'cases'}.isdisjoint(row))
        self.assertEqual(failed['cases']['module/public']['b'], 'ERROR')
        self.assertEqual(page['tasks']['pcm']['baseline']['module/public']['b'], 'PASS')

    def test_changed_secondary_artifacts_do_not_reach_the_viewer(self):
        for path in [FOLDER/'steps/7b-pcm-1/patch.json', FOLDER/'blind/7b-pcm-1/independent.json',
                     FOLDER/'blind/7b-pcm-1/source.review.json', FOLDER/'blind/7b-pcm-1/cause.review.json']:
            with self.subTest(path=path), patch.dict(self.records, {path: {}}):
                with self.assertRaisesRegex(ValueError, 'changed evidence'):
                    view.results(FOLDER)

    def test_preserve_text_without_interpreting_it_as_markup(self):
        data = view.results(FOLDER)
        html = view.render(data)
        self.assertEqual(html, view.render(dict(reversed(list(data.items())))))
        self.assertNotIn('@@EVIDENCE@@', html)
        self.assertNotIn(MARKER, html)
        self.assertEqual(html.count('</script>'), 2)
        self.assertIn("default-src 'none'", html)
        self.assertNotIn('innerHTML', html)
        self.assertNotIn('replaceChildren', html)
        payload = html.split('id="evidence">', 1)[1].split('</script>', 1)[0]
        self.assertEqual(json.loads(payload), data)

    def test_incomplete_set_is_not_a_comparison(self):
        self.summary['attempts'] = self.summary['attempts'][:-2]
        with self.assertRaisesRegex(ValueError, 'incomplete comparison'):
            view.results(FOLDER)
