"""Separate local recovery of an exhausted, archived two-owner mission.

Only public observations, public tests and briefs inform generation. The
verifier replays all receipts before consulting the sealed project tests.
"""
import argparse
import ast
import json
from pathlib import Path
import time

from . import comparison, human_eval, project59, repair, session57, worker
from . import study57 as records, transport57 as wire
from .engineering import digest, require

PUBLIC = '670b485847ab311a439801eb6c381f1d845bcb1206367feef9710fe1e1725f80'
LIMITS = dict(attempts_per_owner=2, calls=4, input=3072, output=768, seconds=300)


def manifest(public):
    require(digest(public)==PUBLIC, 'unrecognized public incident')
    return dict(version='0.5.9', archive=project59.ARCHIVE, public=PUBLIC,
                project=project59.PROJECT, provider='ollama', model=comparison.IDENTITY,
                limits=LIMITS, order=sorted(public['jobs']),
                code={p.name:records.checksum(p) for p in Path(__file__).parent.glob('*.py')})


def prepare(archive, project, job):
    public,signatures,checks,expected = project59.history(archive,project)
    sources = {j['file']:j['source'] for j in public['jobs'].values()}
    require(project59.suites(sources,signatures,checks,expected)==expected,
            'original failure did not reproduce')
    for name,j in public['jobs'].items():
        cases = _assess(j,j['source'])
        require(cases['original']==expected[name+'/public'] and not cases['passes'],
                'no reproducible public trigger')
    plan = manifest(public)
    job.mkdir(mode=0o700)
    records._write(job/'public.json',public)
    records._write(job/'plan.json',plan)
    return dict(approval=digest([plan,str(job.resolve())]),study=digest(plan),limits=LIMITS,
                original=project59.ORIGINAL,queue=public['queue'])


def _load(job):
    public = records.read(job/'public.json')
    plan = manifest(public)
    require(digest(records.read(job/'plan.json'))==digest(plan),'changed code or recovery plan')
    return public,plan


def _examples(j):
    test,source = next(iter(j['tests'].items()))
    rows = {}
    for cls in ast.parse(source).body:
        if not isinstance(cls,ast.ClassDef):
            continue
        for fn in cls.body:
            if not isinstance(fn,ast.FunctionDef):
                continue
            expr, = fn.body
            call,expected = repair._assertion(expr)
            args = [ast.literal_eval(a) for a in call.args]
            rows[test[:-3]+'.'+cls.name+'.'+fn.name] = (args,expected)
    require(sorted(rows)==j['ids'],'unexpected public method')
    return rows


def _type_probes(j):
    """Additional public diagnostics derived from positive examples only.

    The briefs require exact integers. Substitute an equal int subclass
    at each position in each valid example, preserving the numerical value.
    No new probe is included in the original test count.
    """
    require('exact Python ints' in j['brief'] and 'ValueError' in j['brief'],
            'exact integer validation not specified')
    fn = j['signature'][0]
    lines = ['import unittest','from '+j['file'][:-3]+' import '+fn,
             'class Number(int): pass','class Exact(unittest.TestCase):']
    ids = []
    for key,(args,expected) in _examples(j).items():
        if expected=='ValueError':
            continue
        for i,value in enumerate(args):
            for pos,item in enumerate(value if isinstance(value,list) else [value]):
                if type(item)!=int:
                    continue
                values = [repr(x) for x in args]
                sub = f'Number({item})'
                if isinstance(value,list):
                    cells = [repr(x) for x in value]
                    cells[pos] = sub
                    sub = '['+', '.join(cells)+']'
                values[i] = sub
                name = key.split('.')[-1]+'_'+str(i)+'_'+str(pos)
                ids.append('probe.Exact.'+name)
                lines.extend(['    def '+name+'(self):','        with self.assertRaises(ValueError):',
                              '            '+fn+'('+', '.join(values)+')'])
    return {'probe.py':'\n'.join(lines)+'\n'},ids


