"""Programme-manager view of reserved work and proposals awaiting inspection."""
from pathlib import Path

from .dialogue import read
from .engineering import inspect_proposal
from .manager import assignment, encoded, overview
from .queue import Queue, task_window
from .worker import check_origin


def proposal_stage(root, state, name, info):
    """A pickup records intent, not worker liveness. Publication takes two file writes."""
    worker = info['worker']
    filename = f"{name}-{info['attempt']}.json"
    proposal = root / 'proposals' / filename
    receipt = root / 'receipts' / filename
    try:
        outbox = root / 'outbox' / filename
        if not outbox.exists():
            return 'MISSING_PACKET'
        if not outbox.is_file() or outbox.read_bytes() != encoded(assignment(state, name)):
            return 'INVALID_ARTIFACTS'
        present = proposal.exists(), receipt.exists()
        if not any(present):
            if state['tasks'][name].get('receipt_id'):
                return 'INCOMPLETE_ARTIFACTS'
            if not worker:
                return 'AWAITING_PICKUP'
            return 'PROVIDER_RESERVED' if worker == 'provider-' + name else 'WORKER_RESERVED'
        if worker != 'provider-' + name:
            return 'INVALID_ARTIFACTS'
        if not all(present):
            return 'INCOMPLETE_ARTIFACTS'
        if not all(path.is_file() for path in (proposal, receipt, root / 'outbox' / filename)):
            return 'INVALID_ARTIFACTS'
        answer = read(proposal)
        check_origin(root, state, name, worker, answer)
        inspect_proposal(state['plan']['jobs'][name], state['tasks'][name]['ticket'], answer)
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError,
            OverflowError, RecursionError):
        # Never echo a parser exception or publish the contents of an invalid proposal.
        return 'INVALID_ARTIFACTS'
    info.update(owner='human', wait_reason='INSPECTION',
                proposal=str(proposal), receipt=str(receipt))
    return 'AWAITING_INSPECTION'


_ACTIONS = {
    'AWAITING_ANSWER': 'Have the assigned engineer answer the open question before pickup.',
    'AWAITING_PICKUP': 'Start a worker for this ticket.',
    'MISSING_PACKET': 'Run follow to restore the packet for the existing ticket.',
    'PREREQUISITE_FAILED': 'Escalate the failed prerequisite. This task cannot start.',
    'PROVIDER_RESERVED': 'Wait for the proposal or lease expiry. Do not repeat the request.',
    'WORKER_RESERVED': 'Follow up with the assigned worker before the lease expires.',
    'INCOMPLETE_ARTIFACTS': 'Recheck after publication. Escalate missing evidence without retrying.',
    'INVALID_ARTIFACTS': 'Stop and reconcile the original proposal, receipt and outbox ticket.',
    'AWAITING_INSPECTION': 'Inspect the proposal before submitting it under the recorded worker.',
    'PEER_REVIEW': 'Inspect the submission and record a decision for this exact handle.',
    'SUBMITTED': 'Review the submitted source and handle before authorising trusted checks.',
    'CHECKING': 'Await independent verification.',
    'VERIFIED': 'Preserve the accepted result.',
    'EXPIRED': 'Escalate the expired reservation. Reject late results.',
    'BLOCKED': 'Escalate the failure and review the attempt budget.',
    'CANCELLED': 'No more work. Discard late results.',
    'DEPENDENCY': 'Await verification of the listed prerequisites.',
    'CAPACITY': 'Await a free reservation.',
    'MODEL_BACKOFF': 'Wait for the owner-reviewed task backoff; do not route to a different model.',
    'DISPATCH': 'Dispatch eligible work.',
    'ARTIFACT_CONFLICT': 'Reconcile artifacts for this unclaimed task before reserving it.',
    'WORKFORCE_HOLD': 'Check this employee and the current knowledge and skill records before dispatch.',
    'MISSING_HANDOFF': 'Reconcile the prerequisite record before assigning this task.',
    'MISSION_CLOSED': 'Dependent work cannot start on this closed mission.',
}


