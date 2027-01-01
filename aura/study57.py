"""Matched six-assignment collection and sealed, post-closure comparison."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import time

from . import comparison, comparison_route, evaluation57, session57, transport57 as wire, worker
from .engineering import digest, require, unique_object

PUBLIC = '7f7a61738290ec566df2f3e7a542a3e0b18295187d8804936f070799c2b75d54'
PRIVATE = '5ff73cd96ce0ba63960cf4346e2fc24002b5464637d0c1bbad7ab2d8bdc5fb81'
LIMITS = dict(input=6144, output=2048, requests=4, seconds=900,
              corrections=1, clarifications=0, retries=0, context=4096)
MODELS = dict(ollama=wire.OLLAMA_MODEL, gemini=wire.GEMINI_MODEL)
# USD nanodollars per token, including thinking. No tools, caching discounts or batch.
RATE_IN, RATE_OUT, CAP = 300, 2500, 250_000_000
MAX_COST = 24*(6144*RATE_IN + 2048*RATE_OUT)


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique_object,
                      parse_constant=lambda _: require(False,'invalid JSON number'))


def checksum(path):
    return sha256(path.read_bytes()).hexdigest()


def plan(public):
    require(checksum(public)==PUBLIC, 'public pack changed')
    cases = read(public)
    require(len(cases)==6 and all(set(c)==set(session57.public_only(c)) for c in cases.values()),
            'expected six public cases')
    for case in cases.values():
        comparison_route.route(case, 'dynamic')
    order = []
    arms = session57.ARMS
    # Reverse within each difficulty pair so every arm precedes every other 3/6 times.
    positions = ('0123','3210','2301','1032','1320','0231')
    for key,sequence in zip(sorted(cases),positions,strict=True):
        for index in sequence:
            order.append([key,arms[int(index)]])
    return dict(version='0.5.7', public=PUBLIC, private=PRIVATE, order=order, limits=LIMITS,
                models=MODELS, local=comparison.IDENTITY,
                sources={p.name:checksum(p) for p in sorted(Path(__file__).parent.glob('*.py'))},
                tier='standard', input_nusd=RATE_IN, output_nusd=RATE_OUT, cap_nusd=CAP,
                worst_nusd=MAX_COST, max_calls=84, minimum_interval_seconds=11,
                success='all published examples and 15/15 private with dependency use',
                scoring='first and final separately, failures and unsupported retained')


def preflight(public, expected):
    spec = plan(public)
    require(digest(spec)==expected and MAX_COST<=CAP, 'wrong manifest or budget')
    from .cases56 import CASES
    example = session57.public_only(CASES['mix'])
    require(evaluation57.public_helper(example,'clip',
            'def clip(x,limit): return min(limit,max(-limit,x))')['status']=='PASS',
            'isolated evaluator unavailable')
    return spec


def _write(path, value):
    import os
    with path.open('x',encoding='utf-8') as output:
        json.dump(value, output, sort_keys=True, allow_nan=False)
        output.flush()
        os.fsync(output.fileno())
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _permit(info, mode, identity):
    require(mode in MODELS and type(info) is dict, 'invalid permit')
    require(type(info.get('destination')) is str and len(info['destination'])==64, 'missing destination')
    base = dict(study=identity, mode=mode, model=MODELS[mode], owner_approved=True,
                destination=info['destination'])
    if mode=='gemini':
        base.update(operator='Muse', tier='standard', cap_nusd=CAP, input_nusd=RATE_IN,
                    output_nusd=RATE_OUT, dedicated_quota=True)
        for k,n in [('rpm',6),('tpm',24576),('requests_remaining',84)]:
            require(type(info.get(k)) is int and info[k]>=n, 'insufficient confirmed quota')
            base[k] = info[k]
    require(digest(base)==digest(info), 'explicit permit required for this exact study')


class Book:
    """Single writer. A started slot is never resumed. Replay uses only recorded replies."""
    def __init__(self, root, mode, replay):
        self.root, self.mode, self.replay = root, mode, replay
        self.inventory, self.previous_start = {}, None
        self.total = self.count = 0
        self.origin = time.monotonic_ns()
        self.last_end = 0

    def put(self, name, data):
        path = self.root/name
        if self.replay:
            require(digest(read(path))==digest(data), 'receipt mismatch '+name)
        else:
            _write(path,data)
        self.inventory[name] = checksum(path)

    def trial(self, number, key, case, arm, activation):
        timing = self.root/f'{number:02d}.clock'
        start = read(timing)['start_ns'] if self.replay else time.monotonic_ns()-self.origin
        require(type(start) is int and start>=self.last_end,'overlapping trials')
        self.put(timing.name,dict(start_ns=start))
        meter = dict(input=0,output=0,thinking=0,calls=0)
        previous = 0
        prefix = f'{number:02d}'
        def ask(prompt, maximum):
            nonlocal previous
            reserve = wire.reserve(prompt)
            if (reserve+maximum>wire.CONTEXT or meter['input']+reserve>LIMITS['input']
                    or meter['output']+maximum>LIMITS['output'] or meter['calls']>=4):
                return None
            paid = self.mode=='gemini'
            require(self.count<84 and (not paid or self.total+reserve*RATE_IN+maximum*RATE_OUT<=CAP),
                    'study spend or request ceiling')
            idx = prefix+'-'+str(meter['calls'])
            body = wire.payload(self.mode,prompt,maximum)
            request = dict(case=key,arm=arm,body=body,reserve=reserve,maximum=maximum,prior=meter.copy())
            self.put(idx+'.start', request)
            if self.replay:
                receipt = read(self.root/(idx+'.reply'))
                raw, elapsed = receipt['raw'], receipt['elapsed_ns']
                sent = receipt['sent_ns']
                response = wire.parse(self.mode,raw)
            else:
                if paid and self.previous_start is not None:
                    delay = 11_000_000_000-(time.monotonic_ns()-self.origin-self.previous_start)
                    if delay>0:
                        time.sleep(delay/1e9)
                sent = time.monotonic_ns()-self.origin
                require(not paid or self.previous_start is None
                        or sent-self.previous_start>=11_000_000_000, 'pace violation')
                remaining = LIMITS['seconds']-(time.monotonic_ns()-self.origin-start)/1e9
                require(remaining>0, 'deadline elapsed')
                with worker.deadline(remaining):
                    response = wire.request(self.mode,prompt,maximum,remaining,activation=activation)
                raw = response['raw']
                elapsed = time.monotonic_ns()-self.origin-start
            self.put(idx+'.reply',dict(raw=raw,elapsed_ns=elapsed,sent_ns=sent))
            require(type(sent) is int and sent>=start+previous and (self.previous_start is None
                    or sent-self.previous_start >= (11_000_000_000 if paid else 1)), 'request ordering')
            self.previous_start = sent
            require(type(elapsed) is int and sent-start<elapsed<=900_000_000_000
                    and response['input']<=reserve and response['output']<=maximum,
                    'deadline or reservation exceeded')
            previous = elapsed
            for k in ('input','output','thinking'):
                meter[k] += response[k]
            meter['calls'] += 1
            self.count += 1
            if paid:
                self.total += response['input']*RATE_IN+response['output']*RATE_OUT
            return response['text']
        result = session57.trial(case,arm,ask)
        if self.replay:
            wall = read(self.root/(prefix+'.trial'))['wall_ns']
        else:
            wall = time.monotonic_ns()-self.origin-start
        require(type(wall) is int and previous<=wall<=900_000_000_000,'trial time limit')
        self.last_end = start+wall
        row = dict(case=key,arm=arm,**result,meter=meter,wall_ns=wall)
        self.put(prefix+'.trial',row)
        return row


def collect(public, expected, mode, folder, permit, activation=None, *, replay=False):
    spec = preflight(public,expected)
    cases = read(public)
    require(checksum(public)==PUBLIC,'public pack changed')
    if replay:
        permit = read(folder/'permit.json')
    _permit(permit,mode,expected)
    if not replay:
        require(permit['destination']==digest(str(folder.resolve())), 'different approved location')
        require(activation==(wire.MUSE_ACK if mode=='gemini' else None),'wrong activation')
        if mode=='ollama':
            comparison._identity()
        folder.mkdir(mode=0o700)
    book = Book(folder,mode,replay)
    try:
        book.put('permit.json',permit)
        book.put('manifest.json',spec)
        rows = [book.trial(i,k,cases[k],a,activation) for i,(k,a) in enumerate(spec['order'])]
        require(digest(plan(public))==expected,'changed code or assignments')
        summary = dict(status='CLOSED',study=expected,mode=mode,count=book.count,
                       estimated_nusd=book.total,entries=book.inventory.copy())
        book.put('closed.json',summary)
        require({p.name for p in folder.iterdir()}==set(book.inventory),'unexpected or missing files')
        return rows,checksum(folder/'closed.json')
    except Exception as exc:
        if not replay:
            _write(folder/'STOP.json',dict(reason=exc.reason if isinstance(exc,wire.Stop)
                   else type(exc).__name__,confirmed_nusd=book.total,completed_calls=book.count,
                   accounting='pending request may be billable, do not retry'))
        raise


def compare(public, expected, private, folders, receipts):
    # Require the two externally recorded closure hashes before loading the oracle.
    runs = {}
    for mode in MODELS:
        rows, receipt = collect(public,expected,mode,folders[mode],None,replay=True)
        require(receipt==receipts[mode], 'wrong external closure reference')
        runs[mode] = rows
    require(checksum(private)==PRIVATE,'wrong hidden pack')
    checks, cases = read(private), read(public)
    require(checksum(private)==PRIVATE and checksum(public)==PUBLIC,'case change')
    grades, aggregates = [], {}
    for mode,rows in runs.items():
        aggregates[mode] = {}
        for row in rows:
            key,arm = row['case'],row['arm']
            totals = aggregates[mode].setdefault(arm,dict(assignments=0,first=0,final=0,
                        input=0,output=0,thinking=0,calls=0,wall_ns=0,private_passed=0,
                        eligible_consumer=0,consumer_passed=0,unsupported=0,blocked=0))
            totals['assignments'] += 1
            for k,v in row['meter'].items():
                totals[k] += v
            totals['wall_ns'] += row['wall_ns']
            case={**cases[key],**checks[key]}
            out = dict(mode=mode,case=key,arm=arm)
            for stage in ('first','final'):
                score = evaluation57.grade(case,row[stage])
                public_rows = evaluation57.public_observations(cases[key],row[stage])['observations']
                require(score['status']!='ERROR' and all(r['status']!='ERROR'
                            for r in public_rows.values()),'evaluator failure invalidates comparison')
                success = score['status']=='PASS' and all(r['status']=='PASS' for r in public_rows.values())
                out[stage] = dict(solved=success,public=public_rows,private=score)
                totals[stage] += int(success)
            end = score['parts'][case['parts'][-1]['name']]
            totals['private_passed'] += score['passed']
            eligible = end['status']!='BLOCKED' and all(
                public_rows[p['name']]['status']=='PASS' for p in case['parts'][:2])
            totals['eligible_consumer'] += 5*int(eligible)
            totals['consumer_passed'] += end['passed'] if eligible else 0
            totals['unsupported'] += int(score['status']=='UNSUPPORTED')
            totals['blocked'] += sum(1 for r in score['parts'].values() if r['status']=='BLOCKED')
            grades.append(out)
    return dict(study=expected,receipts=receipts,summary=aggregates,grades=grades)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('action',choices=('plan','preflight','collect','verify','compare'))
    cli.add_argument('public',type=Path)
    cli.add_argument('--study')
    cli.add_argument('--mode',choices=MODELS)
    cli.add_argument('--folder',type=Path)
    cli.add_argument('--permit',type=Path)
    cli.add_argument('--activation')
    cli.add_argument('--private',type=Path)
    for mode in MODELS:
        cli.add_argument('--'+mode,type=Path)
        cli.add_argument('--'+mode+'-receipt')
    a = cli.parse_args()
    if a.action=='plan':
        spec = plan(a.public)
        result = dict(study=digest(spec),manifest=spec)
    elif a.action=='preflight':
        spec = preflight(a.public,a.study)
        result = dict(study=a.study,calls=0,assignments=len(spec['order']),status='PREFLIGHT_ONLY',
                      max_nusd=MAX_COST,destination=digest(str(a.folder.resolve())) if a.folder else None)
    elif a.action=='compare':
        result = compare(a.public,a.study,a.private,{m:getattr(a,m) for m in MODELS},
                         {m:getattr(a,m+'_receipt') for m in MODELS})
    else:
        require(a.mode and a.folder and (a.action=='verify' or a.permit), 'missing collection parameters')
        rows, receipt = collect(a.public,a.study,a.mode,a.folder,
                                read(a.permit) if a.action=='collect' else None,
                                a.activation,replay=a.action=='verify')
        result = dict(mode=a.mode,study=a.study,closure=receipt,rows=len(rows))
    print(json.dumps(result,sort_keys=True,indent=2))


if __name__=='__main__':
    main()
