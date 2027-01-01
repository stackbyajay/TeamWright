"""Rebuild the archived task, bind the approved producer tickets and verify receipts offline."""
from pathlib import Path
import hashlib
import sys

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parent), str(HERE.parents[1])]
import match61 as m
import judge61
from aura.cases56 import CASES
from aura import evaluation57, session57

RECORD = '4bd03b98820a0bc6355dba9e7f9dc448fd24d40be01125adb3c53d83d8863a22'
RECEIPT = '78659cbd284dfad51af44d064cad217bd293e48af07186113d508faf3b278869'
ORIGINAL = '6c5bcfc39a8817b8f692f5bd6013c6274b37e501bdc7ae7edb129cdd83db2a0d'
CASE = CASES['blocks']
TARGET = 'block_peaks'
NAMES = ('original', *m.ORDER64)


def archived(folder):
    record = (folder/'26.json').read_bytes()
    m.check(hashlib.sha256(record).hexdigest() == RECORD and
            m.sha(folder/'receipt.json') == RECEIPT, 'wrong historical input')
    return m.decode(m.decode(record)['reply']['message']['content'])


def expected(samples, width):
    return [max(range(start, min(start + width, len(samples))), key=lambda j: abs(samples[j]))
            for start in range(0, len(samples), width)]


def measure(drafts, probe):
    # Only the three previously inspected immutable definitions run here.
    # The generated candidate never enters this interpreter.
    m.check(m.digest(drafts) == ORIGINAL, 'unexpected source')
    ns = {'__builtins__': dict(range=range, len=len, max=max, abs=abs)}
    for name in ('peak_pos', 'chunks', TARGET):
        exec(compile(drafts[name], name, 'exec'), ns)
    split, peak = ns['chunks'], ns['peak_pos']
    calls, trace = [], []

    def chunks(samples, width):
        groups = split(samples, width)
        calls.append(groups)
        return groups

    def peak_pos(group):
        i = len(trace)
        m.check(len(calls) == 1 and group is calls[0][i], 'unexpected helper order')
        j = peak(group)
        trace.append(dict(block=i, start=sum(map(len, calls[0][:i])), values=group, local=j))
        return j

    ns.update(chunks=chunks, peak_pos=peak_pos)
    result = ns[TARGET](*probe)
    m.check(len(calls) == 1 and len(result) == len(trace) == len(calls[0]), 'missing calls')
    for row, value in zip(trace, result):
        row['stored'] = value
    return result, trace


def build(drafts, links):
    m.check(set(links) == set(NAMES) and len({v['id'] for v in links.values()}) == 3,
            'wrong ticket set')
    helpers = {name: drafts[name] for name in ('chunks', 'peak_pos')}
    for link in links.values():
        m.check(link['sources'] == helpers, 'handoff mismatch')
    probe, required = CASE['public_checks'][TARGET][0]
    actual, trace = measure(drafts, probe)
    test = [[5, 1, 2, -7], 2]
    m.check(expected(*probe) == required and actual != required, 'unconfirmed failure')
    i = next(i for i, (a, b) in enumerate(zip(actual, required)) if a != b)
    m.check(all(r['local'] == r['stored'] and r['start'] + r['local'] == want
                for r, want in zip(trace, required)), 'cause not supported')
    cert = dict(cause='C', block=i, local=trace[i]['local'], expected=required[i],
                probe=expected(*test)[-1])
    task = dict(case64='blocks', receipt=RECORD,
                spec='\n'.join(part['spec'] for part in CASE['parts']),
                source=drafts[TARGET], helpers=links['predict-blocks']['sources'],
                probe=probe, actual=actual, required=required, test=test, causes={
                    'A': 'The splitter drops the last complete block.',
                    'B': 'The peak helper chooses the last peak when magnitudes tie.',
                    'C': 'The consumer stores each local peak index without adding the block start.',
                    'D': 'The peak helper compares signed values instead of magnitudes.'},
                accepted=[m.digest(cert)])
    tasks = {m.ORDER64[0]: task, m.ORDER64[1]: dict(task, helpers=links['measured-blocks']['sources'], trace=trace)}
    return dict(job=m.JOB64, version='0.6.4', collector=m.sha(Path(m.__file__)),
                protocol=m.sha(HERE.with_name('block64.py')), order=list(m.ORDER64),
                limits=m.LIMITS, handoff=m.digest(links), tasks=tasks), cert


def reconstruct(root):
    links = {key: m.decode((root/'workflow'/key/'handoff.json').read_bytes()) for key in NAMES}
    drafts = archived(root/'archive56')
    pack, cert = build(drafts, links)
    m.check((root/'public.json').read_bytes() == m.encoded(pack), 'changed project or handoff')
    return drafts, cert


