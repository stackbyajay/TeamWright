"""Reconcile the saved local evidence with the exact sources and current fixtures."""
import json
from pathlib import Path

from .engineering import digest, inspect_proposal, integrate, load_project, require, unique_object, verify
from .organisation import assemble, authorize
from . import peer_review as peers
from .queue import independent_worker, validate, worker_identity
from .intake import rebuild


def audit(project, folder, *, rerun=False):
    root = Path(folder)
    saved = json.loads((root/'evidence.json').read_text(),object_pairs_hook=unique_object)
    if 'scope' in saved['plan']:
        plan = rebuild(project, saved)
    else:  # Prior evidence has no intake record.
        plan = load_project(project)
        if 'organisation' in saved['plan']:
            plan['organisation'] = assemble(plan['jobs'])
    if 'agreement' in plan.get('scope',{}):
        locked = json.loads((root/'requirements.json').read_text(),object_pairs_hook=unique_object)
        require(digest(locked)==digest(plan['scope']), 'requirements record differs from accepted scope')
    validate(plan)
    from .diagnosis65 import check_plan
    check_plan(plan)
    require(digest(saved['plan']) == saved['plan_id'] == digest(plan)
            and list(plan['jobs']) == list(saved['plan']['jobs']), 'different mission inputs')
    require(saved['state']=='READY_FOR_REVIEW' and set(saved['tasks'])==set(plan['jobs']),
            'incomplete mission')
    peers.validate_history(saved)
    if 'execution' in saved:
        from .execute import validate_results
        validate_results(saved, complete=True)
    _timeline(saved, root)
    if 'routing' in plan.get('scope',{}).get('recommendation',{}):
        from .worker import recheck
        recheck(root, saved, saved['tasks'])
        require(saved['events'][-1].get('integration_id')==digest(saved['integration']),
                'changed integration record')
    changes, expected, inventories = {}, {}, {}
    join = saved['integration']
    require(join['status']=='PASS' and join['reviewer'].strip(),'missing integration approval')
    require('integrated' in join['suites'], 'missing integration suite')
    legacy = 'subtests' not in join['suites']['integrated']
    for key,job in plan['jobs'].items():
        task = saved['tasks'][key]
        require(task['state']=='VERIFIED' and task['history'], 'unverified task')
        last = task['history'][-1]
        from .worker import check_origin
        check_origin(root, saved, key, task.get('worker'), task['proposal'])
        code = task['proposal']['files']
        changes[key] = code
        require(task['ticket']==last['ticket']==task['proposal']['ticket']
                and set(code)==set(job['files']) and code != job['files']
                and last['status']=='PASS' and digest(code)==last['candidate'],
                'different submitted candidate')
        authors = set(task['contributors'])
        require(last['builder']==task['builder'] and task['builder'].strip().casefold() in authors
                and last['reviewer'].strip() and last['reviewer'].strip().casefold() not in authors
                and join['reviewer'].strip().casefold() not in authors, 'invalid review assignment')
        if 'organisation' in plan:
            org = plan['organisation']
            a = org['assignments'][key]
            require(a['builder']==task['builder'] and a['reviewer']==last['reviewer']
                    and org['integration_reviewer']==join['reviewer'], 'wrong role')
        original = last['baseline']
        require(original['status']=='FAIL' and original['failures'] > 0
                and original['suite']==digest(job['public'])
                and original['source']==digest(job['files']), 'missing baseline failure')
        for stage in ('public','private'):
            baseline = original if stage=='public' else last['private_baseline']
            require(baseline['source']==digest(job['files']) and baseline['suite']==digest(job[stage]),
                    'wrong baseline inputs')
            _counts(baseline)
            _subtests(last[stage], baseline, legacy)
            inventories[key+'/'+stage] = last[stage]
            _check(last[stage], job[stage], digest(code),baseline['ids'])
            expected[key+'/'+stage] = job[stage]
    expected['integrated'] = plan['final']
    from . import mission57
    mission57.replay(join, plan['final'], changes)
    all_files = {n:text for files in changes.values() for n,text in files.items()}
    actual = root/'candidate'
    require({p.name for p in actual.iterdir()}==set(all_files) and
            all((actual/n).read_bytes()==text.encode() for n,text in all_files.items()),
            'candidate on disk differs')
    require(join['candidate']==digest(all_files) and set(join['suites'])==set(expected),
            'wrong combined candidate or missing suite')
    count = 0
    for label, tests in expected.items():
        row = join['suites'][label]
        _check(row, tests, digest(all_files),row['baseline_ids'])
        _subtests(row, row, legacy, 'baseline_subtests')
        if label in inventories:
            require(row['ids']==inventories[label]['ids'], 'component and integration inventory disagree')
            _subtests(row, inventories[label], legacy)
        count += row['ran']
    if rerun:
        for name, job in plan['jobs'].items():
            t = saved['tasks'][name]
            previous = t['history'][-1]
            replay = verify(job, t['ticket'], t['proposal'], builder=t['builder'],
                            reviewer=previous['reviewer'])
            require(replay['status']=='PASS', 'repair or baseline did not reproduce: '+name)
            for part in ('baseline','private_baseline','public','private'):
                fields = ['status','ran','failures','errors','ids']
                if not legacy:
                    fields.extend(('subtests','failed_ids','error_ids'))
                require(all(replay[part][k]==previous[part][k] for k in fields),
                        'fresh result changed: '+name+'/'+part)
        fresh = integrate(plan['jobs'], changes, plan['final'])
        require(fresh['status']=='PASS' and all(fresh['suites'][k]['ids']==r['ids'] and
                (legacy or fresh['suites'][k]['subtests']==r['subtests'])
                for k,r in join['suites'].items()), 'fresh integration did not reproduce')
    decisions = [e for e in saved['events'] if e['action'] == 'PEER_REVIEW']
    summary = dict(peer_reviews=len(decisions),
                   peer_rejections=sum(e['decision'] == 'REQUEST_CHANGES' for e in decisions))
    return dict(**(summary if peers.owners(saved) else {}), consistency='PASS', scope='CHECKED' if 'scope' in plan else 'UNRECORDED',
                agreement_source=plan.get('scope',{}).get('agreement',{}).get('source',
                    'historical_automatic' if 'scope' in plan else 'UNRECORDED'),
                saved_failure_ids='UNRECORDED' if legacy else 'CHECKED', saved_subtests='UNRECORDED' if legacy else 'MATCH',
                baseline_replay='PASS' if rerun else 'NOT_TESTED', rerun='PASS' if rerun else 'NOT_TESTED',
                tasks=len(changes), test_methods=count, source=digest(all_files))


