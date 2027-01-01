"""One-shot four-arm study of verified helper handoffs. Linux, local Ollama only."""
import argparse
from copy import deepcopy
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
import secrets

from . import benchmark, cases56, comparison as base, handoff56, paired_model
from .benchmark import write
from .dialogue import read, timestamp
from .engineering import digest, require


ARMS = ('solo', 'fixed', 'dynamic', 'handoff')
# Reverse order within each level. Every pair leads once per level, three times total.
ORDERS = (ARMS, ARMS[::-1],
          ('dynamic', 'handoff', 'solo', 'fixed'), ('fixed', 'solo', 'handoff', 'dynamic'),
          ('solo', 'dynamic', 'handoff', 'fixed'), ('fixed', 'handoff', 'dynamic', 'solo'))
HEADER = '\n\nVerified dependencies (read-only Python):\n'
LIMITS = base.LIMITS
SLOTS = 60


def plan():
    cases = cases56.CASES
    require(len(cases) == 6 and [c['level'] for c in cases.values()] ==
            ['simple']*2 + ['medium']*2 + ['complex']*2, 'need two tasks per level')
    rounds = []
    for (name, case), order in zip(cases.items(), ORDERS, strict=True):
        for arm in order:
            # Reuse the original planner unchanged. Only the final worker sees code.
            trial = base._arm(name, case, 'dynamic' if arm == 'handoff' else arm)
            trial['arm'] = arm
            trial['level'] = case['level']
            rounds.append(trial)
    require(sum(len(t['calls']) for t in rounds) == SLOTS, 'wrong slot count')
    modules = ('collaboration56', 'cases56', 'handoff56', 'comparison', 'comparison_route',
               'comparison_grade', 'human_eval', 'routing', 'allocate', 'design', 'providers',
               'benchmark', 'paired_model', 'dialogue', 'worker', 'engineering')
    hashes = {m: hashlib.sha256(Path(__file__).with_name(m+'.py').read_bytes()).hexdigest()
              for m in modules}
    return dict(protocol='four-arm-056', model=base.IDENTITY, profile=base.PROFILE,
                limits=LIMITS, code=hashes, oracle=digest(cases), rounds=rounds, hosted=False,
                retries=0, handoff_header=HEADER, slots=SLOTS,
                scoring='15 per case, full helpers before integration, both outputs must matter')


def prepare(folder):
    return benchmark.lock(folder, dict(plan(), trial_id=secrets.token_hex(16),
                                      location=digest(str(folder.resolve()))))


def _lock(folder, key, *, live):
    lock = read(folder/'lock.json')
    saved = lock['plan']
    nonce, location = saved['trial_id'], saved['location']
    for val, length in ((nonce, 32), (location, 64)):
        require(type(val) is str and len(val)==length and
                all(x in '0123456789abcdef' for x in val), 'invalid trial identity')
    if live:
        require(location == digest(str(folder.resolve())), 'plan belongs to another directory')
    frozen = dict(plan(), trial_id=nonce, location=location)
    require(digest(frozen) == digest(saved) == key == lock['id'], 'locked study changed')
    return frozen


def render(trial, handoff):
    """Reconstruct the exact request, or close its slot without sending an unsafe dependency."""
    original = trial['calls'][2]
    if handoff['status'] != 'PASS':
        return original, 'PUBLIC_CHECK' if handoff['status']=='BLOCKED' else 'DEPENDENCY_ERROR'
    names = [call['names'][0] for call in trial['calls'][:2]]
    sources = [handoff['sources'][name] for name in names]
    if any('<|' in text or '|>' in text or '\x00' in text for text in sources):
        return original, 'UNSAFE_TEMPLATE'
    call = deepcopy(original)
    call['body']['messages'][1]['content'] += HEADER + '\n\n'.join(sources)
    call['input_bound'] = paired_model.bound(call['body'])
    total = sum(c['input_bound'] + c['tokens'] for c in [*trial['calls'][:2], call])
    if total > LIMITS['combined'] or call['input_bound']+call['tokens'] > 4096:
        return original, 'CONTEXT_BUDGET'
    return call, None


def _read_equal(file, data, message):
    require(file.is_file() and not file.is_symlink() and digest(read(file))==digest(data), message)


