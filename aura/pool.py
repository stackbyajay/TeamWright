"""Run one bounded wave of approved proposals, leaving submission to the operator."""
from contextlib import redirect_stderr, redirect_stdout
import multiprocessing
from multiprocessing.connection import wait
import os
from pathlib import Path
import time

from . import intake, manager, profiles, providers, worker
from .engineering import require
from .progress import proposal_stage
from .queue import Queue, identity
from .resource import ResourceBusy


SUCCESS = frozenset({'AWAITING_INSPECTION', 'SUBMITTED', 'CHECKING', 'VERIFIED'})


def _approved(root, config):
    # Re-read the original project and agreement. A snapshot alone checks the
    # saved inputs against the database but cannot detect an edited project.
    require((root / 'run.identity.json').is_file(), 'missing approved run identity')
    state = Queue(root / 'run.db').snapshot()
    scope = state['plan'].get('scope', {})
    agreement = scope.get('agreement', {})
    require(state.get('protocol') == 2 and scope.get('approval') == 'explicit'
            and scope.get('status') == 'ACCEPTED' and 'recommendation' in scope
            and state['attempt_limit'] == agreement.get('attempt_limit') == 1,
            'parallel execution requires a confirmed, single-attempt design')
    if config is not None:
        worker.check_provider_consent(agreement, config)
    intake.ensure_current(root, state)
    return state


def _produce(root, config, mission, name, ticket, claimed, profile):
    """One process per task gives each provider its own main-thread deadline."""
    def mark_pickup():
        claimed.value = True

    # Neither adapter output nor provider exception text belongs in CLI JSON.
    with open(os.devnull, 'w') as sink, redirect_stdout(sink), redirect_stderr(sink):
        # Native libraries and adapter subprocesses can write to these descriptors
        # directly. Only redirect them inside this disposable worker.
        os.dup2(sink.fileno(), 1)
        os.dup2(sink.fileno(), 2)
        try:
            current = _approved(root, config)
            task = current['tasks'][name]
            require(identity(current) == mission and current['state'] == 'OPEN'
                    and task.get('ticket') == ticket, 'assignment changed')
            outbox = root / 'outbox' / f'{name}-1.json'
            require(outbox.is_file() and outbox.read_bytes() == manager.encoded(manager.assignment(current, name)),
                    'wrong assignment packet')
            # Transactional pickup inside generate arbitrates with other waves
            # and single-task consumers before the first provider request.
            worker.generate(Queue(root / 'run.db'), current, name, config,
                            root / 'proposals' / f'{name}-1.json', on_pickup=mark_pickup, profile=profile)
        except ResourceBusy:
            if not claimed.value:
                claimed.value = -1  # No pickup. Distinguish the hold from a crashed worker.
            raise SystemExit(1) from None
        except Exception:
            raise SystemExit(1) from None


def _outcome(root, state, name, ticket, exitcode, *, busy=False):
    if state['state'] == 'CANCELLED':
        return 'CANCELLED'
    for event in reversed(state['events']):
        if event['action'] == 'BUILD_FAILED' and event['ticket'] == ticket:
            return event['failure']
    task = state['tasks'][name]
    if (task.get('ticket') == ticket and task.get('worker') == 'provider-' + name
            and task['state'] in ('SUBMITTED', 'CHECKING', 'VERIFIED')):
        # The operator can inspect and advance a fast result while siblings run.
        return task['state']
    if task['state'] == 'BLOCKED' and any(h['ticket'] == ticket for h in task['history']):
        return 'BLOCKED'
    if task.get('ticket') != ticket or task['state'] != 'BUILDING':
        return 'STALE'
    if busy and 'worker' not in task:
        return 'RESOURCE_BUSY'
    if exitcode != 0 or task.get('worker') != 'provider-' + name:
        return 'INTERRUPTED'
    return proposal_stage(root, state, name, dict(task))