def _subtests(row, other, legacy, name='subtests'):
    if not legacy:
        for record in (row, other):
            for key, count in [('failed_ids','failures'),('error_ids','errors')]:
                ids = record.get(key)
                require(isinstance(ids,list) and len(ids)==record[count] and
                        all(isinstance(x,str) and x.strip() for x in ids),
                        'failure case identity mismatch')
    if legacy:
        require('subtests' not in row and name not in other, 'mixed evidence versions')
    else:
        values = row['subtests']
        require(isinstance(values,list) and all(isinstance(x,str) and x for x in values)
                and values==sorted(values) and values==other[name], 'subtest inventory mismatch')


def _check(record, tests, source, inventory):
    _counts(record)
    require(record['status']=='PASS' and record['runner_exit']==0 and record['source']==source
            and record['suite']==digest(tests) and record['ids']==inventory
            and record['ran']==len(inventory)>0 and not any(record[k] for k in
                ('failures','errors','unexpected','expected','skipped')), 'inconsistent suite evidence')


def _counts(row):
    for key in ('ran','runner_exit','failures','errors','skipped','expected','unexpected'):
        require(type(row[key]) is int and row[key]>=0, 'negative or invalid test count')
    ids = row['ids']
    require(isinstance(ids,list) and len(ids)==row['ran']>0 and
            all(isinstance(name,str) and name.strip() for name in ids), 'bad test inventory')
    require(row['runner_exit']==0 and not any(row[k] for k in ('skipped','expected','unexpected')),
            'incomplete test run')
    status = 'ERROR' if row['errors'] else 'FAIL' if row['failures'] else 'PASS'
    require(row['status']==status, 'outcome contradicts counts')


