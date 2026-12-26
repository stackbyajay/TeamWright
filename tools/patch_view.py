"""Replay a closed repair study and build an offline comparison. No model calls."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aura import providers
from aura.dialogue import read
from aura.engineering import digest, require
from tools import patch_trial


def totals(rows):
    """Count successes once per assignment. Only returned evidence has a score."""
    tested = [row for row in rows if 'qa' in row]
    reviewed = [row for row in rows if 'cause_review' in row]
    calls = [row['call'] for row in rows]

    def usage(key):
        return sum(c[key] for c in calls) if all(key in c for c in calls) else None

    return dict(tasks=len({row['task'] for row in rows}), attempts=len(rows),
                qualified=sum(row['qualified'] for row in rows),
                first=sum(row['qualified'] and row['attempt'] == 1 for row in rows),
                submitted=sum('proposed_sha256' in row for row in rows),
                tested=len(tested), reviewed=len(reviewed),
                explained=sum(row['cause_verified'] for row in reviewed),
                seconds=round(usage('seconds'), 3), tokens=usage('tokens'),
                prompt_tokens=usage('prompt_tokens'))


def checked(path, expected):
    """Bind the extra display fields to the records used in the replay."""
    record = read(path)
    require(digest(record) == expected, f'changed evidence in {path.name}')
    return record


def detail(folder, row):
    result = dict(row)
    if 'proposed_sha256' in row:
        step = f"{row['size']}-{row['task']}-{row['attempt']}"
        receipt = checked(folder/'steps'/step/'patch.json', row['receipt'])
        answer = providers._decode(providers._content(receipt['call']['response'], 'ollama'))
        require(patch_trial.base.sha(answer['source'].encode()) == row['proposed_sha256'],
                'changed proposal')
        result['answer'] = answer
    if 'packet' in row:
        directory = folder/'blind'/row['packet']
        for kind in ('source', 'cause'):
            result[kind] = checked(directory/f'{kind}.review.json', row[kind+'_review'])
        if 'qa' in row:
            result['cases'] = checked(directory/'independent.json', row['qa'])['cases']
    return result


def results(folder, *, trusted=False):
    summary = patch_trial.campaign(folder, trusted=trusted)
    rows = summary['attempts']
    require(tuple((r['size'], r['task']) for r in rows if r['attempt'] == 1) == patch_trial.ORDER,
            'incomplete comparison')
    approval = read(folder/'approval.json')
    scope = approval['scope']
    require(digest(scope) == summary['scope'], 'changed study scope')
    frozen = read(patch_trial.SOURCE/'approval.json')['scope']
    require(digest(frozen) == scope['frozen'], 'changed assignments')
    tasks = {}
    for task in patch_trial.study.TASKS:
        policy = frozen['tasks'][task]
        job = patch_trial.study.assignment(task)[2]
        require(digest(job['files']) == policy['source'] and digest(job['brief']) == policy['contract'],
                'changed starter or brief')
        (name, original), = job['files'].items()
        controls = policy['controls']
        tasks[task] = dict(example=policy['example'], brief=job['brief'], module=name, original=original,
                           baseline=patch_trial.base.cases(controls['starter']),
                           reference=patch_trial.base.cases(controls['reference']))
    return dict(protocol=scope['protocol'], scope=summary['scope'], frozen=scope['frozen'],
                approved=approval['at'], finished=rows[-1]['closed'], tasks=tasks,
                models={size: totals([r for r in rows if r['size'] == size]) for size in patch_trial.PINS},
                attempts=[detail(folder, row) for row in rows])


def render(data):
    template = Path(__file__).with_suffix('.html').read_text(encoding='utf-8')
    # Keep all model text in a non-executable JSON block, including literal </script>.
    payload = json.dumps(data, separators=(',', ':'), sort_keys=True, allow_nan=False)
    return template.replace('@@EVIDENCE@@', payload.replace('<', r'\u003c'))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('folder', type=Path)
    cli.add_argument('output', type=Path)
    cli.add_argument('--trusted-code', action='store_true',
                     help='execute the archived, inspected candidates in the local replay')
    args = cli.parse_args()
    data = results(args.folder, trusted=args.trusted_code)
    args.output.write_text(render(data), encoding='utf-8')


if __name__ == '__main__':
    main()
