"""AURA command line. Use python3 -m aura --help."""
from argparse import ArgumentParser
import json
from pathlib import Path
import sqlite3
import subprocess
from . import profiles, providers, native, intake, lead, dialogue
import sys

from .audit import audit
from .repair import retry_advice
from .change import compare_sources
from .engineering import ROOT, require, inspect_proposal
from .manager import assignment, dispatch, dump, export, follow, initialise, overview
from .provider import propose
from .queue import Queue, handle


def replay(run, cap):
    """Replay the fixed PCM example. No model calls, no unreviewed inbox."""
    inputs = ROOT/'examples/pcm'
    candidate = ROOT/'evidence/pcm/candidate'
    initialise(run,inputs,cap)
    dialogue.respond(run,'yes',fixture=True)
    q = Queue(run/'run.db')
    for _ in range(2):
        dispatch(run)
        s = q.snapshot()
        for name, task in s['tasks'].items():
            if task['state'] != 'BUILDING':
                continue
            job = s['plan']['jobs'][name]
            files = {filename:(candidate/filename).read_text() for filename in job['files']}
            key = q.submit(name, dict(ticket=task['ticket'], files=files))
            result = q.check(name,'quality',key)
            require(result['status']=='PASS', 'saved proposal failed fresh verification')
        if overview(q.snapshot())['join_ready']:
            break
    q.join('quality')
    report = export(run)
    return dict(mode='REPLAY_SAVED_PCM_SOURCES', **report)


def output(obj):
    print(json.dumps(obj,indent=2),flush=True)


def parallel(args):
    """Generate one wave. Inspection, submission and verification remain separate."""
    from .pool import SUCCESS, run_wave
    from .progress import progress

    if args.command == 'supervise':
        label = 'approved-per-task'
        outcomes = run_wave(args.run, None, supervisor=args.manager,
                            routing_file=args.config, task_id=args.task)
    else:
        label, config = profiles.selected(args.config, args.profile, args.model)
        outcomes = run_wave(args.run, config, supervisor=args.manager)
    state = Queue(args.run/'run.db').snapshot()
    report = progress(args.run, state=state)
    # A concurrent coordinator may already have supplied a missing profile.
    temporary = {'PROFILE_UNAVAILABLE','RESOURCE_BUSY'}
    outcomes = {k:v for k,v in outcomes.items() if v not in temporary
                or report['tasks'][k]['stage']=='AWAITING_PICKUP'}
    held = [k for k,v in outcomes.items() if v in temporary]
    if held:
        board = report['supervision']
        board['ready'] = [k for k in board['ready'] if k not in held]
        for k in held:
            cause = outcomes[k]
            action = ('Wait for the project member or shared device. Reconcile conflicting active limits before pickup.'
                      if cause=='RESOURCE_BUSY' else 'Restore the approved provider configuration before pickup.')
            item = board['tasks'][k]
            item.update(stage=cause, owner='programme', next_action=action)
            report['tasks'][k].update(stage=cause, owner='programme', next_action=action)
            board['escalations'].append(dict(task=k, owner='programme', route=['programme','chief'],
                                               reason=cause, next_action=action))
        from .recovery import advice
        from .programme import programme
        board['recovery'] = advice(state, board)
        report['issues'] = sorted(set(report['issues'] + held))
        from .organisation import reports
        report['groups'] = reports(state, unverified=held+board['evidence_gaps'])
        report['programme'] = programme(state, report)
        report['programme']['replan_allowed'] = board['replan_allowed']
        if not report['inspections']:
            board.update(next_owner='programme', next_action=action)
            report.update(next_owner='programme', next_action=action)
    output(dict(report, profile=label, outcomes=outcomes, executed=False))
    failed = (report['state'] in ('BLOCKED', 'CANCELLED') or report['issues']
              or report['integration']=='UNVERIFIED'
              or any(result not in SUCCESS for result in outcomes.values()))
    return 1 if failed else 0