def _schedule(saved, root=None):
    """Validate causal ordering across tasks as well as each individual history."""
    from math import isfinite
    import re
    from .coaching import validate_history
    validate_history(saved, root)

    def number(n):
        return type(n) in (int,float) and isfinite(n)

    agreement = saved['plan'].get('scope',{}).get('agreement',{})
    if 'attempt_limit' in agreement:
        require(saved.get('protocol') == 2 and agreement['attempt_limit'] == saved['attempt_limit'],
                'changed launch budget or protocol')
    strict = saved.get('protocol') == 2
    cap = saved['cap']
    require(type(cap) is int and 1 <= cap <= 4, 'invalid slot count')
    jobs = saved['plan']['jobs']
    completed, occupied, tickets = set(), set(), set()
    workers = {}
    checks = set()
    last = None
    if strict and agreement:
        from datetime import datetime
        confirmed = datetime.fromisoformat(agreement['at'])
        require(confirmed.utcoffset() is not None, 'missing approval timezone')
        last = confirmed.timestamp()
    joining = None
    for i,event in enumerate(saved['events']):
        at = event['at']
        require(number(at) and (last is None or at >= last),'invalid event clock')
        last = at
        kind = event['action']
        if kind == 'CREATED':
            require(i == 0, 'second mission origin')
        elif kind == 'PEER_REVIEW' and 'task' not in event:
            require(joining is None and completed == set(jobs), 'out of order integration review')
        elif kind == 'JOIN':
            require(joining is None and completed == set(jobs) and not occupied,
                    'premature or duplicate integration')
            authorize(saved, None, 'join', event['reviewer'])
            independent_worker(saved,event['reviewer'])
            joining = at + 900
        elif kind == 'JOIN_EXPIRED':
            require(joining is not None and at >= joining and event['state']=='OPEN',
                    'premature or terminal integration expiry')
            joining = None
        elif kind == 'JOINED':
            require(i == len(saved['events'])-1 and joining is not None and at < joining,
                    'invalid integration completion')
        else:
            name = event.get('task')
            require(name in jobs and joining is None,'unrecognised event')
            if kind == 'CLAIM':
                from .task_override import cooled
                recommendation = saved['plan'].get('scope', {}).get('recommendation', {})
                require(cooled(recommendation, name, at), 'assignment started during model backoff')
                require(not {'workforce_hold','artifact_hold'} & event.keys() or 'delegation' in event,
                        'workforce hold outside delegation')
                if 'delegation' in event or agreement.get('delegation_version') == 1:
                    from .hierarchy import route
                    delegation = event.get('delegation')
                    require(isinstance(delegation,dict) and delegation ==
                            route(saved['plan']['scope'], name, delegation.get('requested_by')),
                            'missing or incorrect manager delegation')
                    window = [k for k in jobs if k not in occupied | completed
                              and set(jobs[k]['needs']) <= completed and cooled(recommendation, k, at)]
                    if 'evidence_hold' in event:
                        held = event['evidence_hold']
                        require('routing' in saved['plan']['scope']['recommendation']
                                and isinstance(held, list) and held
                                and held==[k for k in window if k in held and jobs[k]['needs']],
                                'invalid prerequisite evidence hold')
                        window = [k for k in window if k not in held]
                    from .team import window as team_window
                    recommendation = saved['plan']['scope']['recommendation']
                    if 'artifact_hold' in event:
                        conflicts = event['artifact_hold']
                        require('workforce' in recommendation.get('management', {})
                                and isinstance(conflicts, list) and conflicts
                                and conflicts == [k for k in window if k in conflicts] and name not in conflicts,
                                'invalid artifact hold')
                        window = [k for k in window if k not in conflicts]
                    if 'workforce_hold' in event:
                        holds = event['workforce_hold']
                        require('workforce' in recommendation.get('management', {})
                                and isinstance(holds, list) and holds
                                and holds == [k for k in window if k in holds] and name not in holds,
                                'invalid workforce hold')
                        window = [k for k in window if k not in holds]
                    window = team_window(recommendation, window, occupied)
                    require(name in window[:cap-len(occupied)], 'assignment outside eligible window')
                require(set(jobs[name]['needs']) <= completed, 'dependency not verified')
                require(len(occupied)<cap and name not in occupied|completed, 'invalid slot allocation')
                occupied.add(name)
                if strict or 'ticket' in event:
                    ticket = event.get('ticket')
                    require(isinstance(ticket,str) and re.fullmatch('[a-f0-9]{32}',ticket)
                            and ticket not in tickets,'reused or missing assignment ticket')
                    tickets.add(ticket)
                if strict:
                    require(number(event.get('until')) and at < event['until'] <= at + 3600,
                            'missing or invalid deadline')
            else:
                require(name in occupied, 'action outside occupied slot')
                if kind == 'PICKUP':
                    worker_identity(saved,name,event.get('worker'))
                    require(event['worker'].casefold() not in workers.values(), 'worker already occupied')
                    workers[name] = event['worker'].casefold()
                if kind == 'CHECK':
                    independent_worker(saved,event['reviewer'])
                    # A peer veto closes its own submission without using the verifier.
                    if event['reviewer'] not in peers.owners(saved):
                        if strict and 'organisation' in saved['plan']:
                            require(not checks, 'concurrent use of the same verifier')
                        checks.add(name)
                if kind == 'CHECKED' or (kind=='EXPIRED' and event['stage']=='CHECKING'):
                    checks.discard(name)
                if kind in ('BUILD_FAILED','SUBMIT') or (kind=='EXPIRED' and event['stage']=='BUILDING'):
                    workers.pop(name,None)
                if kind in ('CHECKED','BUILD_FAILED') or (kind=='EXPIRED' and event['stage']=='BUILDING'):
                    occupied.remove(name)
                if kind=='CHECKED' and event['status']=='PASS':
                    completed.add(name)


