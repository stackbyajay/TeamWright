"""Build the offline field telemetry staffing explorer from the current plan."""
import argparse
from html import escape
from pathlib import Path
from string import Template
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from aura.design import preview
from aura.dialogue import read
from aura.engineering import require
from aura.estimate import estimate


PROJECT = ROOT / 'examples' / 'fieldlog'
MODULES = {'a': ('field_samples.py', 'Parse readings'),
           'b': ('field_windows.py', 'Merge windows'),
           'c': ('field_summary.py', 'Summarise readings')}


def preview_project(project):
    draft = preview(read(project / 'design.json'))
    return draft['mission'], draft['forecast']


def plans():
    """Keep only public scheduling fields. Never serialize a queue or fixtures."""
    _, report = preview_project(PROJECT)
    rec = report['recommendation']
    require(report['status'] == 'AWAITING_CONFIRMATION' and not rec['blockers']
            and not report['questions'], 'resolve the field telemetry design first')
    work = report['work']
    require(list(work) == list(MODULES)
            and all(work[k]['files'] == [m[0]] and work[k]['reviewer'] == 'quality'
                    for k, m in MODULES.items())
            and [row['needs'] for row in work.values()] == [[], [], ['a', 'b']]
            and report['staffing']['verifiers'] == 1 and report['staffing']['managers'] == 3
            and report['staffing']['reviewers'] == len(report['review_plan']['reviewers']) == 2
            and report['review_plan']['verifier'] == 'quality'
            and report['review_plan']['status'] == 'PLANNED'
            and len(rec['coordination_seats']) == 1, 'unexpected telemetry team')
    require([row['cap'] for row in rec['options']] == [1, 2, 3]
            and rec['selected'] == rec['options'][1] and rec['deadline_minutes'] is None,
            'unexpected staffing alternatives')
    # A cap is an upper bound during intake. Run the same scheduler explicitly
    # at each fixed size so the three-slot comparison actually uses three slots.
    low, high = report['low'], report['high']
    review = [row['schedule']['a']['verified'] - row['schedule']['a']['review']
              for row in (low, high)]
    join = [row['elapsed_minutes'] - row['integration_start'] for row in (low, high)]
    effort = {k: row['build_minutes'] for k, row in work.items()}
    variants = {}
    for row in rec['options']:
        cap = row['cap']
        scenario = estimate(work, cap, effort, review, join)
        for key in ('low', 'high'):
            require(scenario[key]['elapsed_minutes'] == row[key], 'plan duration changed')
            if cap == rec['selected']['cap']:
                require(scenario[key] == report[key], 'selected schedule changed')
        variants[cap] = {key:scenario[key] for key in ('low', 'high')}
    require(all(variants[2][key] == variants[3][key] for key in ('low', 'high')),
            'revisit third-slot explanation')
    compute = rec['compute']
    return dict(goal=report['goal'], reason=rec['reason'], estimates=rec['estimates'],
                escalation=rec['escalation'], scenarios=variants,
                compute={k:compute[k] for k in ('calls','tokens_per_call','seconds_per_call','output_ceiling')})


def segment(kind, begin, end, total):
    if begin == end:
        return ''
    require(0 <= begin < end <= total, 'invalid schedule interval')
    return (f'<span class="part {kind}" style="left:{100*begin/total:.5f}%;'
            f'width:{100*(end-begin)/total:.5f}%"></span>')


def lane(code, title, pieces, maximum):
    parts = ''.join(segment(kind, start, end, maximum) for kind, _, start, end in pieces)
    labels = ' · '.join(f'{text} {start}–{end}' for _, text, start, end in pieces if start != end)
    return (f'<li><div class="name"><b>{code}</b>{title}</div>'
            f'<div aria-hidden="true" class="track">{parts}</div>'
            f'<div class="times">{labels}</div></li>')


def chart(variants, cap, case):
    row = variants[cap][case]
    end = row['elapsed_minutes']
    maximum = max(item[case]['elapsed_minutes'] for item in variants.values())
    ticks = ''.join(f'<span>{maximum*i/4:g}</span>' for i in range(5))
    rows = []
    for k, (_, title) in MODULES.items():
        task = row['schedule'][k]
        start, submit, review, verified = (task[v] for v in ('start','submit','review','verified'))
        pieces = [('wait', 'Wait for A and B' if k == 'c' else 'Wait for slot', 0, start),
                  ('build','Build',start,submit), ('wait','Queue',submit,review),
                  ('verify','Review',review,verified)]
        rows.append(lane(k.upper(), title, pieces, maximum))
    rows.append(lane('∑', 'Integration', [('join','Combined check',row['integration_start'],end)], maximum))
    peak = row['peak_builders']
    return f'''<section class="chart slots-{cap} {case}" aria-label="{cap} worker slots, {case} estimate">
<div class="axis" aria-hidden="true"><span>Minutes</span><div>{ticks}</div></div>
<ol>{''.join(rows)}</ol>
<div class="metrics"><div><b>{end} min</b>Elapsed time</div><div><b>{row['effort_minutes']} min</b>Total effort</div>
<div><b>{peak} of {cap}</b>Peak slots in use</div></div>
</section>'''


def render(data):
    template = Template(Path(__file__).with_suffix('.html').read_text(encoding='utf-8'))
    variants = data['scenarios']
    fields = {k:escape(data[k]) for k in ('goal','reason','estimates','escalation')}
    for cap, variant in variants.items():
        fields['range'+str(cap)] = f"{variant['low']['elapsed_minutes']}–{variant['high']['elapsed_minutes']}"
    for case in ('low','high'):
        fields[case+'diff'] = (variants[1][case]['elapsed_minutes']
                               - variants[2][case]['elapsed_minutes'])
    fields.update({k:format(v, ',d') for k,v in data['compute'].items()})
    fields['charts'] = '\n'.join(chart(variants, cap, case)
                                 for cap in variants for case in ('low','high'))
    return template.substitute(fields)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('output', type=Path)
    args = cli.parse_args()
    try:
        page = render(plans())
        args.output.write_text(page, encoding='utf-8')
    except (ValueError, OSError, KeyError, IndexError, TypeError) as exc:
        cli.error(str(exc))


if __name__ == '__main__':
    main()
