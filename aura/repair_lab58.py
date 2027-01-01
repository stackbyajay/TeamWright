"""Bounded Ollama repair sessions. Collection and final grading run separately."""
import argparse
import json
from pathlib import Path
import re
import time

from . import comparison, evaluation57, remediation58 as repair, study57 as records
from . import transport57 as wire, worker
from .engineering import digest, require


def plan(public, drafts, commitment, *, paired=False):
    """Public inputs only. The verifier retains the actual checks and their digest."""
    require(type(paired) is bool, 'explicit boolean pairing required')
    require(type(public) is dict and type(drafts) is dict and set(public)==set(drafts)
            and 1<=len(public)<=12, 'expected 1 to 12 complete repair tasks')
    require(type(commitment) is str and re.fullmatch('[0-9a-f]{64}',commitment),
            'need verifier commitment')
    order = []
    for i,name in enumerate(sorted(public)):
        require(type(name) is str and name.isidentifier(), 'invalid case name')
        repair.validate(public[name],drafts[name])
        arms = repair.ARMS if paired else ('diagnosed',)
        order.extend([[name,a] for a in (arms[::-1] if i%2 else arms)])
    return dict(version='0.5.8',provider='ollama',model=comparison.IDENTITY,
                order=order,paired=paired,limits=repair.LIMITS,
                public=digest(public),drafts=digest(drafts),private_sha256=commitment,
                code={p.name:records.checksum(p) for p in sorted(Path(__file__).parent.glob('*.py'))})


def prepare(root, public, drafts, commitment, *, paired=False):
    manifest = plan(public,drafts,commitment,paired=paired)
    root.mkdir(mode=0o700)
    for name,data in [('public',public),('drafts',drafts),('plan',manifest)]:
        records._write(root/(name+'.json'),data)
    token = digest(dict(plan=manifest,location=str(root.resolve())))
    return dict(study=digest(manifest),approval=token,max_calls=len(manifest['order']))


def _open(root):
    public,drafts,manifest = [records.read(root/(s+'.json')) for s in ('public','drafts','plan')]
    check = plan(public,drafts,manifest['private_sha256'],paired=manifest['paired'])
    require(digest(manifest)==digest(check),'changed public inputs, plan or code')
    return public,drafts,check


def _job(book, number, name, arm, public, draft):
    key = f'{number:02d}'
    def timing(field):
        return (records.read(book.root/(key+'.json'))[field] if book.replay
                else time.monotonic_ns()-book.origin)

    start = timing('start')
    require(type(start) is int and start>=book.last_end, 'overlapping jobs')
    meter = dict(input=0,output=0,calls=0)
    deadline = start + repair.LIMITS['seconds']*10**9
    end = start

    def ask(prompt, limit):
        nonlocal end
        reserve = wire.reserve(prompt)
        require(not meter['calls'] and reserve<=repair.LIMITS['input'] and
                limit==repair.LIMITS['output'], 'repair exceeds approved budget')
        if not book.replay and book.count==0:
            comparison._identity()
        body = wire.payload('ollama',prompt,limit)
        book.put(key+'.start',dict(case=name,policy=arm,request=body,original=digest(draft)))
        if book.replay:
            entry = records.read(book.root/(key+'.reply'))
            sent,end = entry['sent'], entry['end']
            answer = wire.parse('ollama',entry['raw'])
        else:
            sent = time.monotonic_ns()-book.origin
            seconds = (deadline-sent)/10**9
            require(seconds>0,'public evaluation timed out')
            with worker.deadline(seconds):
                answer = wire.request('ollama',prompt,limit,seconds)
            end = time.monotonic_ns()-book.origin
        book.put(key+'.reply',dict(raw=answer['raw'],sent=sent,end=end))
        require(type(sent) is int and type(end) is int and start<=sent<end<=deadline
                and answer['input']<=reserve and answer['output']<=limit, 'invalid timing or meter')
        meter.update(input=answer['input'],output=answer['output'],calls=1)
        book.count += 1
        return answer['text']

    result = repair.correct(public,draft,ask,arm=arm)
    finish = timing('finish')
    require(type(finish) is int and end<=finish<=deadline,'invalid trial time')
    book.last_end = finish
    row = dict(case=name,start=start,finish=finish,meter=meter,**result)
    book.put(key+'.json',row)
    return row


def _run(root, *, replay, approval=None):
    public,drafts,manifest = _open(root)
    dest = root/'collection'
    if not replay:
        require(approval==digest(dict(plan=manifest,location=str(root.resolve()))),
                'approval does not match this job')
        require(not dest.exists(), 'job was already started')
        dest.mkdir(mode=0o700)
    book = records.Book(dest,'ollama',replay)
    try:
        results = [_job(book,i,k,arm,public[k],drafts[k])
                   for i,(k,arm) in enumerate(manifest['order'])]
        require(digest(_open(root)[2])==digest(manifest),'manifest changed during collection')
        book.put('closed.json',dict(study=digest(manifest),calls=book.count,entries=book.inventory.copy()))
        require({f.name for f in dest.iterdir()}==set(book.inventory),'unrecorded collection entries')
        receipt = dict(study=digest(manifest),closure=records.checksum(dest/'closed.json'),
                       trials=len(results),calls=book.count)
        return receipt,results,public,manifest
    except Exception as exc:
        if not replay:
            records._write(dest/'STOP.json',dict(completed=book.count,reason=(
                exc.reason if isinstance(exc,wire.Stop) else type(exc).__name__)))
        raise