def _timeline(saved, root):
    events = saved['events']
    require(isinstance(events,list) and len(events)>=3 and events[0]['action']=='CREATED' and
            events[0]['plan']==saved['plan_id'], 'missing mission origin')
    limit = saved['attempt_limit']
    require(type(limit) is int and 1<=limit<=3, 'invalid attempt budget')
    for event in events:
        require('task' not in event or event['task'] in saved['tasks'], 'unrecognised task')
    _schedule(saved, root)
    final = events[-1]
    require(final['action']=='JOINED' and final['status']=='PASS' and
            final['candidate']==saved['integration']['candidate'] and events[-2]['action']=='JOIN'
            and events[-2]['reviewer']==saved['integration']['reviewer'], 'invalid final event')
    joins = [e for e in events if e['action']=='JOIN']
    require(type(saved['joins']) is int and len(joins)==saved['joins'] and 1<=len(joins)<=limit,
            'join attempts disagree')
    tickets = set()
    for name,t in saved['tasks'].items():
        trail = [e for e in events if e.get('task')==name]
        claims = [e for e in trail if e['action']=='CLAIM']
        submissions = [e for e in trail if e['action']=='SUBMIT']
        checked = [e for e in trail if e['action']=='CHECKED']
        require(type(t['attempt']) is int and 1<=t['attempt']<=limit and
                [e['attempt'] for e in claims]==list(range(1,t['attempt']+1)) and
                claims[-1]['builder']==t['builder'], 'inconsistent assignment history')
        require(len(submissions)==len(checked)==len(t['history'])>0 and
                [e['candidate'] for e in submissions]==[r['candidate'] for r in t['history']]
                and [e['status'] for e in checked]==[r['status'] for r in t['history']]
                and [r['builder'].strip().casefold() for r in t['history']]==t['contributors'],
                'inconsistent checks and submissions')
        _attempts(saved, root, name, trail, tickets)


