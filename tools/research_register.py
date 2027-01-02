"""Check a dated digest, render its register or stage private proposals for independent review."""
import argparse
from datetime import date
import json
from pathlib import Path

from aura import knowledge, workforce
from aura.engineering import digest, require, unique_object

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / 'docs/research/001.json'
SCOPE = 'TeamWright'
MARKDOWN = ROOT / 'docs/TeamWright-Research-Register.md'
REGISTERS = {
    '001': (INPUT, MARKDOWN),
    '002': (INPUT.with_name('002.json'), MARKDOWN.with_name('TeamWright-Research-002.md')),
}


def _local_source(name):
    path = (ROOT/name).resolve()
    return (name.startswith(('aura/', 'docs/', 'tests/', 'tools/')) and
            path.is_relative_to(ROOT) and path.is_file())


def _link(name):
    return f'[`{name}`](../{name})'


def read(path=INPUT):
    doc = json.loads(path.read_bytes(), object_pairs_hook=unique_object)
    mapping = json.loads((ROOT / 'docs/architecture-map.json').read_bytes())
    when = date.fromisoformat(doc['reviewed'])
    seen = set()
    for item in doc['entries']:
        key = item['id']
        require(key.startswith('D' + doc['digest'] + '-') and key not in seen, 'duplicate or unrelated entry')
        seen.add(key)
        require(date.fromisoformat(item['published']) <= when, 'postdated source')
        require(item['link'].startswith('https://arxiv.org/abs/')
                or item['link'] == 'https://vercel.com/changelog/harnessagent-v2-durable-execution'
                or _local_source(item['link']),
                'missing source')
        require(all(_local_source(name) for name in item['evidence'].split(' · ')),
                'missing project evidence')
        require(item['priority'] in ('P0','P1') and item['status'] in ('Partial','Open','Deferred','Closed'),
                'unclassified finding')
        require(item['checkpoints'] and set(item['checkpoints']) <= mapping['checks'].keys(), 'unknown checkpoint')
        for k in ('area','owner','source','section','finding','strength','weakness','gap','evidence','lesson'):
            require(type(item[k]) is str and item[k].strip() and item[k].isprintable(), 'missing ' + k)
    require(len(seen) > 0, 'empty digest')
    for row in doc.get('execution',[]):
        require(row['id'] in seen and date.fromisoformat(row['date']) >= when, 'bad follow-up')
        require(row['result'].strip() and _local_source(row['source']), 'empty follow-up')
    return doc


def render(doc):
    lines = ['# TeamWright | Research and engineering observations',
        '',f"**Digest #{doc['digest']}** · {doc['coverage']} · Reviewed {doc['reviewed']} IST",
        '',f"Baseline v{doc['baseline']} · Development v{doc['version']} · Engineering register",
        '',"**Decision.** Measure repeatable engineering quality before expanding delegation. "
        "Use separate checks for correct behavior and completion of every required review. "
        "Keep owner approval separate from verification.",
        '',"The paper dates below are arXiv submission dates. Research figures are author-reported. "
        "TeamWright observations come from local tests and simulated requests. "
        "No separate AURA release was evaluated.",
        '',"| ID | Area | Priority | Status | Responsible role | Checkpoints |",
        "| --- | --- | --- | --- | --- | --- |"]
    for x in doc['entries']:
        lines.append('| ' + ' | '.join([x[k] for k in ('id','area','priority','status','owner')] +
                                     [', '.join(x['checkpoints'])]) + ' |')
    for x in doc['entries']:
        link = x['link']
        if _local_source(link):
            link = '../'+link
        source = f"[{x['source']}]({link})"
        evidence = ' · '.join(_link(path) for path in x['evidence'].split(' · '))
        lines.extend(['', f"## {x['id']} · {x['area']}", '',
            f"Observed {doc['reviewed']} · Source dated {x['published']} · {source} · {x['section']}",
            '', x['finding'], '', '**Strength** — '+x['strength'], '', '**Weakness** — '+x['weakness'],
            '', ('**Closure** — ' if x['status']=='Closed' else '**Open work** — ')+x['gap'], '', '**Project evidence** — '+evidence])
    lines.extend(['', '## Execution log', '',
                  '| Date | Finding | Evidence | Result |', '| --- | --- | --- | --- |'])
    for row in doc.get('execution',[]):
        lines.append(f"| {row['date']} | {row['id']} | {_link(row['source'])} | {row['result']} |")
    lines.extend(['', '## How to update this record', '',
        'Record a dated follow-up against the same ID. Cite the new evidence, keep the previous result, '
        'and distinguish a local control from a live trial. Close an item only when its stated test has passed. '
        'A paper alone changes no architecture score.', '',
        'The proposed 20-task assessment counts all assignments, including failed or incomplete ones. '
        'Targets are 17 correct diagnoses, 16 independently verified repairs and zero accepted regressions, '
        'false approvals, duplicate attempts or premature completions. This record authorizes no spending.', ''])
    return '\n'.join(lines)


def lesson(doc, item):
    source = (f"{item['id']} | {item['published']} | {item['source']} | {item['link']} | "
              f"{item['section']} | {digest(item)}")
    text = f"{doc['reviewed']} | {item['area']} | {item['status']} | {item['lesson']}"
    require(len(source) <= 512 and len(text) <= 512, 'entry exceeds journal field limit')
    return text, source


def stage(path, doc):
    """Only insert a new topic. Never overwrite a pending, approved or retired decision."""
    with workforce.connection(path, write=True) as db:
        added = 0
        for x in doc['entries']:
            text, source = lesson(doc,x)
            events = knowledge.history(db,SCOPE,x['id'])
            if events:
                previous = events[0]['data']
                require(previous['text']==text and previous['source']==source
                        and previous['visibility']=='private', 'conflict in journal')
                continue
            knowledge.propose(db,SCOPE,x['id'],'lesson',text,author='codex',source=source,visibility='private')
            added += 1
    return added


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--digest', choices=REGISTERS, default='001')
    commands=parser.add_mutually_exclusive_group()
    commands.add_argument('--render',action='store_true')
    commands.add_argument('--stage-private',type=Path)
    args=parser.parse_args()
    source, output = REGISTERS[args.digest]
    doc = read(source)
    require(doc['digest'] == args.digest, 'wrong register')
    if args.render:
        output.write_text(render(doc),encoding='utf-8')
    require(render(doc)==output.read_text(encoding='utf-8'),'register and data differ')
    if args.stage_private:
        print('New private proposals',stage(args.stage_private,doc))
    else:
        print('Checked',len(doc['entries']),'dated observations')


if __name__=='__main__':
    main()