def progress(run, *, state=None, conflicts=()):
    """Observe the existing queue without dispatching, submitting or running candidates."""
    root = Path(run)
    if state is None:
        state = Queue(root / 'run.db').snapshot()
    window, held, admissions, orphaned = task_window(root, state)
    report = overview(state, window=window)
    if 'recommendation' not in (report['scope'] or {}):
        return report

    from .hierarchy import hierarchy
    from .programme import programme
    report.update(inspections=[], issues=[], hierarchy=hierarchy(report['scope']))
    # A failed prerequisite is final for this one-attempt design. Propagate its
    # owner through the dependency graph even if an independent job is still open.
    failures = {k: {k} for k, t in state['tasks'].items() if t['state'] == 'BLOCKED'}
    for name, job in state['plan']['jobs'].items():
        if state['tasks'][name]['state'] == 'QUEUED':
            failures[name] = set().union(*(failures.get(k, set()) for k in job['needs']))
    for name, info in report['tasks'].items():
        stage = 'PEER_REVIEW' if info.get('wait_reason') == 'PEER_REVIEW' else info['state']
        if stage == 'BUILDING':
            stage = 'INVALID_ARTIFACTS' if name in conflicts else proposal_stage(root, state, name, info)
        elif stage == 'QUEUED':
            from .task_override import cooled
            import time
            stage = info['wait_reason']
            if stage in ('CAPACITY', 'DISPATCH') and not cooled(report['scope']['recommendation'], name, time.time()):
                stage = info['wait_reason'] = 'MODEL_BACKOFF'
            if failures.get(name):
                info['blocked_by'] = sorted(failures[name])
                if state['state'] == 'OPEN':
                    stage = 'PREREQUISITE_FAILED'
                    info['wait_reason'] = stage
        elif stage == 'BLOCKED':
            last = next(e for e in reversed(state['events']) if e.get('task') == name)
            if last['action'] == 'EXPIRED':
                stage = 'EXPIRED'
            elif last['action'] == 'BUILD_FAILED':
                info['failure'] = last['failure']

        rows = state.get('coaching',{}).get(name)
        if rows and 'verified_source' in rows:
            # Programme status is metadata only. Never copy producer source onto the board.
            info['verified_source'] = rows['verified_source']['ref']
        elif rows:
            from .coaching import pending
            info['coaching'] = rows
            if stage == 'AWAITING_PICKUP' and pending(rows):
                stage = 'AWAITING_ANSWER'
                info.update(owner=info['builder'], wait_reason='CLARIFICATION')
                report.setdefault('clarifications',[]).append(name)
        # Cancellation closes the alert without deleting a terminal review.
        if state['state']=='CANCELLED' and info['state']=='BLOCKED':
            stage = 'CANCELLED'
            info['owner'] = None
        if name in orphaned:
            stage = 'ARTIFACT_CONFLICT'
            info.update(owner='programme', wait_reason=stage)
        if name in admissions:
            stage = 'WORKFORCE_HOLD'
            info.update(owner='programme', wait_reason=stage)
        if name in held:
            stage = 'MISSING_HANDOFF'
            info.update(owner=info['manager'], wait_reason=stage)
            report['issues'].append(name)
        if stage == 'AWAITING_INSPECTION':
            report['inspections'].append(name)
        elif stage in ('MISSING_PACKET', 'INCOMPLETE_ARTIFACTS', 'INVALID_ARTIFACTS', 'BLOCKED', 'EXPIRED'):
            report['issues'].append(name)
            if info['state'] == 'BUILDING':
                info.update(owner=info['manager'], wait_reason='EVIDENCE')
        info.update(stage=stage, next_action=_ACTIONS[stage])

    if report['state'] == 'OPEN' and report['next_owner'] == 'programme':
        if report['inspections']:
            report.update(next_owner='human', next_action='Inspect outstanding proposals before submission')
        elif report['issues']:
            report.update(next_action='Investigate task issues and continue independent work')
        elif report.get('clarifications'):
            name = report['clarifications'][0]
            report.update(next_owner=report['tasks'][name]['builder'],
                          next_action='Answer the manager question for ' + name)
    report['programme'] = programme(state, report)
    if 'routing' in report['scope']['recommendation']:
        from .supervision import supervision
        board = report['supervision'] = supervision(root, state, report)
        from .recovery import advice
        board['recovery'] = advice(state, board)
        if board['admission_holds'] and not board['ready']:
            report.update(next_owner=board['next_owner'],next_action=board['next_action'])
        gaps = board['evidence_gaps']
        if gaps or board['integration']['status']=='UNVERIFIED':
            report['issues'] = sorted(set(report['issues'] + gaps))
            report.update(next_owner=board['next_owner'], next_action=board['next_action'],
                          integration=board['integration']['status'], join_ready=False)
            report['progress']['verified'] = len(board['preserved'])
            report['inspections'] = [k for k in report['inspections'] if k not in gaps]
            from .organisation import reports
            report['groups'] = reports(state, unverified=gaps)
            for name in gaps:
                for item in (report['tasks'][name], board['tasks'][name]):
                    item.update(evidence_gap=True, owner='programme', next_action=board['next_action'])
                    if item['stage'] not in ('ARTIFACT_CONFLICT','INVALID_ARTIFACTS','INCOMPLETE_ARTIFACTS','MISSING_PACKET'):
                        item['stage'] = 'EVIDENCE_GAP'
            if not board['approval_current']:
                report.update(dispatchable=[], eligible=[])
            report['programme'] = programme(state, report)
            report['programme']['replan_allowed'] = board['replan_allowed']
    return report