def _assess(j,source):
    file = j['file']
    def run(tests,ids):
        return project59.run({file:source},{file:j['signature']},tests,ids)
    primary = run(j['tests'],j['ids'])
    if primary['status']!='RAN':
        return dict(passes=False,reason='UNSUPPORTED')
    probes = run(*_type_probes(j))
    require(probes['status']=='RAN','public diagnostic failed to execute')
    original,exact = primary['cases'],probes['cases']
    return dict(passes=all(v=='PASS' for v in [*original.values(),*exact.values()]),
                original=original,exact=exact)


def _prompt(j, findings, previous=None):
    signature = j['signature']
    name = signature[0]
    lines = ['Repair a failed Python module. Reimplement the whole function from its contract.',
             j['brief'].strip(), 'Public examples and measured status on the previous submission:']
    for key,(args,expected) in _examples(j).items():
        status = findings.get('original',{}).get(key,'NOT RUN')
        lines.append(f"{name}({', '.join(map(repr,args))}) -> {expected} [{status}]")
    if any(v!='PASS' for v in findings.get('exact',{}).values()):
        lines.append('Exact integer validation failed. An int subclass must raise ValueError.')
    if previous:
        lines.append('Last replacement rejected ('+previous+'). Reconsider each failed example. '
                     'Track the first and last valid index. Apply half-open bounds exactly. '
                     'Advance state only when accepting an item. Do not repeat the same mistake.')
    lines.extend(['Validate types before arithmetic. Use type(x) is int for exact integers. '
                  'Raise ValueError for invalid inputs. Maintain the loop invariant on every step. '
                  'Trace the public examples, including boundaries, before answering.',
                  'Use only plain Python with lists, tuples, loops, comparisons and arithmetic. '
                  'No imports, decorators, annotations, main block, examples or explanation.',
                  'Return a JSON object with only key "source" containing the entire definition of '
                  +f"def {name}({', '.join(signature[1:])}): including the function body."])
    return '\n'.join(lines)


def _current(book):
    require(digest(_load(book.root.parent)[1])==book.expected,'approved plan changed')
    if not book.replay:
        files = list(book.root.iterdir())
        require(all(f.is_file() and not f.is_symlink() for f in files)
                and {f.name:records.checksum(f) for f in files}==book.inventory,
                'reserved evidence changed')


def _dispatch(book, owner, attempt, prompt, findings):
    key = owner+'-'+str(attempt)
    maximum = LIMITS['output']
    reserved = wire.reserve(prompt)
    require(book.count<LIMITS['calls'] and reserved<=LIMITS['input'],'dispatch cap exceeded')
    request = wire.payload('ollama',prompt,maximum)
    if not book.replay:
        comparison._identity()
    _current(book)
    book.put(key+'.start',dict(owner=owner,attempt=attempt,request=request,
                               evidence=digest(findings),reserve=reserved))
    if book.replay:
        entry = records.read(book.root/(key+'.reply'))
        sent,end = entry['sent'],entry['end']
        answer = wire.parse('ollama',entry['raw'])
    else:
        _current(book)
        sent = time.monotonic_ns()-book.origin
        with worker.deadline(LIMITS['seconds']):
            answer = wire.request('ollama',prompt,maximum,LIMITS['seconds'])
        end = time.monotonic_ns()-book.origin
    book.put(key+'.reply',dict(sent=sent,end=end,raw=answer['raw']))
    require(type(sent) is int and type(end) is int and book.last_end<=sent<end
            and end-sent<=LIMITS['seconds']*10**9 and answer['input']<=reserved
            and answer['output']<=maximum,'invalid usage or request time')
    book.last_end = end
    book.count += 1
    _current(book)
    meter = dict(input=answer['input'],output=answer['output'],request_ns=end-sent)
    return session57._decode(answer['text'],['source'])['source'],meter