def classify(answer, cert, other):
    """Independently compare the typed fields and explain a local/global index mix-up."""
    fields = sorted(k for k, v in cert.items() if type(answer) is dict
                    and type(answer.get(k)) is type(v) and answer[k] == v)
    exact = len(fields) == len(cert) and set(answer) == set(cert)
    issues = []
    if type(answer) is dict:
        if (type(answer.get('probe')) is int and answer['probe'] == other['local']
                and other['local'] != cert['probe']):
            issues.append('SECOND_INPUT_LOCAL_INDEX')
        if type(answer.get('block')) is int and answer['block'] != cert['block']:
            issues.append('WRONG_FIRST_BLOCK')
    return dict(answer=answer, correct=fields, diagnosed=exact, issues=issues)


def analyse(root, closure):
    drafts, cert = reconstruct(root)
    receipt, replies = m.verify(root/'public.json', '7b', root/'7b', closure)
    test = m.decode((root/'public.json').read_bytes())['tasks'][m.ORDER64[0]]['test']
    _, trace = measure(drafts, test)
    arms = {}
    for key in m.ORDER64:
        reply = replies[key]
        try:
            answer = m.decode(reply['diagnosis'])
        except (TypeError, ValueError, RecursionError):
            answer = None
        row = classify(answer, cert, trace[-1])
        m.check(row['diagnosed'] is reply['passed'], 'gate disagreement')
        meter = reply.get('repair_meter')
        attempted = meter is not None and meter.get('action') not in ('SKIP_STAGE', 'SKIP_PROVIDER')
        m.check(row['diagnosed'] or ('repair' not in reply and meter is None), 'unearned attempt')
        code = judge61.proposal(reply['repair']) if attempted else None
        row.update(attempted=attempted, proposed_sha256=sha_text(code) if code else None)
        arms[key] = row
    return dict(**receipt, certificate=cert, second=trace, arms=arms)


def sha_text(text):
    return hashlib.sha256(text.encode()).hexdigest()


def checked(drafts):
    """Public examples, helper use and original private scores retain separate denominators."""
    result = evaluation57.grade(CASE, drafts)
    public = evaluation57.public_observations(session57.public_only(CASE), drafts)
    return dict(private=result, public=public)


def verify_closed(root, closure):
    """Fail closed if a reference response is credited to a model or crosses a ticket."""
    from tools import workflow64 as w
    report = analyse(root, closure)
    drafts = archived(root/'archive56')
    original = checked(drafts)
    before = original['private']
    m.check(before['passed'] == 12 and before['total'] == 15 and
            before['parts'][TARGET]['reason'] == 'WRONG_ANSWER', 'unexpected baseline')
    runs = {key: w.verify(root/'workflow'/key) for key in (*NAMES, 'reference')}
    m.check(len({run['mission'] for run in runs.values()}) == len(runs) and
            len({run['id'] for run in runs.values()}) == len(runs), 'reused mission')
    base = runs['original']
    m.check(base['status'] == 'BLOCKED' and base['approved_sha256'] == sha_text(drafts[TARGET])
            and base['evaluation57']['parts'] == before['parts'], 'wrong baseline admission')
    for key, row in report['arms'].items():
        run = runs[key]
        if row['proposed_sha256'] is None:
            reason = 'DIAGNOSIS_REJECTED' if not row['diagnosed'] else 'NO_VALID_SOURCE'
            m.check(run['status'] == 'CANCELLED' and run['reason'] == reason
                    and run['evaluation57'] is None and run['integration'] == 'NOT_RUN',
                    'unearned submission')
            row.update(status=reason, retained=before['passed'], repaired=False)
        else:
            m.check(run['approved_sha256'] == row['proposed_sha256'], 'substituted proposal')
            passed = (run['status'] == 'PASS' and run['integration'] == 'PASS'
                      and run['evaluation57']['passed'] == before['total'])
            row.update(status=run['status'], retained=before['total'] if passed else before['passed'],
                       repaired=passed)
    ref = runs['reference']
    ref_source = m.decode((root/'workflow/reference/consumer.json').read_bytes())['source']
    dependency = w.usage64.check(dict(drafts, block_peaks=ref_source))
    m.check(dependency['status'] == 'PASS', 'per-block dependency check failed')
    m.check(ref['approved_sha256'] == REFERENCE_SHA and ref['status'] == 'PASS'
            and ref['evaluation57']['passed'] == 15 and ref['integration'] == 'PASS'
            and ref['audit']['rerun'] == 'PASS', 'missing positive control')
    return dict(**report, baseline=original, missions=runs, reference_usage=dependency,
                reference_credited=False, promoted=False)


# Operator-provided positive control, never sent to the model.
REFERENCE_SHA = '2975e1099ef59ec3654401867c55963653772cfe3bfe525d6c797a07516d1ce0'

if __name__ == '__main__':
    import argparse
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('closure')
    opts = parser.parse_args()
    print(json.dumps(verify_closed(opts.root, opts.closure), sort_keys=True, indent=2))
