"""Offline practice only. Share measured observations, never approval or model context.

One trusted process supplies identity labels and complete, trusted Python modules.
The ledger is run-local. No external import, persistence or worker packet is involved.
"""
from copy import deepcopy
from dataclasses import asdict, dataclass, replace
import json
import platform
import sys

from . import engineering as eng


@dataclass(frozen=True)
class PracticeJob:
    mission: str
    requirement: str
    files: dict
    tests: dict
    inventory: tuple
    builder: str
    verifier: str
    timeout: int = 10


def _key(job, *, public_details=False):
    eng.check_sources(job.files)
    eng.check_sources(job.tests)
    labels = (job.mission, job.requirement, job.builder, job.verifier)
    eng.require(all(type(x) is str and x.strip() == x and x for x in labels), 'missing identity')
    eng.require(job.builder.casefold() != job.verifier.casefold(), 'independent verifier required')
    eng.require(type(job.timeout) is int and 0 < job.timeout <= 300, 'invalid timeout')
    eng.require(type(job.inventory) is tuple and job.inventory and
                all(type(x) is str and x for x in job.inventory) and
                len(set(job.inventory)) == len(job.inventory), 'invalid inventory')
    return eng.digest(['practice-only-v1', asdict(job), sys.executable, sys.version,
                       platform.machine(), platform.system(), eng._RUNNER, f'public_details={public_details}'])


@dataclass(frozen=True)
class Observation:
    context: str
    evidence: str
    tests_run: int
    failed: tuple


def _observation(job, key, raw):
    """Check identities, inventory, outcomes and counts. Keep logs inside the trusted runner."""
    failed = raw.get('failed_ids')
    clean = ('errors', 'expected', 'unexpected', 'skipped', 'runner_exit')
    eng.require(raw.get('source') == eng.digest(job.files) and raw.get('suite') == eng.digest(job.tests)
                and all(type(raw.get(k)) is int and raw[k] == 0 for k in clean)
                and raw.get('ids') == sorted(job.inventory) and raw.get('subtests') == []
                and raw.get('error_ids') == [] and type(raw.get('ran')) is int
                and raw['ran'] == len(job.inventory) and type(failed) is list
                and all(x in job.inventory for x in failed) and len(set(failed)) == len(failed)
                and type(raw.get('failures')) is int and raw['failures'] == len(failed)
                and raw.get('status') == ('FAIL' if failed else 'PASS'), 'unverified observation')
    evidence = {k: v for k, v in raw.items() if k != 'log'}
    return Observation(key, eng.digest([key, evidence]), raw['ran'], tuple(sorted(failed)))


class PracticeReview:
    """One budget per job. Histories stay intact on an invalidation or failed execution."""

    def __init__(self, *, sharing, budget=4):
        eng.require(type(sharing) is bool and type(budget) is int and budget > 0, 'invalid plan')
        self.sharing = sharing
        self.budget = budget
        self.launches = self.reuses = 0
        self._events = []
        self._offer = None

    @property
    def history(self):
        return tuple(self._events)

    def observe(self, job, role):
        eng.require(role in ('triage', 'implementation', 'integration', 'audit'), 'practice roles only')
        previous, self._offer = self._offer, None
        frozen = deepcopy(job)
        key = _key(frozen)
        # Integration and final audit always run independently, even on a matching snapshot.
        if role == 'implementation' and previous is not None and previous.context == key:
            self.reuses += 1
            self._events.append(('implementation-reuse', previous))
            return previous
        eng.require(self.launches < self.budget, 'review budget exhausted')
        self.launches += 1
        raw = eng.run_suite(frozen.files, frozen.tests, timeout=frozen.timeout)
        eng.require(key == _key(job) == _key(frozen), 'context changed during measurement')
        observed = _observation(frozen, key, raw)
        self._events.append((role, observed))
        if self.sharing and role == 'triage':
            self._offer = observed
        return observed


def _jobs():
    """Two stock repairs and one seeded regression. No model or hidden panel data."""
    examples = (
        ('lamp', 'Round intensity percent to the nearest duty level, ties upward.',
         'x * 255 // 100', '(x * 255 + 50) // 100', (50, 128), (100, 255)),
        ('freight', 'Count six-item cartons required to ship all items.',
         'x // 6', '(x + 5) // 6', (7, 2), (12, 2)),
        ('deposit', 'Return the refundable amount less a three-unit fee, floored at zero.',
         'x - 3', '0', (1, 0), (10, 7)),
    )
    for mission, rule, old, new, edge, ordinary in examples:
        cases = {'test_order.py': 'import unittest\nfrom order import evaluate\n'
                 'class TestOrder(unittest.TestCase):\n'
                 f'    def test_edge(self): self.assertEqual(evaluate({edge[0]}), {edge[1]})\n'
                 f'    def test_ordinary(self): self.assertEqual(evaluate({ordinary[0]}), {ordinary[1]})\n'}
        files = {'rule.py': f'def compute(x): return {old}\n',
                 'order.py': 'from rule import compute\ndef evaluate(x): return compute(x)\n'}
        job = PracticeJob(mission, rule, files, cases, ('test_order.TestOrder.test_edge',
                          'test_order.TestOrder.test_ordinary'), 'builder', 'qa')
        yield job, replace(job, files={**files, 'rule.py': f'def compute(x): return {new}\n'})


def _arm(sharing):
    launches = reuses = 0
    rows = []
    for original, changed in _jobs():
        review = PracticeReview(sharing=sharing)
        first = review.observe(original, 'triage')
        second = review.observe(original, 'implementation')
        candidate = review.observe(changed, 'integration')
        final = review.observe(changed, 'audit')
        eng.require(first == second and first.failed and candidate == final, 'inconsistent replay')
        launches += review.launches
        reuses += review.reuses
        rows.append(dict(mission=original.mission, original=first.evidence, final=final.evidence,
                         initial_failures=len(first.failed), final_failures=len(final.failed),
                         regressions=len(set(final.failed) - set(first.failed))))
    return dict(launches=launches, reuses=reuses, jobs=rows)


def compare():
    baseline, shared = _arm(False), _arm(True)
    eng.require(baseline['jobs'] == shared['jobs'], 'sharing changed the observed outcome')
    return dict(mode='SYNTHETIC_OFFLINE', budget_per_job=4, no_sharing=baseline, sharing=shared,
                model_calls=0, approvals=0, qualification=False,
                limitation='One trusted process, fixed candidates and two public checks per job. '
                           'This measures duplicate test executions only, with no team-quality inference.')


if __name__ == '__main__':
    print(json.dumps(compare(), sort_keys=True, indent=2))