def main(argv=None):
    parser = ArgumentParser(prog='aura', description='Local engineering workbench for trusted projects')
    sub = parser.add_subparsers(dest='command',required=True)
    deliver = sub.add_parser('deliver', help='Audit, exercise and package a trusted CLI application')
    deliver.add_argument('run', type=Path)
    deliver.add_argument('project', type=Path)
    deliver.add_argument('archive', type=Path, help='new ZIP file for human review')
    deliver.add_argument('--trusted-code', required=True, action='store_true',
                         help='Rerun trusted tests on the host before isolated command checks')
    execute_cli = sub.add_parser('execute', help='Coordinate trusted local agent scripts on a confirmed fixed mission')
    execute_cli.add_argument('run', type=Path)
    execute_cli.add_argument('--agents', type=Path, required=True, help='Local role and script configuration')
    execute_cli.add_argument('--trusted-agents', required=True, action='store_true', help='Run the configured Python adapters')
    execute_cli.add_argument('--trusted-code', action='store_true', help='Also run trusted project tests and developer Python')
    execute_cli.add_argument('--recover', action='store_true', help='Allow one coordinator restart after SIGKILL during journaled work')
    execute_cli.add_argument('--steps', type=int, default=192, help='Maximum scheduling steps per coordinator process')
    supervise = sub.add_parser('supervise', help='Run one approved wave and report handoffs and exceptions')
    supervise.add_argument('run', type=Path)
    supervise.add_argument('--config', type=Path, required=True)
    supervise.add_argument('--manager')
    supervise.add_argument('--task', help='Only start this eligible assignment')
    describe = sub.add_parser('route-profile', help='Describe a provider for an owner-reviewed plan')
    describe.add_argument('--profile', required=True)
    describe.add_argument('--config', type=Path, required=True)
    describe.add_argument('--trial-skill', action='append', default=[])
    qualify = sub.add_parser('qualify', help='Recheck an exported routed run and report its skill evidence')
    qualify.add_argument('run', type=Path)
    qualify.add_argument('project', type=Path)
    qualify.add_argument('--rerun-trusted-code', required=True, action='store_true')
    discuss = sub.add_parser('discuss', help='Describe the task, answer questions and confirm a recap offline')
    discuss.add_argument('home', type=Path)
    topic = discuss.add_mutually_exclusive_group()
    topic.add_argument('--request', help='Start with your own words')
    topic.add_argument('--exercise', type=Path, help='Start with a trusted offline counter exercise')
    topic.add_argument('--reply', help='Answer the current question or approve the recap')
    topic.add_argument('--replace', help='Replace an unconfirmed request')
    discuss.add_argument('--ollama', metavar='MODEL:TAG', help='Read the initial request once with installed local weights')
    discuss.add_argument('--turn', type=int, help='Which turn this reply answers')
    mode = discuss.add_mutually_exclusive_group()
    mode.add_argument('--chat', action='store_true', help='Continue the discussion in this terminal')
    mode.add_argument('--json', action='store_true', help='Print each field for other tools')
    design = sub.add_parser('design',aliases=['plan'],help='Derive a team from interface contracts without dispatch')
    design.add_argument('file',nargs='?',type=Path,help='path to a design.json contract')
    design.add_argument('--requirements',type=Path,help='compare task splits for a structured text brief offline')
    design.add_argument('--answer',action='append',default=[],metavar='ID=VALUE',help='answer a decision in the brief')
    design.add_argument('--previous',type=Path,help='compare with a saved requirements plan')
    design.add_argument('--goal',help='interview locally or draft with an explicit profile')
    design.add_argument('--profile')
    design.add_argument('--session', type=Path, help='Save an offline discussion to continue with discuss')
    design.add_argument('--model')
    design.add_argument('--config',type=Path)
    design.add_argument('--write',type=Path,help='save the new contract for owner review')
    design.add_argument('--cap',type=int,help='maximum concurrent builders to consider')
    design.add_argument('--budget',type=int,help='single-pass planning deadline in minutes')
    brief = sub.add_parser('brief',help='Restate a request and draft an advisory plan or ask questions')
    brief.add_argument('request')
    source = brief.add_mutually_exclusive_group()
    source.add_argument('--profile')
    source.add_argument('--draft',type=Path,help='read a locally authored lead response')
    brief.add_argument('--session', type=Path, help='Save an offline discussion to continue with discuss')
    brief.add_argument('--model')
    brief.add_argument('--config',type=Path)
    brief.add_argument('--cap',type=int,default=2)
    brief.add_argument('--budget',type=int)
    brief.add_argument('--write',type=Path,help='write a fresh draft folder without tests or code')
    for name, helptext in [
        ('init-config','Create a starter TOML without overwriting existing settings'),
        ('doctor','Check configuration and local tools offline'),
        ('propose','Use a named provider to propose source for inspection'),
        ('coach-plan','Ask a model for advisory steps on a public contract without dispatch'),
        ('coach','Request one bounded manager decision on a live local queue'),
        ('answer','Respond to an open manager question as the assigned engineer'),
        ('parallel','Request one wave of eligible proposals and stop for inspection'),
        ('c-check','Build a trusted C repair and run public plus held-out checks'),
        ('demo','Replay reviewed PCM source files through all three layers'),
        ('audit','Compare a saved evidence folder with a project, optionally rerun trusted tests'),
        ('scope','Preview the lead’s questions, team and estimate without creating a run'),
        ('new','Present requirements, questions and estimates without dispatch'),
        ('reply','Answer yes, no, a single choice or describe a change'),
        ('revise','Present an updated requirement and plan for a fresh confirmation'),
        ('replan','Present a fresh unapproved plan after a blocked design'),
        ('delegate','Issue eligible work within one engineering manager’s team'),
        ('dispatch','Issue eligible assignments to outbox'),
        ('handoffs','Route peer decisions and rework without executing code'),
        ('follow','Poll until review is needed, the mission stops, or the round limit is reached'),
        ('status','Show current owners, blockers and review handles'),
        ('team','Show the reporting tree and assignments'),
        ('ollama','Request a local model proposal only'),
        ('pickup','Reserve a dispatched ticket for a single worker process'),
        ('submit','Submit a proposal without executing it'),
        ('inspect','Show source and handle for review'),
        ('peer-review','Approve an exact candidate or request changes without execution'),
        ('request-changes','Return a reviewed proposal with feedback, without executing code'),
        ('verify','Run trusted Python in a temporary directory, not sandboxed'),
        ('join','Retest the combined trusted candidate'),
        ('export','Save the verified candidate and evidence'),
        ('cancel','Stop accepting new results')]:
        cmd = sub.add_parser(name,help=helptext)
        if name in ('init-config','doctor','propose','parallel','reply'):
            cmd.add_argument('--config', type=Path)
        if name in ('doctor','propose','parallel','reply'):
            cmd.add_argument('--profile',required=name=='parallel')
            cmd.add_argument('--model')
        if name in ('init-config','doctor'):
            continue
        if name=='c-check':
            cmd.add_argument('project',type=Path)
            cmd.add_argument('candidate',type=Path)
            cmd.add_argument('--builder',required=True)
            cmd.add_argument('--reviewer',required=True)
            cmd.add_argument('--compiler',default='cc')
            cmd.add_argument('--sanitize',action='store_true')
            cmd.add_argument('--trusted-code',required=True,action='store_true')
            cmd.add_argument('--output',type=Path)
            continue
        if name in ('coach-plan','coach'):
            cmd.add_argument('file' if name=='coach-plan' else 'run',type=Path)
            cmd.add_argument('manager')
            cmd.add_argument('task')
            cmd.add_argument('--profile',required=True)
            cmd.add_argument('--config',type=Path)
            cmd.add_argument('--model')
            continue
        if name=='answer':
            cmd.add_argument('run',type=Path)
            cmd.add_argument('task')
            cmd.add_argument('ref')
            cmd.add_argument('text')
            cmd.add_argument('--engineer',required=True)
            continue
        if name=='delegate':
            cmd.add_argument('run',type=Path)
            cmd.add_argument('manager',help='chief, engineering or an assigned domain lead')
            continue
        if name=='parallel':
            cmd.add_argument('--manager',help='limit dispatch and pickup to this engineering subtree')
        if name=='replan':
            cmd.add_argument('run',type=Path)
            cmd.add_argument('destination',type=Path)
            cmd.add_argument('--correction',help='reference to a failed task’s manager decision')
            cmd.add_argument('--project',type=Path,help='optional revised design project')
            cmd.add_argument('--cap',type=int)
            cmd.add_argument('--budget',type=int,help='new planning deadline in minutes')
            continue
        if name in ('scope','new','revise'):
            cmd.add_argument('--answer', action='append', default=[], metavar='ID=VALUE')
            cmd.add_argument('--budget', type=int, help='elapsed planning budget in minutes')
        if name!='scope':
            cmd.add_argument('run',type=Path)
        if name in ('new','demo','scope','revise'):
            cmd.add_argument('--cap',type=int,default=2 if name=='demo' else None)
        if name in ('reply','revise'):
            cmd.add_argument('message')
        if name in ('new','audit','scope'):
            cmd.add_argument('project',type=Path)
        if name=='audit':
            cmd.add_argument('--rerun-trusted-code',action='store_true')
        if name in ('follow','handoffs'):
            cmd.add_argument('--rounds',type=int,default=30 if name=='follow' else 1)
            cmd.add_argument('--interval',type=int,default=2)
        if name in ('pickup','submit','verify','inspect','ollama','propose','request-changes','peer-review'):
            cmd.add_argument('task')
        if name in ('pickup','submit'):
            cmd.add_argument('--worker',required=name=='pickup')
        if name=='pickup':
            cmd.add_argument('--builder',required=True)
            cmd.add_argument('--ticket',required=True)
            cmd.add_argument('--seconds',type=int,help='shorten the original lease for this attempt')
        if name=='ollama':
            cmd.add_argument('--model',required=True)
        if name=='submit':
            cmd.add_argument('reply',type=Path)
        if name=='request-changes':
            cmd.add_argument('--reason',required=True)
            cmd.add_argument('--reviewer',required=True)
        if name=='peer-review':
            cmd.add_argument('--reviewer', required=True)
            cmd.add_argument('--decision', choices=['APPROVE','REQUEST_CHANGES'], required=True)
            cmd.add_argument('--note', required=True)
        if name in ('verify','request-changes','peer-review'):
            cmd.add_argument('handle')
        if name in ('verify','join'):
            cmd.add_argument('--reviewer',required=True)
            cmd.add_argument('--trusted-code',required=True,action='store_true')
    from . import team, retrospective, decisions, review_match, repair_team_cli, review_study_cli, arena_cli
    from . import workforce, onboarding, knowledge, accountability
    for module in (workforce, onboarding, knowledge, accountability):
        module.add_cli(sub)
    repair_team_cli.add_cli(sub)
    review_study_cli.add_cli(sub)
    arena_cli.add_cli(sub)
    team.add_cli(sub)
    retrospective.add_cli(sub)
    decisions.add_cli(sub)
    review_match.add_cli(sub)
    a = parser.parse_args(argv)
    if hasattr(a,'handler'):
        result = a.handler(a)
        output(result)
        return int((a.command=='onboard' and result.get('status')=='FAIL') or
                   (a.command in ('debug-project', 'review-study', 'arena') and result.get('status')=='HOLD'))
    op = 'design' if a.command == 'plan' else a.command
    if op == 'design':
        if a.requirements is not None:
            from .requirements_plan import command
            output(command(a))
            return 0
        require(not a.answer and a.previous is None, 'use --answer and --previous with --requirements')
    if op == 'deliver':
        from .application import package
        output(package(a.project, a.run, a.archive, trusted=a.trusted_code))
        return 0
    if op=='execute':
        from .execute import execute, supervise as supervised_execution
        run_team = supervised_execution if a.recover else execute
        result = run_team(a.run, a.agents, trusted_agents=a.trusted_agents,
                          trusted_code=a.trusted_code, steps=a.steps)
        output(result)
        return 0 if result['stop'] in ('OWNER_REVIEW', 'TRUST_REQUIRED', 'STEP_LIMIT') else 1
    if op=='discuss':
        from .conversation import command
        view = command(a)
        if a.json:
            output(view)
        return 0
    if op in ('brief', 'design') and a.session is not None:
        require(a.profile is None and a.config is None and a.model is None and a.write is None
                and a.budget is None and a.cap == (2 if op == 'brief' else None)
                and (a.draft is None if op == 'brief' else a.file is None and a.goal is not None),
                'Use --session with just the offline request.')
        from .conversation import begin
        output(begin(a.session, a.request if op == 'brief' else a.goal))
        return 0
    if op=='design':
        from .design import plan_command
        output(plan_command(a))
        return 0
    if op=='brief':
        output(lead.brief(a))
        return 0
    if op=='init-config':
        output(profiles.initialise(a.config))
        return 0
    if op=='doctor':
        status = profiles.doctor(a.config,a.profile,a.model)
        output(status)
        return 2 if status['key_configured'] is False else 0
    if op=='c-check':
        if a.output:
            require(not a.output.exists(),'choose a new report path')
        result = native.qualify(a.project,a.candidate,builder=a.builder,reviewer=a.reviewer,
                                compiler=a.compiler,sanitize=a.sanitize)
        if a.output:
            dump(a.output,result)
            output(dict(report=str(a.output),status=result['status']))
        else:
            output(result)
        return 0 if result['status']=='PASS' else 1
    if op in ('coach-plan','coach'):
        from . import coaching
        _, config = profiles.selected(a.config,a.profile,a.model)
        if op=='coach-plan':
            output(coaching.preview(a.file,a.manager,a.task,config))
        else:
            output(coaching.coach(a.run,a.manager,a.task,config))
        return 0
    if op=='answer':
        from .coaching import answer
        output(answer(a.run,a.task,a.ref,a.text,a.engineer))
        return 0
    if op=='replan':
        output(lead.display(dialogue.replan(a.run,a.destination,project=a.project,cap=a.cap,
                                            budget=a.budget,correction=a.correction)))
        return 0
    if op in ('scope','new','revise'):
        opts = dict(cap=a.cap,answers=(lambda: intake.read_answers(a.answer)) if op=='revise'
                    else intake.read_answers(a.answer), budget=a.budget)
        if op=='scope':
            output(lead.display(intake.prepare(a.project,review=True,**opts)[1]))
        elif op=='new':
            output(lead.display(initialise(a.run,a.project,**opts)))
        else:
            output(lead.display(dialogue.respond(a.run,a.message,revise=True,**opts)))
        return 0
    if op=='reply':
        def select():
            require(a.profile is not None,'select a profile explicitly for model feedback')
            return profiles.selected(a.config,a.profile,a.model)
        use_model = any(k is not None for k in (a.config,a.profile,a.model))
        result = dialogue.respond(a.run,a.message,profile=select if use_model else None)
        output(lead.display(result))
        return 2 if 'notice' in result else 0
    if op=='status' and not (a.run/'run.db').exists():
        output(lead.display(dialogue.current(a.run)))
        return 0
    if op=='route-profile':
        from .routing import describe
        label, cfg = profiles.selected(a.config, a.profile)
        output({label: describe(cfg, a.trial_skill)})
        return 0
    if op=='qualify':
        from .routing import qualify
        output(qualify(a.project, a.run, trusted=a.rerun_trusted_code))
        return 0
    if op in ('parallel','supervise'):
        return parallel(a)
    run = a.run
    q = Queue(run/'run.db')
    if op=='demo':
        output(replay(run,a.cap))
    elif op=='audit':
        output(audit(a.project,run,rerun=a.rerun_trusted_code))
    elif op=='delegate':
        output(dispatch(run, manager=a.manager, detailed=True))
    elif op=='dispatch':
        output(dispatch(run, detailed=True))
    elif op=='handoffs':
        from .handoffs import watch
        for report in watch(run,a.rounds,a.interval):
            print(json.dumps(report), flush=True)
            if report['issues']:
                return 2
    elif op=='follow':
        for report in follow(run,a.rounds,a.interval):
            output(report)
    elif op=='status':
        from .progress import progress
        state = q.snapshot()
        report = progress(run, state=state)
        if 'execution' in state:
            from .execute import execution_status
            report['execution'] = execution_status(q, state)
            if report['execution']['hold']:
                report.update(next_owner='programme', next_action='Inspect the execution hold before continuing')
        output(report)
    elif op=='team':
        output(q.snapshot()['plan']['organisation'])
    elif op in ('ollama','propose'):
        s = q.snapshot()
        t = s['tasks'][a.task]
        require(s['state']=='OPEN' and t['state']=='BUILDING','dispatch an assignment first')
        require('worker' not in t, 'assignment already picked up')
        basename = f"{a.task}-{t['attempt']}.json"
        advice=retry_advice(s['plan']['jobs'][a.task],t,s['attempt_limit'])
        require(not advice or advice['next_action']!='ESCALATE',
                'automatic retry stopped, lead review required')
        packet = assignment(s,a.task)
        destination = run/'proposals'/basename
        require(not destination.exists(), 'existing proposal needs review')
        if 'recommendation' in s['plan'].get('scope',{}):
            from .worker import generate
            if op=='propose':
                label, config = profiles.selected(a.config,a.profile,a.model)
            else:
                label, config = 'local-ollama', dict(kind='ollama',model=a.model)
            receipt = generate(q,s,a.task,config,destination,profile=label)
            output(dict(proposal=str(destination),profile=label,executed=False,**receipt))
            return 0
        receipt = {}
        if op=='propose':
            label, config = profiles.selected(a.config,a.profile,a.model)
            answer = providers.propose(packet,config,receipt=receipt)
            receipt['requested_model'] = config['model']
            receipt['provider'] = config['kind']
            reported = receipt.get('reported_model')
            receipt['model_identity'] = ('UNREPORTED' if not reported else
                                         'MATCH' if reported==config['model'] else 'DIFFERENT_NAME')
            inspect_proposal(s['plan']['jobs'][a.task],t['ticket'],answer)
        else:
            label = 'local-ollama'
            answer = propose(packet,model=a.model)
        current = q.snapshot()['tasks'][a.task]
        require(current['state']=='BUILDING' and current['ticket']==t['ticket'],
                'assignment expired during generation')
        dump(destination,answer)
        output({'proposal':str(destination),'profile':label,'executed':False,**receipt})
    elif op=='pickup':
        output(q.pickup(a.task,a.builder,a.ticket,a.worker,seconds=a.seconds))
    elif op=='submit':
        output({'review_handle':q.submit(a.task,dialogue.read(a.reply),worker=a.worker)})
    elif op=='peer-review':
        output(q.peer_review(None if a.task=='@integration' else a.task, a.reviewer,
                             a.handle, a.decision, a.note))
    elif op=='inspect':
        from . import peer_review
        s = q.snapshot()
        if a.task=='@integration':
            output(peer_review.inspect_integration(s))
            return 0
        task = s['tasks'][a.task]
        require(task['state']=='SUBMITTED','no pending review')
        previous=(task['history'][-1].get('returned',{}) if task['history'] else {})
        basis=previous.get('files',s['plan']['jobs'][a.task]['files'])
        peers = {}
        if peer_review.owners(s):
            peers['peer_review'] = peer_review.panel_status(s, a.task)
        output(dict(**peers, files=task['proposal']['files'],handle=handle(s,a.task),
                    change=compare_sources(basis,task['proposal']['files']),
                    original=s['plan']['jobs'][a.task]['files']))
    elif op=='request-changes':
        output(q.request_changes(a.task,a.reviewer,a.handle,a.reason))
    elif op in ('verify','join'):
        result = (q.check(a.task,a.reviewer,a.handle) if op=='verify' else q.join(a.reviewer))
        output(result)
        if result['status'] != 'PASS':
            return 1
    elif op=='export':
        output(export(run))
    elif op=='cancel':
        from .progress import progress
        q.cancel()
        output(progress(run))
    return 0


def cli():
    try:
        return main()
    except (subprocess.SubprocessError, KeyError, ValueError, OSError, sqlite3.Error, TypeError, IndexError, AttributeError) as error:
        print(f'AURA stopped: {error}',file=sys.stderr)
        return 2


if __name__=='__main__':
    sys.exit(cli())
