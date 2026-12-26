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


def main(argv=None):
    parser = ArgumentParser(prog='aura', description='Local engineering workbench for trusted projects')
    sub = parser.add_subparsers(dest='command',required=True)
    design = sub.add_parser('design',help='Derive a team from interface contracts without dispatch')
    design.add_argument('file',nargs='?',type=Path,help='path to a design.json contract')
    design.add_argument('--goal',help='interview locally or draft with an explicit profile')
    design.add_argument('--profile')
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
    brief.add_argument('--model')
    brief.add_argument('--config',type=Path)
    brief.add_argument('--cap',type=int,default=2)
    brief.add_argument('--budget',type=int)
    brief.add_argument('--write',type=Path,help='write a fresh draft folder without tests or code')
    for name, helptext in [
        ('init-config','Create a starter TOML without overwriting existing settings'),
        ('doctor','Check configuration and local tools offline'),
        ('propose','Use a named provider to propose source for inspection'),
        ('c-check','Build a trusted C repair and run public plus held-out checks'),
        ('demo','Replay reviewed PCM source files through all three layers'),
        ('audit','Compare a saved evidence folder with a project, optionally rerun trusted tests'),
        ('scope','Preview the lead’s questions, team and estimate without creating a run'),
        ('new','Present requirements, questions and estimates without dispatch'),
        ('reply','Answer yes, no, a single choice or describe a change'),
        ('revise','Present an updated requirement and plan for a fresh confirmation'),
        ('dispatch','Issue eligible assignments to outbox'),
        ('follow','Poll until review is needed, the mission stops, or the round limit is reached'),
        ('status','Show current owners, blockers and review handles'),
        ('team','Show the reporting tree and assignments'),
        ('ollama','Request a local model proposal only'),
        ('pickup','Reserve a dispatched ticket for a single worker process'),
        ('submit','Submit a proposal without executing it'),
        ('inspect','Show source and handle for review'),
        ('request-changes','Return a reviewed proposal with feedback, without executing code'),
        ('verify','Run trusted Python in a temporary directory, not sandboxed'),
        ('join','Retest the combined trusted candidate'),
        ('export','Save the verified candidate and evidence'),
        ('cancel','Stop accepting new results')]:
        cmd = sub.add_parser(name,help=helptext)
        if name in ('init-config','doctor','propose','reply'):
            cmd.add_argument('--config', type=Path)
        if name in ('doctor','propose','reply'):
            cmd.add_argument('--profile')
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
        if name=='follow':
            cmd.add_argument('--rounds',type=int,default=30)
            cmd.add_argument('--interval',type=int,default=2)
        if name in ('pickup','submit','verify','inspect','ollama','propose','request-changes'):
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
        if name in ('verify','request-changes'):
            cmd.add_argument('handle')
        if name in ('verify','join'):
            cmd.add_argument('--reviewer',required=True)
            cmd.add_argument('--trusted-code',required=True,action='store_true')
    a = parser.parse_args(argv)
    op = a.command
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
    if op in ('scope','new','revise'):
        opts = dict(cap=a.cap,answers=(lambda: intake.read_answers(a.answer)) if op=='revise'
                    else intake.read_answers(a.answer), budget=a.budget)
        if op=='scope':
            output(lead.display(intake.prepare(a.project,**opts)[1]))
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
    run = a.run
    q = Queue(run/'run.db')
    if op=='demo':
        output(replay(run,a.cap))
    elif op=='audit':
        output(audit(a.project,run,rerun=a.rerun_trusted_code))
    elif op=='dispatch':
        output(dispatch(run))
    elif op=='follow':
        for report in follow(run,a.rounds,a.interval):
            output(report)
    elif op=='status':
        output(overview(q.snapshot()))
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
            receipt = generate(q,s,a.task,config,destination)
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
    elif op=='inspect':
        s = q.snapshot()
        task = s['tasks'][a.task]
        require(task['state']=='SUBMITTED','no pending review')
        previous=(task['history'][-1].get('returned',{}) if task['history'] else {})
        basis=previous.get('files',s['plan']['jobs'][a.task]['files'])
        output(dict(files=task['proposal']['files'],handle=handle(s,a.task),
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
        q.cancel()
        output(overview(q.snapshot()))
    return 0


def cli():
    try:
        return main()
    except (subprocess.SubprocessError, KeyError, ValueError, OSError, sqlite3.Error, TypeError, IndexError, AttributeError) as error:
        print(f'AURA stopped: {error}',file=sys.stderr)
        return 2


if __name__=='__main__':
    sys.exit(cli())
