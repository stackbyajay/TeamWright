"""Render the paired sensor trial from saved records without running candidates."""
import argparse
from collections import Counter
from html import escape
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from aura.dialogue import read
from aura.engineering import require, same_inventory, digest
from aura.repair import _failed, assess_trace, choose, progress
from tools.comparison_report import COLORS, SUITES, diagnostic, duration
from tools.repair_report import EXTRA, GROUPS, SCRIPT, STYLE, quantity
from tools.score_pair import elapsed

LABELS = {'solo': 'Solo baseline', '3b': '3B', '7b': '7B'}
TASKS = {'counter': 'Counter rollover', 'gaps': 'Missing ranges'}
STATES = {'SUBMITTED': 'Submitted', 'INVALID_PROPOSAL': 'Rejected', 'TIMEOUT': 'Timed out',
          'REQUEST_FAILED': 'Request failed', 'UNAVAILABLE': 'Unavailable'}
DECISIONS = {'BLOCKED': 'Blocked', 'NEEDS_INDEPENDENT_REVIEW': 'Needs independent review'}
FILTERS = {'diff': '3B and 7B differ', 'changed': 'Changed from baseline', 'gained': 'New pass on either',
           'lost': 'Regression on either', 'untested': 'Missing result', 'bad': 'Unresolved on either',
           'pass': 'Both models passed'}

CSS = """
a{color:#086b59;text-underline-offset:3px}h1+p{max-width:86ch}
.tag{font-size:13px;font-weight:600;padding:3px 8px;border-radius:6px;background:#e8eeea}
.BLOCKED,.wrong{color:#9a3925;background:#ffede6}.right{color:#066448;background:#def5e9}
article header{gap:8px;flex-wrap:wrap}.gain{font-weight:600;margin-top:8px}
.traces{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;margin:15px 0}
section{border-radius:14px;background:white;border:1px solid #d8e1dc;padding:18px;overflow-wrap:anywhere}
h3{margin:0 0 4px;font-size:17px}code{font:13px/1.5 ui-monospace,monospace;white-space:pre-wrap}
section>code{color:#126456}section p{margin:6px 0 0;font-size:13px}
.prediction{border-top:1px solid #d8e1dc;margin-top:12px;padding-top:10px}
.prediction header{font-size:15px;gap:8px;flex-wrap:wrap}
.trace{display:grid;grid-template-columns:80px minmax(0,1fr);gap:4px;margin-top:6px;font-size:13px}
.trace code{justify-self:start;max-width:100%}.trace span{color:#52655f}
nav strong{margin-right:auto}nav a{margin-left:16px}summary small{margin-top:2px}
dl{display:grid;grid-template-columns:repeat(3,minmax(0,1fr))}dl div{display:block}
dd{font-size:clamp(15px,1.6vw,17px);margin:0}dt,dd small{font-size:12px}
@media(min-width:761px) and (max-width:970px){article{padding:12px}dt{font-size:11px}}
@media(max-width:860px){.traces{grid-template-columns:1fr;gap:10px}section{padding:14px}}
@media(max-width:920px){b.NOT_TESTED{font-size:11px;padding:4px 2px;letter-spacing:-.01em}}
@media(max-width:500px){.columns,summary{grid-template-columns:minmax(0,1fr) repeat(3,60px)}b{font-size:11px}}
"""