def run_wave(run: Path, config: dict | None, *, supervisor=None, routing_file=None, task_id=None) -> dict:
    """Attempt only this wave's unoccupied tickets. No automatic retries.

    The queue, not process exit, determines whether a result is admissible.
    A crashed worker's pickup stays reserved through expiry: a competing
    coordinator must never clear another consumer's live reservation.
    """
    root = Path(run).resolve()
    require((config is None) == (routing_file is not None), 'select one dispatch mode')
    if config is not None:
        providers.validate(config)
    initial = _approved(root, config)
    routed = 'routing' in initial['plan']['scope']['recommendation']
    require(routed == (routing_file is not None), 'use supervise for routed work and parallel otherwise')
    allowed = initial['tasks']
    if supervisor is not None:
        from .hierarchy import managed_tasks
        allowed = managed_tasks(initial['plan']['scope'], supervisor)
    if task_id is not None:
        require(routed and task_id in allowed, 'task outside the assigned team')
        allowed = [task_id]
    if initial['state'] != 'OPEN':
        return {}
    if config is not None and 'key_env' in config:
        providers._key(config)  # Presence only, before issuing or picking up work.
    mission = identity(initial)
    dispatched = manager.dispatch(root, detailed=True, manager=supervisor, only=task_id)
    queue = Queue(root / 'run.db')
    state = queue.snapshot()
    require(identity(state) == mission, 'mission changed during dispatch')
    if state['state'] != 'OPEN':
        return {}
    tickets = {name: task['ticket'] for name, task in state['tasks'].items()
               if name in allowed and task['state'] == 'BUILDING' and 'worker' not in task
               and dispatched['tasks'][name]['stage'] == 'AWAITING_PICKUP'}
    require(len(tickets) <= state['cap'], 'too many reserved assignments')
    # Only resolve runnable owners. One unavailable profile must not discard
    # another team's eligible work, or consume the unavailable owner's ticket.
    selected, held = {}, {}
    for name in tickets:
        if not routed:
            selected[name] = (None, config)
            continue
        try:
            route = worker.assigned(state, name)
            label, settings = profiles.selected(routing_file, route['profile'])
            worker.check_route(state, name, label, settings)
            worker.check_provider_consent(state['plan']['scope']['agreement'], settings)
            if 'key_env' in settings:
                providers._key(settings)
            selected[name] = label, settings
        except (OSError, ValueError, KeyError, TypeError):
            held[name] = 'PROFILE_UNAVAILABLE'
    tickets = {name: tickets[name] for name in selected}
    if not tickets:
        return held
    context = multiprocessing.get_context('spawn')
    # Allow interpreter startup and receipt I/O outside the provider timeout.
    # This fallback also bounds an unresponsive custom adapter.
    seconds = state['plan']['scope']['recommendation']['compute']['seconds_per_call']
    stop = time.monotonic() + max(min(seconds, settings.get('timeout', seconds))
                                  for _, settings in selected.values()) + 5
    jobs = {}
    # Only the child that commits the pickup can report the provider's
    # outcome. A rival may already have completed and cleared this ticket.
    claimed = {}
    try:
        for name, ticket in tickets.items():
            claimed[name] = context.RawValue('b', False)
            label, settings = selected[name]
            job = context.Process(target=_produce, args=(root, settings, mission, name, ticket, claimed[name], label))
            job.start()
            jobs[name] = job
        while any(job.is_alive() for job in jobs.values()):
            remaining = stop - time.monotonic()
            if remaining <= 0:
                break
            live = [job.sentinel for job in jobs.values() if job.is_alive()]
            if live:
                wait(live, timeout=min(remaining, 0.5))
            state = queue.snapshot()
            require(identity(state) == mission, 'mission changed during generation')
            if state['state'] == 'CANCELLED':
                break
    finally:
        exits = {}
        for name, job in jobs.items():
            if job.is_alive():
                job.kill()
            job.join()
            exits[name] = job.exitcode
            job.close()
    state = queue.snapshot()
    require(identity(state) == mission, 'mission changed during generation')
    pickups = {e['ticket'] for e in state['events'] if e['action'] == 'PICKUP'}
    return held | {
        name: _outcome(root, state, name, ticket, exits[name], busy=claimed[name].value < 0)
        for name, ticket in tickets.items() if claimed[name].value > 0 or ticket not in pickups
    }
