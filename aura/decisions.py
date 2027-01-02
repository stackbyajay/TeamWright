"""Select a reviewable design under a planning window, or hold it with reasons."""
import json
from pathlib import Path

from . import pace
from .design import preview
from .engineering import digest, require, unique_object
from .intake import read_answers
from .requirements_plan import _read, plan


def _choice(draft, profile, window):
    rec = draft['recommendation']
    selected = rec['selected']
    timing = pace.forecast(draft, profile)
    fits = window is None or timing['high'] <= window
    return dict(plan_id=draft['plan_id'], design_id=rec['design_id'], cap=selected['cap'],
                workers=rec['compute']['workers'], calls=rec['compute']['calls'],
                policy_minutes=selected, forecast=timing, fits_window=fits)


def _proposals(drafts, window):
    for draft in drafts:
        if draft['status'] != 'DRAFT':
            continue
        yield draft
        if window is None:
            continue
        # A hard minute budget makes design() prefer the smallest feasible
        # team. Faster admissible teams can still meet a tighter soft window.
        rec = draft['recommendation']
        for choice in rec['options']:
            if not choice['fits_deadline'] or choice['cap'] == rec['selected']['cap']:
                continue
            spec = dict(draft['design'], planned_cap=choice['cap'])
            offer = preview(spec)
            if offer['status'] == 'DRAFT':
                offer.update(design=spec, plan_id=digest([draft['plan_id'], spec]))
                yield offer


def decide(source, answers=None, *, cap=3, budget=None, window=None, history=(), mode='MANUAL'):
    require(window is None or type(window) is int and window > 0, 'use a positive window in seconds')
    require(mode in pace.MODES, 'choose a local execution mode')
    base = plan(source, answers, cap=cap, budget=budget)
    request = dict(base['request'], window=window, mode=mode)
    result = dict(version=1, request=request, dispatched=False, approved=False,
                  questions=base['questions'], issues=base['issues'], alternatives=[])
    if base['status'] != 'DRAFT':
        # No timing observation may waive an unresolved decision or a hard limit.
        result.update(action='ASK' if base['status']=='NEEDS_INPUT' else 'REVISE',
                      reason=base['next_action'])
    else:
        profile = pace.fit(history, mode) if history else None
        result['profile'] = profile
        drafts = {cap: base}
        if window is not None:
            for n in range(1, cap):
                drafts[n] = plan(source, answers, cap=n, budget=budget)
        proposals = {item['recommendation']['design_id']: item
                     for item in _proposals(drafts.values(), window)}
        result['alternatives'] = [_choice(item, profile, window) for item in proposals.values()]
        # Compare only designs already admitted by the original hard constraints.
        # A target permits conserving seats. Without one, keep the original proposal.
        options = sorted(result['alternatives'], key=lambda o: (
            not o['fits_window'], o['cap'], o['calls'], o['forecast']['high'], o['workers']))
        result['alternatives'] = options
        chosen = options[0]
        if not chosen['fits_window']:
            result.update(action='HOLD', reason='No eligible staffing proposal fits the target window.',
                          shortest_high_seconds=min(o['forecast']['high'] for o in options))
        else:
            draft = proposals[chosen['design_id']]
            result.update(action='PRESENT', selected=chosen, design=draft['design'],
                          reason=('Fewest active seats meeting the target, then fewest calls and shortest high scenario.'
                                  if window else 'Keep the original plan and report its expected duration.'),
                          first_after_confirmation=draft['delegation']['first_after_confirmation'])
    result['decision_id'] = digest(result)
    return result


def track(decision, run, history=()):
    """Recompute the selection, then check a running or finished design without dispatch."""
    require(isinstance(decision, dict) and decision.get('action') == 'PRESENT'
            and isinstance(decision.get('request'), dict)
            and decision['request'].keys() == {'source','answers','cap','budget','window','mode'},
            'use a presentable decision')
    fresh = decide(**decision['request'], history=history)
    require(digest(decision) == digest(fresh), 'decision or timing history changed')
    state, clock = pace.observe(run)
    chosen = decision['selected']
    require(clock['mode'] == decision['request']['mode']
            and state['plan']['scope']['recommendation']['design_id'] == chosen['design_id']
            and state['cap'] == chosen['cap'], 'mission does not match the selected design and mode')
    if decision['profile']:
        for row in decision['profile']['observations']:
            require(row['mission'] != state['id'] and row['completed_at'] < state['events'][0]['at'],
                    'use only history completed before this mission')
    low, high = (chosen['forecast'][k] for k in ('low', 'high'))
    overall = clock['overall']
    elapsed = overall['actual_seconds']
    outcome = overall['outcome']
    finished = overall['stage'] == 'READY_FOR_REVIEW' and clock['integration'] == 'PASS'
    if outcome in ('FAILED','CANCELLED','UNVERIFIED'):
        action, result = 'STOP', outcome
    elif finished:
        action = 'OWNER_REVIEW'
        result = 'EARLY' if elapsed < low else 'LATE' if elapsed > high else 'ON_TIME'
    elif state['state'] == 'JOINING' and state['join_until'] <= clock['observed_at']:
        action, result = 'ESCALATE', 'INTEGRATION_LEASE_DUE'
    elif any(t['outcome'] in ('FAILED','BLOCKED','CANCELLED','STALLED','OVERRUN')
             for t in clock['tasks'].values()) or elapsed > high or outcome == 'OVERRUN':
        action, result = 'ESCALATE', 'FOLLOW_UP'
    else:
        action, result = 'MONITOR', 'IN_PROGRESS'
    return dict(action=action, result=result, mission=clock['mission'], decision_id=fresh['decision_id'],
                estimate_seconds=[low, high], elapsed_seconds=elapsed, policy_outcome=outcome,
                alerts=clock['alerts'], dispatched=False, approved=False)


def command(args):
    if args.observe:
        previous = json.loads(_read(args.observe, 16*1024*1024), object_pairs_hook=unique_object)
        require(not args.answer and all(x is None for x in
                (args.cap, args.budget, args.window, args.write, args.mode)),
                'observe with the run, saved decision and original history only')
        return track(previous, args.path, args.history)
    answers = read_answers(args.answer)
    require(all(item.partition('=')[2] == answers[item.partition('=')[0]] for item in args.answer),
            'use exact choice text without surrounding spaces')
    record = decide(_read(args.path, 256*1024), answers, cap=3 if args.cap is None else args.cap,
                    budget=args.budget, window=args.window, history=args.history, mode=args.mode or 'MANUAL')
    if record['action'] == 'PRESENT' and args.write:
        with args.write.open('x', encoding='utf-8') as stream:
            json.dump(record['design'], stream, indent=2)
            stream.write('\n')
    return record


def add_cli(sub):
    cmd = sub.add_parser('decide', help='Select staffing or follow a saved decision without dispatch')
    cmd.add_argument('path', type=Path, help='structured brief, or run directory with --observe')
    cmd.add_argument('--history', type=Path, action='append', default=[], help='verified earlier run directory')
    cmd.add_argument('--observe', type=Path, help='compare a mission to a saved decision JSON')
    cmd.add_argument('--answer', action='append', default=[], metavar='ID=VALUE')
    cmd.add_argument('--mode', choices=pace.MODES, help='local timing class, default MANUAL')
    cmd.add_argument('--cap', type=int, help='maximum concurrent builders')
    cmd.add_argument('--budget', type=int, help='original hard planning deadline in minutes')
    cmd.add_argument('--window', type=int, help='target duration in seconds')
    cmd.add_argument('--write', type=Path, help='create a new design file only for PRESENT')
    cmd.set_defaults(handler=command)
