"""Check the adoption register from a source tree, optionally against a prior commit."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tomllib

from aura.engineering import require

ROOT = Path(__file__).resolve().parents[1]
PATH = 'docs/adoption-checklist.md'
REQUIRED = {f'{p}{n}' for p, count in [('PS',6), ('PC',4), ('N',2), ('TW',1)]
            for n in range(1, count+1)}


def rows(text):
    table = text.split('## Revision log\n')
    require(len(table) == 2, 'need one revision log')
    return [line for line in table[1].splitlines() if line.startswith('| ')
            and not line.startswith('| Version |')]


def validate(text, version, prior=None):
    items = re.findall(r'^\| ([A-Z]+\d+) \| [0-9.]+ \| \[([ x])\] .+', text, re.M)
    require(len(dict(items)) == len(items) and REQUIRED <= dict(items).keys(),
            'missing, duplicate or malformed adoption item')
    log = rows(text)
    require(log, 'empty revision log')
    previous = None
    revision = 0
    for line in log:
        cells = [c.strip() for c in line.split('|')[1:-1]]
        require(len(cells) == 5 and all(cells) and re.fullmatch(r'\d+\.\d+\.\d+', cells[0]),
                'record version, revision, scope, evidence and score')
        current = tuple(map(int, cells[0].split('.')))
        require(previous is None or current >= previous, 'version moved backwards')
        revision = revision+1 if previous == current else 1
        require(cells[1] == str(revision), 'revision missing or out of order')
        previous = current
    require(cells[0] == version and f'**v{version} · Revision {revision} · ' in text,
            'update checklist version and revision')
    if prior is not None:
        history = rows(prior) if prior else []
        require(log[:len(history)] == history and len(log) > len(history),
                'retain earlier revisions and append evidence for this change')
    return dict(version=version, revision=revision, items=len(items),
                completed=sum(mark == 'x' for _, mark in items))


def check(base=None):
    prior = None
    if base is not None:
        def git(*args):
            return subprocess.check_output(['git', *args], cwd=ROOT, text=True)
        sha = git('rev-parse', '--verify', '--end-of-options', base+'^{commit}').strip()
        prior = git('show', sha+':'+PATH) if git('ls-tree', sha, '--', PATH) else ''
    version = tomllib.loads((ROOT/'pyproject.toml').read_text())['project']['version']
    return validate((ROOT/PATH).read_text(), version, prior)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', help='earlier revision whose history must be preserved and extended')
    print(json.dumps(check(parser.parse_args().base), sort_keys=True))