def _delivery(folder, key, trial, index, previous, parents, live):
    # Use persisted helper receipts. Never accept a handoff assembled from caller-provided text.
    for n, row in enumerate(parents, index):
        _read_equal(folder/f'{n:02}.start', row['ticket'], 'producer reservation changed')
        _read_equal(folder/f'{n:02}.json', row, 'producer receipt changed')
    path = folder/f'{index+2:02}.handoff.json'
    inputs = (cases56.CASES[trial['case']], trial, parents)
    origin = dict(lock=key, index=index, previous=previous)
    if live:
        write(path, handoff56.manifest(*inputs, **origin))
    saved = read(path)
    handoff56.verify_manifest(saved, *inputs, **origin)
    return saved


def _valid_row(row, call, blocked, last):
    status, elapsed, reply = row['status'], row['seconds'], row['reply']
    require(type(elapsed) in (int,float) and math.isfinite(elapsed), 'bad duration')
    if blocked is not None:
        require(status=='WITHHELD' and elapsed==0 and reply is None, 'invalid withheld slot')
        return last
    require(status in ('RECEIVED','TIMEOUT','ERROR') and elapsed>0, 'invalid attempt')
    if status != 'RECEIVED':
        return last
    base._meter(call, reply)
    require(elapsed <= call['seconds'], 'request deadline exceeded')
    ns = [reply.get(k+'_duration') for k in ('total','load','prompt_eval','eval')]
    require(all(type(n) is int and n>0 for n in ns) and sum(ns[1:])<=ns[0]
            and ns[0]<=elapsed*1e9+1e8, 'unusable timing data')
    when = datetime.fromisoformat(reply['created_at'].replace('Z','+00:00'))
    require(when.tzinfo and when > last and (when-last).total_seconds()+.1 >= elapsed,
            'inconsistent serial timeline')
    return when


def _collect_or_read(folder, spec, key, signoff, *, live):
    require(signoff['lock']==key and signoff['answer']=='yes' and
            signoff['mode']=='LOCAL_OLLAMA', 'missing approval')
    started = datetime.fromisoformat(signoff['started'])
    require(started.tzinfo, 'timezone required')
    last, chain, position = started, digest(signoff), 0
    expected = {'approved.json','receipt.json','lock.json'}
    batches = []
    for trial in spec['rounds']:
        parents, first, previous, delivery = [], position, chain, None
        for part, call in enumerate(trial['calls']):
            block = None
            if trial['arm']=='handoff' and part==2:
                delivery = _delivery(folder, key, trial, first, previous, parents, live)
                expected.add(f'{position:02}.handoff.json')
                call, block = render(trial, delivery)
            ticket = base._ticket(key, position, trial, call)
            if delivery is not None:
                ticket.update(handoff=delivery['id'], withheld=block)
            start, out = (folder/f'{position:02}.{ext}' for ext in ('start','json'))
            expected.update([start.name,out.name])
            if live:
                if not block:
                    base._cold()
                    base._identity()
                _lock(folder, key, live=True)
                _read_equal(folder/'approved.json',signoff,'approval changed')
                if delivery is not None:
                    # Last check at the dependency boundary after waiting for Ollama.
                    _read_equal(folder/f'{position:02}.handoff.json',delivery,'handoff changed')
                    for n, row in enumerate(parents, first):
                        _read_equal(folder/f'{n:02}.json',row,'stale parent')
                        _read_equal(folder/f'{n:02}.start',row['ticket'],'stale reservation')
                write(start, ticket)
                response = (dict(status='WITHHELD',seconds=0,reply=None)
                            if block else base._invoke(call))
                write(out, dict(ticket=ticket,previous=chain,call=call,**response))
                if not block:
                    base._identity()
            _read_equal(start,ticket,'wrong start record')
            row = read(out)
            require(row['previous']==chain and digest(row['ticket'])==digest(ticket)
                    and digest(row['call'])==digest(call), 'unexpected input or receipt')
            last = _valid_row(row, call, block, last)
            parents.append(row)
            chain = digest(row)
            position += 1
            if live:
                print(position, trial['case'], trial['arm'], call['role'],
                      row['status'], round(row['seconds'],2), flush=True)
        batches.append((trial, parents, delivery))
    final = folder/'receipt.json'
    if live:
        write(final,dict(lock=key,chain=chain,ended=timestamp(),slots=position))
    receipt = read(final)
    end = datetime.fromisoformat(receipt['ended'])
    require(receipt['chain']==chain and receipt['lock']==key and receipt['slots']==position==SLOTS
            and {p.name for p in folder.iterdir()}==expected and
            all(p.is_file() and not p.is_symlink() for p in folder.iterdir()),'incomplete study')
    elapsed = sum(row['seconds'] for _,rows,_ in batches for row in rows)
    require(end.tzinfo and end>=last and (end-started).total_seconds()+.01>=elapsed,
            'impossible study duration')
    return batches