def _attempts(saved, root, name, trail, tickets):
    """Match each submission and decision, including retries after lease expiry."""
    task = saved['tasks'][name]
    state = 'QUEUED'
    index = 0
    claim = None
    for event in trail:
        action = event['action']
        if action == 'CLAIM':
            require(state == 'QUEUED', 'claim out of order')
            claim = event
            authorize(saved, name, 'builder', claim['builder'])
            state = 'BUILDING'
            worker = None
            deadline = claim.get('until',float('inf'))
        elif action == 'PICKUP':
            require(state=='BUILDING' and worker is None and type(event['attempt']) is int
                    and event['attempt']==claim['attempt'] and event['ticket']==claim['ticket']
                    and event['builder']==claim['builder'] and isinstance(event['worker'],str)
                    and event['worker'].strip() and type(event['until']) in (int,float)
                    and event['at'] < event['until'] <= deadline, 'invalid pickup receipt')
            worker, deadline = event['worker'], event['until']
        elif action == 'BUILD_FAILED':
            require(state=='BUILDING' and event['at'] < deadline and type(event['attempt']) is int
                    and event['attempt']==claim['attempt'] and isinstance(event['ticket'],str)
                    and len(event['ticket'])==32
                    and event['ticket']==claim['ticket'] and event['builder']==claim['builder']
                    and event['ticket'] not in tickets
                    and event['failure'] in ('TIMEOUT','REQUEST_FAILED','INVALID_PROPOSAL'),
                    'invalid build failure')
            tickets.add(event['ticket'])
            state='QUEUED'
        elif action == 'SUBMIT':
            require(state == 'BUILDING' and event['at'] < deadline
                    and event.get('worker') == worker, 'late submission or wrong worker')
            state = 'SUBMITTED'
            check_count = 0
        elif action == 'PEER_REVIEW':
            require(state == 'SUBMITTED', 'peer review out of order')
        elif action == 'CHECK':
            require(state == 'SUBMITTED', 'review out of order')
            check_count += 1
            require(check_count <= saved['attempt_limit'], 'verification budget exceeded')
            reviewer = event['reviewer']
            # Peer rejections are already matched to their unexecuted history row.
            if reviewer not in peers.owners(saved):
                authorize(saved, name, 'reviewer', reviewer)
            require(isinstance(reviewer, str) and reviewer.strip()
                    and reviewer.strip().casefold() not in task['contributors'][:index+1],
                    'invalid reviewer')
            state = 'CHECKING'
            deadline = event['at'] + 180
        elif action == 'EXPIRED':
            require(state in ('BUILDING', 'CHECKING') and event['stage'] == state
                    and event['attempt'] == claim['attempt']
                    and (deadline == float('inf') or event['at'] >= deadline), 'invalid lease expiry')
            state = 'QUEUED' if state == 'BUILDING' else 'SUBMITTED'
        elif action == 'CHECKED':
            require(state == 'CHECKING' and event['at'] < deadline, 'missing or expired review')
            row = task['history'][index]
            index += 1
            ticket = row['ticket']
            require(isinstance(ticket, str) and len(ticket)==32 and ticket not in tickets
                    and ticket == claim.get('ticket',ticket)
                    and row['builder']==claim['builder'] and row['reviewer']==reviewer,
                    'inconsistent review or ticket')
            tickets.add(ticket)
            if row['status'] == 'PASS':
                require(type(task['checks']) is int and task['checks']==check_count,
                        'incorrect verification attempt count')
                state = 'VERIFIED'
            else:
                _returned(saved, root, name, claim['attempt'], row)
                state = 'QUEUED'
        else:
            raise ValueError('unexpected task event')
    require(state == 'VERIFIED' and task.get('worker') == worker, 'missing final task check or worker')


def _returned(saved, root, name, attempt, row):
    proposal = row.get('returned')
    if row['status'] == 'CHANGES_REQUESTED':
        reason = row.get('reason')
        require(isinstance(reason, str) and reason.strip() and len(reason)<=2048
                and row.get('execution')=='NOT_TESTED', 'invalid review feedback')
        # The initial pilot retained its original response as a separate JSON file.
        if proposal is None:
            require(Path(name).name == name, 'invalid task name')
            path = root/'returned'/f'{name}-{attempt}.json'
            require(path.is_file(), 'missing returned proposal')
            proposal = json.loads(path.read_text(), object_pairs_hook=unique_object)
    else:
        require(row['status'] in ('FAIL','ERROR','TIMEOUT') and 'baseline' in row
                and 'public' in row, 'invalid retry decision')
    if proposal is not None:
        job = saved['plan']['jobs'][name]
        require(inspect_proposal(job, row['ticket'], proposal) == row['candidate'],
                'wrong returned proposal')
