"""Produce a self-contained, side-by-side report from the inspected pair."""
import argparse
import html
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from aura.dialogue import read
from aura.engineering import require
from tools.score_pair import inspect

LABELS={'solo':'Solo engineer','team':'Two specialists'}
SUITES={'counter/public':'Counter · public','gaps/public':'Gaps · public',
        'counter/private':'Counter · held out','gaps/private':'Gaps · held out',
        'integrated':'End to end'}
COLORS=dict(PASS='Pass',FAIL='Fail',ERROR='Error',NOT_TESTED='Untested')


def duration(seconds):
    mins,secs=divmod(round(seconds),60)
    return f'{mins}m {secs:02d}s'


def diagnostic(log,case):
    cls,method=case.rsplit('.',1)
    lines=log.splitlines()
    for i,line in enumerate(lines):
        if line.startswith(('FAIL: '+method+' (','ERROR: '+method+' (')) and cls in line:
            block=[]
            for text in lines[i+2:]:
                if text.startswith(('=======','-------')):
                    break
                block.append(text)
            if block:
                return '\n'.join(block[-9:])
    return 'See the recorded suite output for this case.'


def render(folder):
    _,arms=inspect(folder)
    scores=read(folder/'scores/summary.json')
    logs=read(folder/'scores/logs.json')
    reference=read(folder/'controls.json')['reference']['suites']
    cards=[]
    for arm,label in LABELS.items():
        s=scores[arm]
        require(all(s[k]==v for k,v in arms[arm][0].items()),'summary differs from model receipt')
        counts=s['counts']
        total=sum(counts.values())
        require(total==sum(r['ran'] for r in reference.values()), 'incomplete case summary')
        tokens=[f"{s[k]:,}" if s[k] is not None else 'Unknown' for k in ('prompt_tokens','generated_tokens')]
        cards.append(f"""<article><header>{label}<small>{len(s['calls'])} model call{'s' if arm=='team' else ''}</small></header>
        <div class="score">{counts['PASS']}<span> / {total} passed</span></div>
        <div class="meter"><i style="width:{100*counts['PASS']/total:.4f}%"></i></div>
        <p>{counts['FAIL']} failed · {counts['ERROR']} errors · {counts['NOT_TESTED']} untested</p>
        <dl><div><dt>Elapsed</dt><dd>{duration(s['wall_seconds'])}</dd></div>
        <div><dt>Prompt tokens</dt><dd>{tokens[0]}</dd></div>
        <div><dt>Output tokens</dt><dd>{tokens[1]}</dd></div></dl></article>""")
    rows=[]
    for suite,label in SUITES.items():
        for case in reference[suite]['ids']:
            states=[scores[a]['cases'][suite][case] for a in LABELS]
            title=case.rsplit('.',1)[-1].removeprefix('test_').replace('_',' ').capitalize()
            details=[case]
            for arm,st in zip(LABELS,states):
                info=logs[arm].get(suite,{})
                note='All assertions passed.' if st=='PASS' else (
                     'No complete test result.' if st=='NOT_TESTED' else diagnostic(info.get('log',''),case))
                details.append(LABELS[arm]+' · '+COLORS[st]+'\n'+note)
            chips=''.join(f'<b class="{s}">{COLORS[s]}</b>' for s in states)
            diff=int(states[0]!=states[1])
            bad=int(states!=['PASS','PASS'])
            detail=html.escape('\n\n'.join(details))
            rows.append((diff,bad,f"""<details data-diff="{diff}" data-bad="{bad}">
            <summary><span>{html.escape(title)}<small>{label}</small></span>{chips}</summary>
            <pre>{detail}</pre></details>"""))
    rows.sort(key=lambda r:(-r[0],-r[1]))
    return (TEMPLATE.replace('@@CARDS@@',''.join(cards)).replace('@@N@@',str(len(rows)))
            .replace('@@DIFF@@',str(sum(x[0] for x in rows)))
            .replace('@@ROWS@@',''.join(x[2] for x in rows)))