def verify(score, logs, reference):
    """Match every scored method to its log. A missing module also prevents a join."""
    tasks = score.get('tasks')
    available = set(TASKS) if tasks is None else {name for name in tasks if tasks[name]['state']=='SUBMITTED'}
    expected = set(SUITES) if available == TASKS.keys() else {s for s in SUITES if s.split('/')[0] in available}
    require(logs.keys() == expected and score['cases'].keys() == SUITES.keys(), 'wrong suites')
    counts = Counter()
    for suite in SUITES:
        row, pin = logs.get(suite), reference[suite]
        outcomes = dict.fromkeys(pin['ids'], 'NOT_TESTED')
        if row is not None:
            require(row['suite'] == pin['suite'] and row['source'] == score['source'], 'wrong inputs')
            if (row.get('runner_exit') == 0 and same_inventory(row, pin)
                    and not any(row[k] for k in ('skipped', 'unexpected', 'expected'))
                    and len(row.get('failed_ids', [])) == row['failures']
                    and len(row.get('error_ids', [])) == row['errors']):
                _failed(row)
                outcomes = {key: 'FAIL' if key in row['failed_ids'] else
                            'ERROR' if key in row['error_ids'] else 'PASS' for key in pin['ids']}
        require(outcomes == score['cases'][suite], 'case results differ from logs')
        counts.update(outcomes.values())
    require(digest(score['counts']) == digest({k: counts[k] for k in COLORS}), 'wrong totals')
    if tasks:
        for name,task in tasks.items():
            require(task['state'] in STATES,'unknown submission state')
            if task['state']!='SUBMITTED':
                require(not {'progress','next_action'} & task.keys(),'unexecuted progress')
                if task['state']!='INVALID_PROPOSAL':
                    require(not {'trace','diagnosis','change','tokens','prompt_tokens'} & task.keys(),
                            'unavailable response with fabricated usage')
                continue
            require({'diagnosis','trace','change','next_action'}<=task.keys(),'missing prediction or change')
            step=task.get('progress')
            if step is None:
                require(task['next_action']=='ESCALATE' and task.get('reason'),
                        'inconclusive public comparison must escalate')
            else:
                passed=all(state=='PASS' for state in score['cases'][name+'/public'].values())
                require((step['outcome']=='PUBLIC_PASS')==passed and
                        task['next_action']==choose(step,remaining=0),'inconsistent public verdict')
        eligible = counts['PASS'] == counts.total() and all(
            t.get('next_action') == 'INDEPENDENT_REVIEW' and t['trace']['matches'] for t in tasks.values())
        require(score['decision'] == ('NEEDS_INDEPENDENT_REVIEW' if eligible else 'BLOCKED'),
                'decision differs from recorded checks')


def usage(calls):
    def tokens(field):
        values = [call.get(field) for call in calls]
        return 'Unknown' if None in values else f'{sum(values):,}'
    return duration(sum(elapsed(c['elapsed']) for c in calls)), tokens('prompt_tokens'), tokens('tokens')


def card(key, score, original):
    counts = score['counts']
    total = sum(counts.values())
    if key == 'solo':
        status, label, gain = '', 'Original', 'One combined 3B call'
        stats = duration(score['wall_seconds']), f"{score['prompt_tokens']:,}", f"{score['generated_tokens']:,}"
    else:
        status = score['decision']
        label = DECISIONS[status]
        stats = usage(score['tasks'].values())
        pairs = [(original[s][k], v) for s, cases in score['cases'].items() for k,v in cases.items()]
        gained = sum(a != 'PASS' and b == 'PASS' for a,b in pairs)
        lost = sum(a == 'PASS' and b in ('FAIL','ERROR') for a,b in pairs)
        gain = f"{quantity(gained, 'new pass', 'new passes')} · {quantity(lost, 'regression', 'regressions')}"
    breakdown = []
    for group, name in GROUPS.items():
        states = [v for s, cases in score['cases'].items() if s.split('/')[-1] == group for v in cases.values()]
        missing = states.count('NOT_TESTED')
        note = f'<small>{missing} untested</small>' if missing else ''
        breakdown.append((name, f"{states.count('PASS')}/{len(states)}{note}"))
    def line(items):
        return '<dl>'+''.join(f'<div><dt>{k}</dt><dd>{v}</dd></div>' for k,v in items)+'</dl>'
    stats = [v if v != 'Unknown' else '<small>Unknown</small>' for v in stats]
    return f"""<article><header>{LABELS[key]}<span class="tag {status}">{label}</span></header>
<div class="score">{counts['PASS']}<span> / {total} passed</span></div>
<div class="meter"><i style="width:{100*counts['PASS']/total:.4f}%"></i></div>
<p>{counts['FAIL']} failed · {quantity(counts['ERROR'], 'error', 'errors')} · {counts['NOT_TESTED']} untested</p>
<div class="gain">{gain}</div>{line(breakdown)}{line(zip(('Elapsed','Prompt tokens','Output tokens'), stats))}</article>"""


