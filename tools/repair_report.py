"""Render the three recorded sensor repair stages without executing submitted code."""
import argparse
from collections import Counter
from html import escape
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from aura.audit import _counts
from aura.dialogue import read
from aura.engineering import require
from tools.comparison_report import COLORS, SUITES, TEMPLATE, diagnostic

STAGES = {'before': 'Original', 'first': 'First repair', 'final': 'Latest repair'}
GROUPS = {'public': 'Public', 'private': 'Held out', 'integrated': 'Joined'}

# Keep the paired trial's style and offline search/filter logic in one place.
STYLE = TEMPLATE.split('<style>', 1)[1].split('</style>', 1)[0]
SCRIPT = TEMPLATE.split('<script>', 1)[1].split('</script>', 1)[0]
EXTRA = """
body{font-family:system-ui,"DejaVu Sans",sans-serif}
.cards{grid-template-columns:repeat(3,minmax(0,1fr))}
.tools{display:grid;grid-template-columns:minmax(0,1fr) 256px auto}
.columns,summary{grid-template-columns:minmax(0,1fr) repeat(3,100px)}
summary:focus-visible{outline:3px solid #126456;outline-offset:-4px}
h1+p{max-width:76ch}
@media(max-width:920px){
 article{padding:15px}.cards{gap:10px}article p{font-size:13px}
 .columns,summary{grid-template-columns:minmax(0,1fr) repeat(3,74px)}
}
@media(max-width:760px){
 .cards{grid-template-columns:1fr}article{padding:12px 16px}
 .score{font-size:29px}.meter{height:6px;margin-bottom:6px}
 dl{padding-top:6px;margin-top:6px}dl div{display:flex;align-items:baseline}
 dd{font-size:15px;margin-left:5px}.columns,summary{grid-template-columns:minmax(0,1fr) repeat(3,59px);gap:4px;padding:12px 8px}
 .columns,b{font-size:12px}b{padding:4px}
}
@media(max-width:680px){.tools{grid-template-columns:minmax(0,1fr) auto}.tools input{grid-column:1/-1}}
@media(max-width:390px){dl div{display:block}dd{margin-left:0}.columns,summary{gap:2px}}
"""


def quantity(n, singular, plural):
    return f'{n} {singular if n==1 else plural}'


def stage_card(label, score, logs, frozen):
    cases = score['cases']
    require(cases.keys() == logs.keys() == SUITES.keys(), 'incomplete suite list')
    by_group = {group: Counter() for group in GROUPS}
    for suite, results in cases.items():
        record, pin = logs[suite], frozen['suites'][suite]
        _counts(record)
        require('NOT_TESTED' not in results.values(), 'incomplete repair stage')
        require(record['source'] == score['source'] and record['suite'] == pin['suite_digest']
                and record['ids'] == pin['ids'] == sorted(results), 'changed inputs or missing tests')
        for key, count, outcome in [('failed_ids', 'failures', 'FAIL'), ('error_ids', 'errors', 'ERROR')]:
            require(len(record[key]) == record[count] and sorted(record[key]) == sorted(k for k,v in results.items() if v == outcome),
                    'score differs from recorded outcomes')
        by_group[suite.split('/')[-1]].update(results.values())
    counts = sum(by_group.values(), Counter())
    require(set(counts) <= COLORS.keys() and score['counts'] == {s: counts[s] for s in COLORS},
            'incorrect totals')
    total = counts.total()
    breakdown = ''.join(f'<div><dt>{name}</dt><dd>{by_group[k]["PASS"]}/{by_group[k].total()}</dd></div>'
                        for k,name in GROUPS.items())
    return f"""<article><header>{label}</header>
<div class="score">{counts['PASS']}<span> / {total} passed</span></div>
<div class="meter"><i style="width:{100*counts['PASS']/total:.4f}%"></i></div>
<p>{counts['FAIL']} failed · {quantity(counts['ERROR'], 'error', 'errors')} · {counts['NOT_TESTED']} untested</p>
<dl>{breakdown}</dl></article>"""