def run(folder, key, answer):
    require(answer=='yes', 'explicit approval required')
    spec = _lock(folder, key, live=True)
    require({f.name for f in folder.iterdir()}=={'lock.json'},'expected unused plan')
    base._identity()
    approval = dict(lock=key,started=timestamp(),mode='LOCAL_OLLAMA',answer=answer)
    write(folder/'approved.json',approval)
    _collect_or_read(folder,spec,key,approval,live=True)


def _score(trial, rows, delivery):
    sources, kinds, usage = {}, [], []
    for row in rows:
        call = row['call']
        found, kind = base._answer(call,row)
        kinds.append(kind)
        sources.update(found)
        if row['status']=='RECEIVED':
            usage.append(base._meter(call,row['reply']))
    ins, outs = (sum(item[i] for item in usage) for i in (0,1))
    elapsed = sum(row['seconds'] for row in rows)
    require(ins+outs <= LIMITS['combined'] and outs<=LIMITS['output'],'over budget')
    measured = (all(r['status'] in ('RECEIVED','WITHHELD') for r in rows) and
                (not delivery or delivery['status']!='ERROR'))
    if measured:
        require(elapsed<=LIMITS['seconds'], 'time budget exceeded')
    grade = handoff56.grade(cases56.CASES[trial['case']],sources)
    valid = measured and grade['status']!='ERROR'
    return dict(case=trial['case'],arm=trial['arm'],level=trial['level'],grade=grade,
                responses=kinds,answer_id=digest(sources),valid=valid,
                rating=round(10*grade['passed']/15,2) if valid else None,
                owners=trial['assignment']['assignments'],seconds=elapsed,
                calls=sum(r['status']!='WITHHELD' for r in rows),
                inputs=ins if measured else None,outputs=outs if measured else None,
                generation_ns=sum(r['reply']['eval_duration'] for r in rows
                                  if r['status']=='RECEIVED') if measured else None,
                handoff_id=delivery['id'] if delivery else None,
                withheld=rows[-1]['ticket'].get('withheld'))


def verify(folder):
    key = read(folder/'lock.json')['id']
    spec = _lock(folder,key,live=False)
    batches = _collect_or_read(folder,spec,key,read(folder/'approved.json'),live=False)
    results = [_score(*b) for b in batches]
    arms = {}
    for arm in ARMS:
        summary = base._summary(arm,results)
        rows = [r for r in results if r['arm']==arm]
        eligible = [list(r['grade']['parts'].values())[-1] for r in rows
                    if all(x['status']=='PASS' for x in list(r['grade']['parts'].values())[:2])]
        summary.update(eligible_tasks=len(eligible) if summary['valid'] else None,
                       integration_passed=sum(g['passed'] for g in eligible) if summary['valid'] else None,
                       integration_total=5*len(eligible) if summary['valid'] else None,
                       integrated_tasks=sum(g['status']=='PASS' for g in eligible) if summary['valid'] else None,
                       withheld=sum(r['withheld'] is not None for r in rows),
                       format_ok=sum(r['responses'].count('OK') for r in rows))
        arms[arm]=summary
    complete=all(r['valid'] for r in results)
    return dict(protocol=spec['protocol'],lock=key,
                status='COMPLETE' if complete else 'INCONCLUSIVE',
                attempts=sum(s['calls'] for s in arms.values()),slots=SLOTS,
                arms=arms,results=results)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    modes=cli.add_subparsers(dest='mode',required=True)
    for mode in ('plan','run','verify'):
        cmd=modes.add_parser(mode)
        cmd.add_argument('folder',type=Path)
        if mode=='run':
            cmd.add_argument('--approve',required=True)
            cmd.add_argument('--answer',required=True,choices=['yes'])
    args=cli.parse_args()
    if args.mode=='plan':
        print(prepare(args.folder))
    elif args.mode=='run':
        run(args.folder,args.approve,args.answer)
    else:
        result=verify(args.folder)
        print(json.dumps(result,indent=2,allow_nan=False))
        if result['status']!='COMPLETE':
            raise SystemExit(1)


if __name__=='__main__':
    main()