def trace_panel(name, example, profiles):
    def values(answer, trace=None):
        cells = []
        for field, label in [('observed','Observed'),('expected','Required')]:
            kind = '' if trace is None else 'right' if trace[field] else 'wrong'
            cells.append(f'<span>{label}</span><code class="{kind}">{escape(answer[field])}</code>')
        return '<div class="trace">'+''.join(cells)+'</div>'
    lines = []
    for size in ('3b','7b'):
        task = profiles[size]['tasks'][name]
        state = STATES[task['state']]
        predicted = ''
        if 'diagnosis' in task:
            trace = task['trace']
            require(trace == assess_trace(example, task['diagnosis']), 'inconsistent trace')
            if trace['matches']:
                state = 'Both match'
            elif trace['observed']:
                state = 'Only observed matches'
            else:
                state = 'Only required matches' if trace['expected'] else 'Neither matches'
            if task['state'] != 'SUBMITTED':
                state = 'Rejected · '+state
            predicted = values(task['diagnosis'], trace)
        change = task.get('change', {}).get('kind', 'Unclassified').capitalize()
        missing='Public comparison inconclusive' if task['state']=='SUBMITTED' else 'Untested'
        outcome = task.get('progress', {}).get('outcome', missing).replace('_',' ').capitalize()
        reason = f"<p>{escape(task['reason'])}</p>" if task.get('reason') else ''
        time, prompt, output = usage([task])
        tokens = 'Unknown tokens' if prompt == 'Unknown' else f'{prompt} in / {output} out'
        lines.append(f"""<div class="prediction"><header>{size.upper()} · {escape(change)}<span class="tag">{state}</span></header>
{predicted}<p>{escape(outcome)} · {time} · {tokens}</p>{reason}</div>""")
    return f"""<section><h3>{TASKS[name]}</h3><code>{escape(example['call'])}</code>
<p>Measured baseline and required result</p>{values(example)}{''.join(lines)}</section>"""


def case_row(suite, case, scores, logs):
    states = [scores[k]['cases'][suite][case] for k in LABELS]
    old, left, right = states
    flags = dict(diff=left != right and 'NOT_TESTED' not in states, changed=len(set(states)-{'NOT_TESTED'}) > 1, bad=left != 'PASS' or right != 'PASS',
                 gained=old != 'PASS' and 'PASS' in states[1:],
                 lost=old == 'PASS' and any(s in ('FAIL','ERROR') for s in states[1:]),
                 untested='NOT_TESTED' in states)
    flags['pass'] = not flags['bad']
    attrs = ' '.join(f'data-{k}="{int(v)}"' for k,v in flags.items())
    title = case.rsplit('.',1)[-1].removeprefix('test_').replace('_',' ').capitalize()
    group = 'End to end · joined' if suite == 'integrated' else SUITES[suite]
    chips, notes = [], [case]
    for (key, label), state in zip(LABELS.items(), states):
        chips.append(f'<b class="{state}" aria-label="{label} {COLORS[state]}">{COLORS[state]}</b>')
        note = ('All assertions passed.' if state == 'PASS' else 'No complete result.' if state == 'NOT_TESTED'
                else diagnostic(logs[key][suite]['log'], case))
        notes.append(f'{label} · {COLORS[state]}\n{note}')
    details = escape('\n\n'.join(notes))
    return flags, f"""<details {attrs}><summary><span>{escape(title)}<small>{group}</small></span>
{''.join(chips)}</summary><pre>{details}</pre></details>"""


def validate_capture(folder, scores, logs):
    """Link a measured comparison to the original requests, without executing candidate code."""
    from tools.trace_trial import ORDER, decode, initial
    approval=read(folder/'approval.json')
    expected=read(ROOT/'evidence/progress/proposed-comparison.json')
    require(approval['scope_id']==expected['scope_id']==digest(approval['scope']) and
            approval['source']=='operator' and approval['reply'].strip().casefold() in
            ('yes',) and scores['reviewer']=='quality','wrong agreement or reviewer')
    profiles=scores['profiles']
    _,original,_=initial()
    raw={k:{} for k in profiles}
    calls={}
    for tag in ORDER:
        size,name=tag.split('-')
        entry,files=decode(folder,approval,tag)
        calls[tag]=entry
        raw[size].update(files)
        actual=profiles[size]['tasks'][name]
        if entry['state']=='SUBMITTED':
            step=actual.get('progress')
            if step is None:
                entry=dict(entry,next_action='ESCALATE',reason=actual.get('reason'))
            else:
                suite=name+'/public'
                before={f:original[f] for f in files}
                baseline=logs['solo'][suite]
                prior=dict(files=before,public=dict(baseline,source=digest(before)))
                after=dict(files=files,public=dict(logs[size][suite],source=digest(files)))
                recomputed=progress(prior,after,control=baseline)
                entry=dict(entry,progress=recomputed,next_action=choose(recomputed,remaining=0))
        require(digest(entry)==digest(actual),'task differs from inspected reply or public cases')
    require(all(digest(files)==profiles[size]['source'] for size,files in raw.items())
            and scores['handle']==digest(dict(scope_id=approval['scope_id'],calls=calls,files=raw)),
            'submissions differ from reviewed code')


