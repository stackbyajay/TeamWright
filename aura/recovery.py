"""Manager decisions from reconciled supervision. No queue writes or provider calls."""
from .engineering import digest, require


_ACTIONS = {
    'WORKFORCE_HOLD': 'Recheck the employee binding, reviewed facts and induction before assigning this task.',
    'APPROVAL_EVIDENCE_GAP': 'Restore the original project and approval records before proceeding.',
    'TIMEOUT': 'Compare startup, prompt and generation time with the call limit before proposing a new plan.',
    'IMPLEMENTATION_FAILED': 'Review the public contract and boundary cases. Keep private checks with quality.',
    'VERIFICATION_INCONCLUSIVE': 'Ask quality to reconcile the verifier and test inventory before assigning blame.',
    'CHANGES_REQUESTED': 'Review the rejection with quality and scope a correction for owner approval.',
    'REQUEST_FAILED': 'Check the approved provider and connection before proposing another assignment.',
    'INVALID_PROPOSAL': 'Review the required response format and output allowance before replanning.',
    'EXPIRED': 'Account for the spent reservation and reject late results. Do not repeat the request.',
    'RESOURCE_BUSY': 'Wait for the project member or shared device. Check active limits before pickup.',
    'PROFILE_UNAVAILABLE': 'Restore the approved settings before the unused reservation expires.',
    'EVIDENCE_GAP': 'Restore the original evidence and reconcile the affected handoffs before proceeding.',
    'INTEGRATION_EVIDENCE_GAP': 'Reconcile the recorded combined checks before accepting the result.',
    'INTEGRATION_EXPIRED': 'Confirm whether integration completed. Withhold acceptance until independently verified.',
    'INTEGRATION_FAILED': 'Check the assembled interfaces and expectations before proposing a revised plan.',
    'DEADLINE_AT_RISK': 'Review the remaining schedule with the lead and preserve all verification gates.',
    'DEADLINE_MISSED': 'Report the delay and request owner approval for any changed deadline.',
}


def _gate(state, board):
    status = board['integration']['status']
    if state['state'] == 'CANCELLED':
        return 'CANCELLED'
    if board['evidence_gaps'] or status == 'UNVERIFIED':
        return 'UNVERIFIED'
    if state.get('integration_rejection'):
        return 'WITHHELD'
    if state['state'] == 'BLOCKED' and state['joins']:
        return 'FAILED'
    if board['preserved'].keys() != state['tasks'].keys():
        return 'WITHHELD'
    if state['state'] == 'OPEN':
        from . import peer_review
        if peer_review.owners(state) and peer_review.panel_status(state, None)['pending']:
            return 'WITHHELD'
    return {('OPEN', 'NOT_TESTED'): 'READY', ('JOINING', 'IN_PROGRESS'): 'IN_PROGRESS',
            ('READY_FOR_REVIEW', 'PASS'): 'COMPLETE'}.get((state['state'], status), 'UNVERIFIED')


def _cause(state, board, item):
    key, reason = item['task'], item['reason']
    if key in board['evidence_gaps'] or reason == 'MISSING_HANDOFF':
        return 'EVIDENCE_GAP'
    if reason == 'VERIFICATION_FAILED':
        # A runner interruption or broken baseline cannot establish a code defect.
        review = state['tasks'][key]['history'][-1]
        for suite in ('public', 'private'):
            result = review.get(suite, {})
            if result.get('runner_exit') == 0 and result.get('status') in ('FAIL', 'ERROR'):
                return 'IMPLEMENTATION_FAILED'
        return 'VERIFICATION_INCONCLUSIVE'
    return reason if reason in _ACTIONS else 'EVIDENCE_GAP'


def _alternatives(scope, key, cause):
    if cause in ('APPROVAL_EVIDENCE_GAP', 'EVIDENCE_GAP', 'INTEGRATION_EVIDENCE_GAP'):
        return [], 'RECONCILE_EVIDENCE'
    if cause == 'RESOURCE_BUSY':
        return [], 'WAIT_FOR_RESOURCE'
    if cause == 'PROFILE_UNAVAILABLE':
        return [], 'RESTORE_APPROVED_PROFILE'
    if cause not in ('TIMEOUT', 'IMPLEMENTATION_FAILED', 'REQUEST_FAILED', 'INVALID_PROPOSAL'):
        return [], 'NOT_APPLICABLE'
    plan = scope['recommendation']
    record = plan.get('capacity', {}).get('tasks', {}).get(key)
    if not record:
        if 'delegation' in plan:
            decision = plan['delegation']['tasks'][key]
            selected = plan['routing']['assignments'][key]['profile']
            choices = decision['alternatives']
            if (decision['selected'] != selected or selected in choices
                    or any(decision['candidates'][p]['excluded'] for p in choices)):
                return [], 'RECONCILE_EVIDENCE'
            return list(choices), None if choices else 'NO_OTHER_FIT'
        return [], 'NO_CAPACITY_RECORD'
    from .capacity import eligible
    selected = plan['routing']['assignments'][key]['profile']
    if not eligible(record, plan) or record['profile'] != selected:
        return [], 'RECONCILE_EVIDENCE'
    choices = list(record['alternatives'])
    if any(name == selected or not eligible(record['comparisons'].get(name, {}), plan)
           for name in choices):
        return [], 'RECONCILE_EVIDENCE'
    return choices, None if choices else 'NO_OTHER_FIT'


def advice(state, board):
    """Propose follow-up from one board. Reassignment always needs a new agreement."""
    require(board['event_id'] == digest(state['events']) and board['mission'] == state['id'] and board['plan_id'] == state['plan_id']
            and board['state'] == state['state'], 'use the matching supervision snapshot')
    cases = []
    for item in board['escalations']:
        key = item['task']
        cause = _cause(state, board, item)
        if cause in ('INTEGRATION_FAILED', 'INTEGRATION_EXPIRED') and board['integration']['status'] == 'UNVERIFIED':
            continue  # Superseded by the integration evidence alert.
        choices, reason = _alternatives(state['plan']['scope'], key, cause)
        owner = 'programme' if cause in ('EVIDENCE_GAP', 'INTEGRATION_EVIDENCE_GAP') else item['owner']
        cases.append(dict(task=key, cause=cause, owner=owner, action=_ACTIONS[cause],
                          blocked=list(item.get('blocked_descendants', [])),
                          alternatives=choices, alternative_reason=reason))
    return dict(integration_gate=_gate(state, board), retained=sorted(board['preserved']),
                cases=cases, approval_required_for_changes=True)