def collect(root, approval):
    return _run(root,replay=False,approval=approval)[0]


def verify(root, closure):
    require(records.checksum(root/'collection'/'closed.json')==closure,'unknown closure')
    receipt,rows,public,manifest = _run(root,replay=True)
    require(receipt['closure']==closure,'changed closure')
    return receipt,rows,public,manifest


def grade(root, closure, private_file):
    """Read private data only once the entire trace has reproduced offline."""
    receipt,rows,public,manifest = verify(root,closure)
    oracle = manifest['private_sha256']
    require(records.checksum(private_file)==oracle,'wrong oracle')
    private = records.read(private_file)
    require(records.checksum(private_file)==oracle and private.keys()==public.keys(),
            'private pack differs')
    return _score(receipt, rows, public, private)


def _credits(case, sources, score):
    """Recover row identities only after closure, without altering the grader.

    The consumer needs at least one nonempty witness across the suite. Keep
    all original inputs and append one duplicate, so even a passing empty
    case is credited correctly. A strict subset of 5 passes needs this probe.
    """
    credits, blocked = set(), []
    for part in case['parts']:
        name = part['name']
        summary = score['parts'][name]
        if summary['status']=='BLOCKED':
            blocked.append(name)
        count = summary['passed']
        if count==0:
            continue
        accepted = set()
        rows = case['checks'][name]
        for i,example in enumerate(rows):
            if count!=5:
                checks = {**case['checks'], name:rows+[example]}
                probe = evaluation57._values([*part['needs'],name], sources, checks)
                require(probe['status']!='ERROR' and probe['passed'] in (count,count+1),
                        'private row counts did not reproduce')
                if probe['passed']==count:
                    continue
            accepted.add(f'{name}/{i+1}')
        require(len(accepted)==count, 'private row identity mismatch')
        credits.update(accepted)
    return credits,blocked


def _score(receipt, rows, public, private):
    grades = []
    for row in rows:
        key = row['case']
        case = dict(public[key],checks=private[key])
        require(all(len(c[0])==len(case['public_checks'][n][0][0])
                    for n,rows_n in private[key].items() for c in rows_n),'oracle arity differs')
        def score(sources):
            out = evaluation57.grade(case,sources)
            require(out['status']!='ERROR','private evaluator unavailable')
            return out
        first = score(row['first'])
        last = score(row['final']) if row['accepted'] else first
        # A public pass can never excuse an unresolved private check or a repeat.
        full = row['accepted'] and last['status']=='PASS' and last['passed']==last['total']==15
        lost = [name for name,part in first['parts'].items()
                if part['passed']>last['parts'][name]['passed']]
        previous,held = _credits(case,row['first'],first)
        current,blocked = _credits(case,row['final'],last) if row['accepted'] else (previous,held)
        losses = sorted(previous-current)
        if full:
            status = 'PUBLIC_ONLY_RECOVERY' if first['status']=='PASS' else 'VERIFIED_REPAIR'
        elif losses:
            status = 'PRIVATE_REGRESSION'
        elif row['accepted'] or (row['decision']=='ALREADY_PASSES' and last['status']!='PASS'):
            status = 'PRIVATE_CHECKS_FAILED'
        else:
            status = row['decision']
        grades.append(dict(case=key,arm=row['policy'],target=row['target'],owner=row.get('owner'),
                           observation=row['observation'],decision=row['decision'],status=status,
                           repaired=status=='VERIFIED_REPAIR',lower_pass_counts=lost,
                           repeated_evidence=row.get('repeated_evidence',False),
                           private_delta=last['passed']-first['passed'],private_losses=losses,
                           private_gains=sorted(current-previous),blocked_first=held,blocked_final=blocked,
                           first=first,final=last,meter=row['meter'],elapsed_ns=row['finish']-row['start']))
    return dict(**receipt,results=grades)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action',required=True)
    for mode in ('prepare','collect','verify','grade'):
        cmd = sub.add_parser(mode)
        cmd.add_argument('root',type=Path)
        if mode=='prepare':
            cmd.add_argument('--public',type=Path,required=True)
            cmd.add_argument('--drafts',type=Path,required=True)
            cmd.add_argument('--commitment',required=True)
            cmd.add_argument('--paired',action='store_true')
        elif mode=='collect':
            cmd.add_argument('--approval',required=True)
        else:
            cmd.add_argument('--closure',required=True)
            if mode=='grade':
                cmd.add_argument('--private',type=Path,required=True)
    args = parser.parse_args()
    if args.action=='prepare':
        output = prepare(args.root,records.read(args.public),records.read(args.drafts),
                         args.commitment,paired=args.paired)
    elif args.action=='collect':
        output = collect(args.root,args.approval)
    elif args.action=='verify':
        output = verify(args.root,args.closure)[0]
    else:
        output = grade(args.root,args.closure,args.private)
    print(json.dumps(output,indent=2,sort_keys=True))


if __name__=='__main__':
    main()
