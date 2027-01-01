"""Candidate-first evaluation. Source inspection is mandatory, diagnosis is independent."""
from .change import compare_sources
from .engineering import require


def eligibility(original, proposed):
    """A syntactically valid functional edit earns inspection, never execution on its own."""
    state = compare_sources(original, proposed)['kind']
    return 'REVIEW' if state == 'CHANGED' else state


def disposition(assessment, *, cause_verified, attempt):
    require(type(cause_verified) is bool and type(assessment['qualified']) is bool
            and type(attempt) is int and attempt in (1, 2), 'missing explicit assessment')
    if assessment['qualified']:
        counts = assessment.get('counts')
        require(isinstance(counts, dict) and set(counts) == {'PASS','FAIL','ERROR','NOT_TESTED'}
                and all(type(n) is int and n >= 0 for n in counts.values())
                and assessment.get('failures') == [] and assessment.get('regressions') == [],
                'inconsistent verification evidence')
        require(assessment['state'] == 'VERIFIED' and assessment['complexity_met'] is True
                and assessment['correct'] is True and counts['PASS'] > 0
                and not any(counts[k] for k in ('FAIL','ERROR','NOT_TESTED'))
                and isinstance(assessment.get('restored'), list) and assessment['restored']
                and assessment['qa'],
                'cannot promote incomplete evidence')
        return 'OWNER_REVIEW' if cause_verified else 'EXPLANATION_REQUIRED'
    return 'RETRY' if attempt == 1 else 'ESCALATE'
