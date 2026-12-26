"""Reproduce the paired trial before displaying outcomes. No inference requests."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from aura.dialogue import read
from aura.engineering import require
from aura.trace_compare import ARMS, timeline
from tools.trace_study import TASKS, ORDER, campaign, base, assignment


def totals(rows):
    """Calls, attempts, candidates and qualified assignments have different denominators."""
    calls = [call for row in rows for call in row['calls'] if call.get('state') != 'NOT_STARTED']
    def usage(field):
        return sum(c[field] for c in calls) if all(field in c for c in calls) else None
    return dict(tasks=len(set(r['task'] for r in rows)), attempts=len(rows),
                model_calls=len(calls), seconds=round(sum(c['seconds'] for c in calls), 3),
                output_tokens=usage('tokens'), prompt_tokens=usage('prompt_tokens'),
                values_matched=sum(bool(r.get('gate', {}).get('trace', {}).get('matches')) for r in rows),
                accepted=sum(bool(r.get('gate', {}).get('permit_write')) for r in rows),
                implementations=sum(c['stage']=='write' for c in calls),
                submissions=sum('source_sha256' in r for r in rows),
                independently_tested=sum('qa' in r for r in rows),
                qualified=sum(r['qualified'] for r in rows))


def results(folder, *, trusted=False):
    summary = campaign(folder, trusted=trusted)
    approval = read(folder/'approval.json')
    rows = summary['attempts']
    report = dict(scope_id=summary['scope_id'], approved=approval['at'], finished=rows[-1]['closed'],
                  protocol=approval['scope']['protocol'], groups={}, tasks={}, attempts=[])
    for name, tasks in [('comparison', TASKS[:-1]), ('validation', TASKS[-1:]), ('all', TASKS)]:
        report['groups'][name] = {arm: totals([r for r in rows if r['arm']==arm and r['task'] in tasks])
                                  for arm in ARMS}
    for task in TASKS:
        taskdata = approval['scope']['tasks'][task]
        counts = {label: read(base.ROOT/'evidence/trace-study/qa'/f'{task}-{label}.json')['counts']
                  for label in ('starter','reference')}
        job = assignment(task)[2]
        report['tasks'][task] = dict(counts=counts, example=taskdata['example'],
                                    brief=job['brief'], starter=job['files'], timeline=timeline(job, taskdata['trace']))
    for row in rows:
        path = folder/row['arm']/f"{row['task']}-{row['attempt']}"
        details = dict(row)
        details['cached'] = []
        for call in row['calls']:
            receipt = read(path/(call['stage']+'.json'))['call']
            require(not receipt.get('response',{}).get('truncated',False), 'truncated context')
            details['cached'].append(receipt.get('response',{}).get('prompt_eval_cached_count'))
        for label in ('cause', 'source'):
            if label+'_review' in row:
                details[label] = read(path/(label+'.review.json'))
        if 'qa' in row:
            qa = read(path/'independent.json')
            details['suites'] = {label: dict(passed=sum(v=='PASS' for v in cases.values()),
                                            ran=len(cases)) for label,cases in qa['cases'].items()}
        report['attempts'].append(details)
    require([(r['task'],r['arm']) for r in rows if r['attempt']==1] == ORDER, 'incomplete pairing')
    return report


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('folder', type=Path)
    cli.add_argument('--trusted-code', action='store_true')
    args = cli.parse_args()
    report = results(args.folder, trusted=args.trusted_code)
    print(json.dumps(report, indent=2))