def _recover(book,owner,j):
    first = current = _assess(j,j['source'])
    require(not first['passes'] and 'original' in first,'public failure absent')
    candidate = j['source']
    attempts = []
    reason = None
    for i in range(1,LIMITS['attempts_per_owner']+1):
        prompt = _prompt(j,current,reason)
        proposed,meter = _dispatch(book,owner,i,prompt,current)
        if not human_eval._valid(proposed):
            reason = 'INVALID_RESPONSE'
        elif proposed==j['source']:
            reason = 'REPEATED_ORIGINAL'
            current = first
        else:
            current = _assess(j,proposed)
            if current['passes']:
                reason,candidate = 'PUBLIC_PASS',proposed
            else:
                reason = current.get('reason','PUBLIC_FAILURE')
        attempts.append(dict(meter=meter,source=digest(proposed),decision=reason,feedback=current))
        if reason in ('PUBLIC_PASS','INVALID_RESPONSE'):
            break
    result = dict(initial=first,attempts=attempts,selected=digest(candidate),decision=reason)
    book.put(owner+'.result',result)
    return candidate,result


def _run(job,*,replay,approval=None):
    public,plan = _load(job)
    directory = job/'collection'
    if not replay:
        require(approval==digest([plan,str(job.resolve())]),'wrong approval or job location')
        directory.mkdir(mode=0o700)
    book = records.Book(directory,'ollama',replay)
    book.expected = digest(plan)
    try:
        selected,report = {},{}
        for name in plan['order']:
            j = public['jobs'][name]
            selected[j['file']],report[name] = _recover(book,name,j)
        book.put('selected.json',selected)
        _current(book)
        book.put('closed.json',dict(study=digest(plan),calls=book.count,candidate=digest(selected),
                                    entries=book.inventory.copy()))
        _current(book)
        require(set(book.inventory)=={p.name for p in directory.iterdir()
                if p.is_file() and not p.is_symlink()}
                and len(list(directory.iterdir()))==len(book.inventory),'changed evidence inventory')
        receipt = dict(study=digest(plan),closure=records.checksum(directory/'closed.json'),
                       candidate=digest(selected),calls=book.count)
        return receipt,selected,report
    except Exception as exc:
        if not replay:
            records._write(directory/'STOP.json',dict(calls=book.count,reason=(
                exc.reason if isinstance(exc,wire.Stop) else type(exc).__name__)))
        raise


def collect(job,approval):
    return _run(job,replay=False,approval=approval)[0]


def verify(job,receipt):
    path = job/'collection'/'closed.json'
    require(records.checksum(path)==receipt,'unknown closure')
    out = _run(job,replay=True)
    require(out[0]['closure']==receipt,'closure changed during replay')
    return out


def grade(archive,project,job,receipt):
    proof,selected,report = verify(job,receipt)
    public,signatures,checks,expected = project59.history(archive,project)
    require(digest(public)==PUBLIC and digest(manifest(public))==proof['study'],
            'wrong mission or recovery revision')
    original = {j['file']:j['source'] for j in public['jobs'].values()}
    before = project59.suites(original,signatures,checks,expected)
    require(before==expected,'historical result did not reproduce')
    after = project59.suites(selected,signatures,checks,expected)
    delta = project59.transitions(before,after)
    complete = (all(r['decision']=='PUBLIC_PASS' for r in report.values())
                and bool(delta['gains']) and not delta['unresolved'] and not delta['losses'])
    status = 'RECOVERED' if complete else ('REGRESSION' if delta['losses'] else 'UNRESOLVED')
    return dict(**proof,queue=public['queue'],original_state='BLOCKED',promoted=False,
                status=status,owners=report,before=before,after=after,changes=delta)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest='action',required=True)
    for action in ('prepare','collect','verify','grade'):
        cmd = sub.add_parser(action)
        cmd.add_argument('job',type=Path)
        if action in ('prepare','grade'):
            cmd.add_argument('--archive',type=Path,required=True)
            cmd.add_argument('--project',type=Path,required=True)
        if action in ('grade','verify'):
            cmd.add_argument('--closure',required=True)
        if action=='collect':
            cmd.add_argument('--approval',required=True)
    a = cli.parse_args()
    if a.action=='prepare':
        result = prepare(a.archive,a.project,a.job)
    elif a.action=='collect':
        result = collect(a.job,a.approval)
    elif a.action=='verify':
        result = verify(a.job,a.closure)[0]
    else:
        result = grade(a.archive,a.project,a.job,a.closure)
    print(json.dumps(result,indent=2,sort_keys=True))


if __name__=='__main__':
    main()