def render(folder):
    saved=read(folder/'scores.json')
    profiles=saved['profiles']
    require(profiles.keys() == {'3b','7b'} and all(p['tasks'].keys()==TASKS.keys() for p in profiles.values()),
            'missing or unexpected profiles or assignments')
    run = ROOT/'evidence/sensor/run'
    solo = read(run/'scores/summary.json')['solo']
    frozen = read(ROOT/'evidence/repair/baseline-inventory.json')
    scope = read(ROOT/'evidence/progress/proposed-comparison.json')['scope']
    require(solo['cases'] == frozen['baseline_cases'] and solo['source'] == frozen['source_digest']
            == scope['baseline'], 'different baseline')
    reference = read(run/'controls.json')['reference']['suites']
    scores = {'solo': solo, **profiles}
    logs = {'solo': read(run/'scores/logs.json')['solo'], **{k: read(folder/(k+'.suites.json')) for k in profiles}}
    for key in LABELS:
        verify(scores[key], logs[key], reference)
    validate_capture(folder,saved,logs)
    cards = ''.join(card(k, scores[k], solo['cases']) for k in LABELS)
    traces = ''.join(trace_panel(k, scope['public'][k]['example'], profiles) for k in TASKS)
    rows = [case_row(s, c, scores, logs) for s in SUITES for c in reference[s]['ids']]
    rows.sort(key=lambda row: (row[0]['diff'], row[0]['changed'], row[0]['bad']), reverse=True)
    totals = Counter(k for flags,_ in rows for k,v in flags.items() if v)
    common = len(rows)-totals['untested']
    comparison = (f"3B and 7B differ on {totals['diff']} of {common} jointly tested checks."
                  if common else "No checks were measured on both models.")
    if totals['untested']:
        comparison+=f" Missing at least one result on {totals['untested']} checks."
    options = ''.join(f'<option value="{k}">{text} ({totals[k]})</option>' for k,text in FILTERS.items())
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sensor repair · 3B vs 7B · AURA</title><style>{STYLE}{EXTRA}{CSS}</style></head>
<body><nav><strong>AURA</strong><span>Local Ollama</span><a href="#checks">Compare checks ↓</a></nav>
<main><h1>Sensor repair · 3B vs 7B</h1>
<p>Qwen2.5-Coder 3B and 7B each had a budget of one attempt per module, with up to 1,024 output tokens and 12 minutes per call. Each prompt included the original code and public tests for one module.</p>
<div class="cards">{cards}</div>
<p>New passes and regressions compare tested cases with the solo baseline. Elapsed time sums model requests. The original 3B call covered both modules.</p>
<h2>Public predictions</h2>
<p>Each model was asked to predict what the original code returned and what the test required. The change label compares each proposed module’s syntax with the original.</p>
<div class="traces">{traces}</div>
<h2 id="checks">Case comparison</h2>
<p>{comparison} Open a row for the recorded details.</p>
<div class="tools"><input type="search" aria-label="Search checks" placeholder="Search checks…">
<select aria-label="Filter results"><option value="all">All checks</option>{options}</select>
<span id="count" role="status">{len(rows)} / {len(rows)}</span></div>
<div class="list"><div class="columns">Check<span>Solo</span><span>3B</span><span>7B</span></div>
{''.join(markup for _,markup in rows)}</div>
<footer>Each row counts one test method. Joined checks exercise both modules together. One paired trial cannot establish which model usually performs better.</footer></main>
<script>{SCRIPT}</script></body></html>"""


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    page = render(args.folder)
    with args.output.open('x', encoding='utf-8') as output:
        output.write(page)
