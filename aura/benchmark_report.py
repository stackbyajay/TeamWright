"""Check the offline run record and compute first-attempt results or paired changes."""
import argparse
import hashlib
import json
from pathlib import Path

from . import bench_audio, benchmark as runner, human_eval, scorecard
from .dialogue import read
from .engineering import digest, require


def review(folder, decisions, reviewer, notes):
    """Bind a named teaching judgement to the exact model reply. Never overwrite it."""
    reviewer = reviewer.strip()
    raw = read(folder/'03.json')
    require(raw['task']=='teach' and raw['status']=='RETURNED' and reviewer.strip()
            and reviewer.casefold() not in (runner.MEMBER,'lead') and notes.strip()
            and len(decisions)==5 and set(decisions)<={'0','1'}, 'expected an independent review')
    scorecard.score(folder,teaching=[x=='1' for x in decisions])
    runner.write(folder/'review.json',dict(row=digest(raw), reviewer=reviewer, notes=notes,
                 teaching=[x=='1' for x in decisions]))


def verify(folder,dataset=None):
    """Recompute from frozen sources. The record relies on a trusted local archive."""
    folder = Path(folder)
    lock = read(folder/'lock.json')
    plan = lock['plan']
    calls = read(folder/'calls.json')
    proof = read(folder/'induction.json')
    key = digest(plan)
    require(read(folder/'approved.json')['lock']==lock['id']==key==calls['lock']
            and read(folder/'receipt.json')==dict(lock=key,calls=digest(calls),induction=digest(proof)),
            'approval or benchmark records changed')
    profile, model = plan['profile'], plan['model']
    require(profile['model']==model['name'] and profile['kind']=='ollama'
            and profile['max_tokens']==256 and profile['timeout']==300 and plan['attempts']==1,
            'unexpected benchmark limits or model')
    audio = plan['suite']==runner.AUDIO
    grader = bench_audio if audio else human_eval
    prompts = bench_audio.TASKS if audio else human_eval.tasks(dataset)
    require(hashlib.sha256(Path(grader.__file__).read_bytes()).hexdigest()==plan['verifier_sha256']
            and plan['tasks']==[runner._task(profile,plan['suite'],k,v) for k,v in prompts.items()]
            and plan['induction']==dict(context=bench_audio.CONTEXT,question=runner.QUESTION,
                instructions=runner.onboarding._INSTRUCTIONS,timeout=120),
            'benchmark prompt, options or verifier drift')
    identity = proof['result']['identity']
    require(proof['model']==model and identity['mode']=='PROVIDER'
            and identity['fingerprint']==digest(profile) and identity['employee']==runner.MEMBER
            and identity['project_id']==runner.PROJECT, 'wrong induction')
    teaching = None
    require(len(calls['rows'])==len(prompts), 'incomplete run')
    paths = set()
    for i,row in enumerate(calls['rows']):
        path = folder/f'{i:02}.json'
        require(read(path)==row,'individual result differs')
        if row['status']!='BLOCKED':
            marker = path.with_suffix('.start')
            paths.add(marker)
            attempt = read(marker)
            require(attempt['lock']==key and attempt['task']==row['task']
                    and proof['result']['status']=='PASS' and proof['result']['reason']=='MATCH',
                    'missing induction or reservation')
        if row['status']=='RETURNED':
            count = row['reply']['eval_count']
            require(type(count) is int and 0<count<=256 and 0<row['seconds']<300,
                    'response outside budget')
            if row['task']=='teach':
                manual = read(folder/'review.json')
                require(manual['row']==digest(row) and manual['reviewer'].strip()
                        and manual['reviewer'].strip().casefold() not in ('lead',runner.MEMBER)
                        and manual['notes'].strip(),'independent review missing or for another answer')
                teaching = manual['teaching']
    require(paths==set(folder.glob('*.start')),'unexpected extra reservation')
    require(sum(row['seconds'] for row in calls['rows']) <= calls['seconds'], 'invalid work window')
    result = scorecard.score(folder,teaching=teaching,dataset=dataset)
    result.update(induction_seconds=proof['seconds'],attempts=len(paths),record=digest(calls))
    return result


def compare(before,after):
    require(before['lock']==after['lock'],'different suite, model, runtime or settings')
    require(before['record']!=after['record'],'same run is not a repeat')
    for run in (before,after):
        require(run['counts']['planned']==run['counts']['graded'],'incomplete grading')
    def delta(field):
        if before[field] is not None and after[field] is not None:
            return after[field]-before[field]
    return dict(suite=before['suite'],model=before['model'],lock=before['lock'],
                before=before['record'],after=after['record'],
                change={k:delta(k) for k in ('points','score_out_of_10','seconds',
                        'tokens_per_second','completed_per_minute','solved_per_minute')},
                tasks={a['task']:b['score']-a['score'] for a,b in zip(before['rows'],after['rows'])})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--dataset',type=Path)
    parser.add_argument('--baseline',type=Path)
    parser.add_argument('--teaching')
    parser.add_argument('--reviewer')
    parser.add_argument('--notes')
    args = parser.parse_args()
    if args.teaching is not None:
        review(args.folder,args.teaching,args.reviewer or '',args.notes or '')
    result = verify(args.folder,args.dataset)
    if args.baseline:
        result = compare(verify(args.baseline,args.dataset),result)
    print(json.dumps(result,indent=2,allow_nan=False))


if __name__=='__main__':
    main()
