"""Independent local checks for an already measured integer-pipeline repair."""
from dataclasses import replace
import json
from pathlib import Path

from . import stage_repair
from .engineering import digest, require, unique_object
from .repair_session import RepairSession
from .verified_findings import PracticeJob, PracticeReview


def review(home, project, *, tests, inventory, reviewer):
    """Return the original on a veto. Never submit work or expose private cases."""
    home = Path(home)
    require((home / 'baseline.started').is_file(), 'missing public run')
    plan = json.loads((home / 'prediction.json').read_bytes(), object_pairs_hook=unique_object)
    require(plan['policy'] == digest(Path(stage_repair.__file__).read_text(encoding='utf-8')),
            'different repair policy')
    # Reconstruct the original job to authenticate the journal against the caller's
    # project. Do not call run(), which could finish a pending public assignment.
    public, checks, locks = stage_repair._suite(project['stages'], project['cases'])
    original = dict(project['files'])
    job = PracticeJob(project['name'], project['requirement'] + '\nPlan ' + digest(plan),
                      original, public, tuple(checks), 'integer-repair', 'public-runner')
    current = RepairSession(home / 'journal', job, components=locks).current()
    result = dict(status='HOLD', files=original, source=digest(original))
    if current['next_action'] != 'INDEPENDENT_REVIEW':
        return result
    require(type(reviewer) is str and reviewer.strip().casefold() not in
            ('', 'integer-repair', 'public-runner') and tests != public, 'independent review required')
    private = replace(job, tests=tests, inventory=tuple(inventory), verifier=reviewer)
    gate = PracticeReview(sharing=False, budget=3)
    candidate = replace(private, files=current['files'])
    try:
        before = gate.observe(private, 'triage')
        first = gate.observe(candidate, 'integration')
        audit = gate.observe(candidate, 'audit')
    except (OSError, ValueError, KeyError, TypeError):
        return result
    if not before.failed or first != audit or first.failed:
        return result
    require(digest(candidate.files) == current['revision'], 'changed candidate')
    return dict(status='AWAITING_HUMAN_REVIEW', files=candidate.files, source=current['revision'],
                evidence=digest([current['history'][-1], before.evidence, first.evidence, audit.evidence]))
