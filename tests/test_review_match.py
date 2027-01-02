"""Offline fixtures for paired, two-step review."""
from copy import deepcopy
from hashlib import sha256
import unittest

from aura.review_match import compare


def digest(text):
    return sha256(text.encode()).hexdigest()


METHODS = ['test_alpha.C.test_a', 'test_alpha.C.test_b']


def trial(*outcomes):
    manifest, rounds = [], []
    for i, (first, solo, team) in enumerate(outcomes):
        case = str(i)
        identity = dict(case=case, brief_sha256=digest('b'+case), tests_sha256=digest('t'+case))
        manifest.append(dict(identity, cohort='one' if i % 2 == 0 else 'two', methods=METHODS[:]))

        def attempt(worker, source, ms, solved, parent=digest('é')):
            split = 2 if solved else 1
            return dict(worker=worker+case, source=source, parent=parent, elapsed_ms=ms,
                        passed=METHODS[:split], failed=METHODS[split:])

        rounds.append(dict(identity, first=attempt('author-', 'é', 10, first, None),
                           solo=attempt('author-', 's', 20, solo),
                           team=attempt('peer-', 'ttt', 30, team)))
    return rounds, manifest


class ReviewMatch(unittest.TestCase):
    def setUp(self):
        self.rows, self.plan = trial((0,0,1), (0,0,1))

    def test_both_cohorts_strictly_lead_and_draft_is_charged_twice(self):
        original = deepcopy((self.rows, self.plan))
        score = compare(self.rows, self.plan, max_bytes=3, max_ms=30)
        self.assertEqual((self.rows, self.plan), original)
        self.assertTrue(score['team_leads_all_cohorts'])
        total = score['aggregate']
        self.assertEqual(total['team'], dict(solved=2, fixes=2, regressions=0,
                                            bytes=10, elapsed_ms=80, over_cap=0))
        self.assertEqual(total['solo']['bytes'], 6)
        self.assertEqual(total['solo']['elapsed_ms'], 60)
        self.assertEqual(total['first']['bytes'], 4)
        self.assertEqual(total['wins'], 2)
        self.assertEqual(score['cases'][0]['outcome'], 'win')
        self.assertEqual(score['cases'][1]['team']['stage_bytes'], 3)
        self.assertEqual(score['cases'][1]['team']['stage_ms'], 30)
        self.assertEqual(score['cases'][0]['first']['failed'], METHODS[1:])
        self.assertEqual(score['cases'][0]['first']['source_sha256'], digest('é'))

    def test_overall_lead_is_insufficient_and_both_kinds_of_ties_count(self):
        score = compare(*trial((0,0,1), (1,1,0), (0,0,1), (0,0,0), (1,1,1)))
        self.assertFalse(score['team_leads_all_cohorts'])
        self.assertEqual(score['cohorts']['two']['losses'], 1)
        self.assertEqual(score['cohorts']['one']['ties'], 1)
        total = score['aggregate']
        self.assertEqual([total[k] for k in ('wins','ties','losses','cases')], [2,2,1,5])
        self.assertEqual(total['first']['solved'], 2)
        self.assertEqual(total['team']['regressions'], 1)
        self.assertEqual(total['team']['fixes'], 2)
        self.assertFalse(compare(*trial((0,0,1), (1,1,1)))['team_leads_all_cohorts'])

    def test_excess_is_charged_even_when_all_tests_pass(self):
        rows, plan = trial((1,1,1), (1,1,1))
        rows[0]['solo']['source'] = 'éé'
        rows[1]['team']['elapsed_ms'] = 31
        score = compare(rows, plan, max_bytes=3, max_ms=30)
        for arm in ('solo', 'team'):
            self.assertEqual(score['aggregate'][arm]['over_cap'], 1)
            self.assertEqual(score['aggregate'][arm]['regressions'], 1)
        self.assertEqual(score['cases'][0]['solo']['bytes'], 6)
        self.assertEqual(score['cases'][1]['team']['elapsed_ms'], 41)
        self.assertEqual(score['cases'][1]['team']['passed'], METHODS)
        rows[0]['first']['elapsed_ms'] = 31
        case = compare(rows, plan, max_ms=30)['cases'][0]
        self.assertEqual([case[s]['solved'] for s in ('first','solo','team')], [0,0,0])
        self.assertEqual(case['solo']['elapsed_ms'], 51)
        self.assertEqual(case['team']['fixes'], 0)

    def test_identical_code_cannot_get_conflicting_results(self):
        self.rows[0]['team']['source'] = self.rows[0]['first']['source']
        with self.assertRaisesRegex(ValueError, 'conflicting'):
            compare(self.rows, self.plan)

    def test_reviewer_cannot_be_author_under_different_case(self):
        self.rows[0]['team']['worker'] = self.rows[0]['first']['worker'].upper()
        with self.assertRaises(ValueError):
            compare(self.rows, self.plan)

    def test_cli_uses_declared_limits(self):
        from contextlib import redirect_stdout
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import io
        import json
        from aura.__main__ import main
        with TemporaryDirectory() as folder:
            manifest, rounds = Path(folder)/'manifest', Path(folder)/'rounds'
            manifest.write_text(json.dumps(self.plan))
            rounds.write_text(json.dumps(self.rows))
            with redirect_stdout(io.StringIO()) as stream:
                self.assertEqual(main(['review-match', str(manifest), str(rounds), '--max-ms', '20']), 0)
            self.assertEqual(json.loads(stream.getvalue()), compare(self.rows, self.plan, max_ms=20))

    def test_blank_submission_stays_in_denominator(self):
        self.rows[0]['team']['source'] = ''
        total = compare(self.rows, self.plan)['aggregate']
        self.assertEqual((total['cases'], total['team']['solved']), (2, 1))

    def test_order_coverage_and_registration(self):
        for rows, plan in [(None, []), ([], []), (self.rows[:1], self.plan),
                           (self.rows[::-1], self.plan), (self.rows*2, self.plan*2),
                           (tuple(self.rows), self.plan), (self.rows, tuple(self.plan))]:
            with self.assertRaises(ValueError):
                compare(rows, plan)
        for change in [dict(cohort='one'), dict(cohort=' '), dict(methods=[]),
                       dict(methods=METHODS*2), dict(methods=['']), dict(methods=[None])]:
            with self.assertRaises(ValueError):
                compare(self.rows, [self.plan[0], dict(self.plan[1], **change)])

    def test_repeated_or_mismatched_evidence(self):
        for key in ('case', 'brief_sha256', 'tests_sha256'):
            with self.assertRaises(ValueError):
                compare([dict(self.rows[0], **{key:digest('changed')}), self.rows[1]], self.plan)
            for value in (self.plan[0][key], ' ', None, []):
                rows, plan = deepcopy((self.rows, self.plan))
                rows[1][key] = plan[1][key] = value
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    compare(rows, plan)

    def test_roles_and_lineage(self):
        for stage, change in [('first', dict(parent=digest('é'))), ('solo', dict(parent=None)),
                              ('team', dict(parent=digest('e'))), ('team', dict(worker='author-0')),
                              ('solo', dict(worker='other')), ('team', dict(worker='peer-1')),
                              ('team', dict(worker='author-1')), ('first', dict(worker=' '))]:
            rows = deepcopy(self.rows)
            rows[0][stage].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                compare(rows, self.plan)

    def test_partition_and_types_required_even_for_overruns(self):
        for change in [dict(passed=METHODS*2), dict(passed=[]), dict(failed=METHODS[:1]),
                       dict(failed=['unknown']), dict(passed=[[]]), dict(failed=()),
                       dict(source=b''), dict(worker=3), dict(extra=1), dict(elapsed_ms=True),
                       dict(elapsed_ms=0), dict(elapsed_ms=-2), dict(elapsed_ms=2.0)]:
            rows = deepcopy(self.rows)
            rows[0]['team'].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                compare(rows, self.plan, max_ms=1)
        for key in ('max_bytes','max_ms'):
            for value in (True, -1, 0, 1.5, '30'):
                with self.assertRaises(ValueError):
                    compare(self.rows, self.plan, **{key:value})

    def test_all_fields_required(self):
        for path in ((), ('first',), ('solo',), ('team',)):
            target = self.rows[0][path[0]] if path else self.rows[0]
            for key in list(target):
                value = target.pop(key)
                with self.subTest(path=path, key=key), self.assertRaises(ValueError):
                    compare(self.rows, self.plan)
                target[key] = value