def case_row(suite, case, scores, logs):
    states = [scores[k]['cases'][suite][case] for k in STAGES]
    title = case.rsplit('.', 1)[-1].removeprefix('test_').replace('_', ' ').capitalize()
    label = SUITES[suite] if suite != 'integrated' else 'End to end · joined'
    lines, chips = [case], []
    for (k,stage), state in zip(STAGES.items(), states, strict=True):
        note = ('All assertions passed.' if state == 'PASS' else 'No complete result.'
                if state == 'NOT_TESTED' else diagnostic(logs[k][suite]['log'], case))
        lines.append(f'{stage} · {COLORS[state]}\n{note}')
        chips.append(f'<b class="{state}" aria-label="{stage} {COLORS[state]}">{COLORS[state]}</b>')
    changed = int(len(set(states)) > 1)
    bad = int(states[-1] != 'PASS')
    gained = int(states[0] in ('FAIL','ERROR') and states[-1] == 'PASS')
    lost = int(states[0] == 'PASS' and states[-1] in ('FAIL','ERROR'))
    detail = escape('\n\n'.join(lines))
    row = f"""<details data-diff="{changed}" data-bad="{bad}" data-gained="{gained}" data-lost="{lost}">
<summary><span>{escape(title)}<small>{label}</small></span>{''.join(chips)}</summary>
<pre>{detail}</pre></details>"""
    return changed, bad, gained, lost, row


def render(folder):
    scores = read(folder/'scores.json')
    frozen = read(ROOT/'evidence/repair/baseline-inventory.json')
    require(scores.keys() == STAGES.keys() and scores['before']['cases'] == frozen['baseline_cases']
            and scores['before']['source'] == frozen['source_digest'], 'wrong stages or baseline')
    logs = {k: read(folder/(k+'.suites.json')) for k in STAGES}
    cards = ''.join(stage_card(label, scores[k], logs[k], frozen) for k,label in STAGES.items())
    rows = [case_row(suite, case, scores, logs) for suite in SUITES
            for case in frozen['suites'][suite]['ids']]
    rows.sort(key=lambda row: (-row[0], -row[1]))
    changed, bad, gained, lost, markup = zip(*rows)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sensor repair results · AURA</title><style>{STYLE}{EXTRA}</style></head>
<body><nav><strong>AURA</strong><span>Local Ollama · 26 Dec 2026</span></nav>
<main><h1>Did the repairs work?</h1>
<p>Qwen2.5-Coder 3B had up to two attempts per module. It saw its previous code, the contract and public test results. The verifier withheld the other tests, including all joined scenarios.</p>
<div class="cards">{cards}</div>
<p>Each stage pairs the counter and missing-range modules. The latest stage uses the last available attempt for each. Joined checks exercise both modules together.</p>
<h2>What changed</h2>
<p>The latest repair has {quantity(sum(gained), 'new pass', 'new passes')} and {quantity(sum(lost), 'regression', 'regressions')} compared with the original. Open a row for details.</p>
<div class="tools"><input type="search" aria-label="Search checks" placeholder="Search checks…">
<select aria-label="Filter results"><option value="all">All checks</option>
<option value="diff">Changed at any stage ({sum(changed)})</option>
<option value="bad">Still unresolved ({sum(bad)})</option>
<option value="pass">Passing now ({len(rows)-sum(bad)})</option>
<option value="gained">New passes ({sum(gained)})</option>
<option value="lost">Regressions ({sum(lost)})</option></select>
<span id="count" role="status">{len(rows)} / {len(rows)}</span></div>
<div class="list"><div class="columns">Check<span>Original</span><span>First</span><span>Latest</span></div>
{''.join(markup)}</div>
<footer>Each row represents one test method. Some methods cover many inputs. This comparison records test outcomes for one assignment.</footer></main>
<script>{SCRIPT}</script></body></html>"""


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    page = render(args.folder)
    with args.output.open('x', encoding='utf-8') as output:
        output.write(page)