TEMPLATE="""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sensor repair · AURA</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#142c28;background:#f6f7f4;font:15px/1.48 system-ui,sans-serif;font-variant-numeric:tabular-nums}
main,nav{width:min(94%,990px);margin:auto}nav,header,.tools{display:flex;align-items:center;justify-content:space-between}
nav{height:66px;border-bottom:1px solid #d3dcd6;color:#34524c}strong{letter-spacing:.13em;color:#086b59}
h1,h2,p,dl,dd{margin:0}h1{font-size:clamp(27px,4.3vw,46px);letter-spacing:-.05em;line-height:1.1;margin:32px 0 12px}
p,small,dt{color:#52655f}small{display:block;font-size:13px;font-weight:400}
.cards{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin:24px 0 14px}
article,.list{background:white;border:1px solid #d8e1dc;border-radius:15px;overflow:hidden}
article{padding:22px}header{font-size:18px;font-weight:650}.score{font-size:41px;font-weight:680;letter-spacing:-.04em}
.score span{font-size:17px;font-weight:500;letter-spacing:0}.meter{background:#e0e5e0;height:8px;border-radius:8px;overflow:hidden;margin:2px 0 12px}
i{background:#11816c;height:100%;display:block}dl{margin-top:16px;border-top:1px solid #e0e6e2;padding-top:14px;display:flex;justify-content:space-between}
dt{font-size:13px}dd{font-size:19px;font-weight:600}.tools{margin-top:18px;gap:12px;flex-wrap:wrap}
h2{font-size:24px;letter-spacing:-.04em;margin-top:28px}input,select{background:white;border:1px solid #c6d5cf;font:inherit;color:inherit;min-width:0;border-radius:9px;padding:11px}
input{flex:1 1 160px}.list{margin:15px 0 20px}.columns,summary{display:grid;grid-template-columns:1fr 126px 126px;align-items:center;padding:13px 20px;gap:12px}
.columns{background:#e8eeea;font-size:13px;font-weight:650}.columns span{text-align:center}
details{border-top:1px solid #e4e9e6}summary{cursor:pointer;list-style:none;font-weight:550}
summary::-webkit-details-marker{display:none}summary:hover,details[open]{background:#f6faf8}
summary span{overflow-wrap:anywhere}b{justify-self:center;font-size:13px;border-radius:8px;padding:5px 12px}
.PASS{color:#066448;background:#def5e9}.FAIL{color:#a63223;background:#ffe8e5}.ERROR{color:#804700;background:#fff0cc}.NOT_TESTED{background:#e6e7eb}
pre{margin:0;padding:6px 20px 20px;white-space:pre-wrap;overflow-wrap:anywhere;font:13px/1.55 ui-monospace,monospace}
footer{margin:18px 0 44px;color:#516560}#count{min-width:65px;text-align:right}
@media(max-width:680px){.cards{grid-template-columns:1fr;gap:10px}article{padding:15px}.columns,summary{grid-template-columns:1fr 57px 57px;gap:6px;padding:12px 9px}
summary{font-size:14px}small,dt{font-size:12px}b{font-size:12px;padding:4px}input,select{width:100%}select{flex:1 1 140px}.tools{gap:7px}
header{font-size:16px}.score{font-size:34px}nav{font-size:12px}#count{min-width:50px}dd{font-size:17px}}
</style></head>
<body><nav><strong>AURA</strong><span>Local Ollama · 26 Dec 2026</span></nav>
<main><h1>Sensor repair comparison</h1>
<p>One engineer took both modules. Two specialists each took one. Both sides used Qwen2.5-Coder 3B with a limit of 2,048 output tokens and 10 minutes in total.</p>
<div class="cards">@@CARDS@@</div>
<p>The trial covered a wrapping 16-bit counter and missing sample ranges. The specialists ran sequentially on one CPU thread. Elapsed time includes model loading. Neither side received corrections.</p>
<h2>Where the answers differed</h2><p>The two sides had different outcomes on @@DIFF@@ of @@N@@ checks. Open a row for the recorded result.</p>
<div class="tools"><input type="search" aria-label="Search checks" placeholder="Search checks…"><select aria-label="Filter results">
<option value="all">All checks</option><option value="diff">Differences only</option><option value="bad">Any issue</option>
<option value="pass">Both passed</option></select><span id="count" role="status">@@N@@ / @@N@@</span></div>
<div class="list"><div class="columns">Check<span>Solo</span><span>Team</span></div>@@ROWS@@</div>
<footer>Each row counts one test method. Some methods cover multiple boundary cases or generated streams. One paired trial cannot establish which approach is usually better.</footer></main>
<script>
const rows=Array.from(document.querySelectorAll('details'));
const filter=document.querySelector('select'),search=document.querySelector('input');
function update(){
  let n=0;
  for(const row of rows){
    const mode=filter.value;
    const match=mode==='all'||(mode==='pass'?row.dataset.bad==='0':row.dataset[mode]==='1');
    row.hidden=!(match&&row.querySelector('summary').textContent.toLowerCase().includes(search.value.toLowerCase().trim()));
    if(!row.hidden)n++;
  }
  document.querySelector('#count').textContent=n+' / '+rows.length;
}
filter.addEventListener('change',update);search.addEventListener('input',update);
</script></body></html>"""


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    with args.output.open('x',encoding='utf-8') as output:
        output.write(render(args.folder))
