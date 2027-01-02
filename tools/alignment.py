"""Check release traceability. Evidence assessments are written by the reviewers."""
from pathlib import Path
import hashlib
import json
import sys
from aura.engineering import require,digest
from tools.trace66 import read
from tools import adoption

ROOT=Path(__file__).resolve().parents[1]
IDS={f'{group}{n}' for group in 'EOT' for n in range(1,11)}


def sections(lines,mapping):
    starts=[i for i,line in enumerate(lines,1) if line.startswith(b'#')]
    require(starts and starts[0]==1 and starts==[s['start'] for s in mapping],'unmapped heading')
    covered=set()
    for section,i,j in zip(mapping,starts,starts[1:]+[len(lines)+1],strict=True):
        sig=hashlib.sha256(b''.join(lines[i-1:j-1])).hexdigest()
        require(section['end']==j-1 and sig==section['sha256'] and
                lines[i-1].decode().strip()==section['heading'],'review changed architecture text')
        checks=set(section['checks'])
        require(checks and checks<=IDS,'unknown checkpoint')
        covered.update(checks)
    require(covered==IDS,'missing architecture link')


def ledger(data,labels):
    ratings=data['ratings']
    require(set(ratings)==set(labels)==IDS and data['labels']==labels,'checkpoint drift')
    require(all(type(n) is int and 0<=n<=4 for n in ratings.values()),'invalid score')
    points={key:sum(v for k,v in ratings.items() if k[0]==key) for key in 'EOT'}
    points['overall']=sum(points.values())
    require(digest(points)==digest(data['points']) and data['total']==points['overall']
            and data['max']==120,'wrong ledger total')
    for key,score in points.items():
        require(round(score*100/(120 if key=='overall' else 40),4)==data['percentages'][key],
                'wrong percentage')


def changes(old,new,review):
    require(new['version']==review['version'] and new['baseline']==old['version']==review['baseline']
            and new['version']!=old['version'],'wrong release')
    require({k:round(new['percentages'][k]-v,4) for k,v in old['percentages'].items()}==new['delta_pp'],
            'wrong delta')
    moves={key:new['ratings'][key]-old['ratings'][key] for key in sorted(IDS)}
    require(set(review['changes'])=={k for k,v in moves.items() if v},'undocumented score change')
    for k,r in review['changes'].items():
        require(r['delta']==moves[k] and r['why'].strip(),'unexplained move')
    return moves


def check_pages(mapping,review):
    numbers=list(range(1,9))
    require([p['page'] for p in mapping]==[p['page'] for p in review]==numbers,'missing or reordered page')
    for ref,entry in zip(mapping,review):
        require(entry['title']==ref['title'] and ref['checks'] and set(ref['checks'])<=IDS,'wrong mapping')
        require(entry['status'] in ('aligned','partial','deferred','deviated')
                and all(entry[k].strip() for k in ('finding','gap','evidence')),'empty review')
        require(entry['status']!='deviated' or entry.get('disposition','').strip(),'unresolved deviation')


def verify(home):
    spec=read(ROOT/'docs/architecture-map.json')
    review=read(home/'alignment/review.json')
    for filename,expected in spec['original'].items():
        require(hashlib.sha256((home/'alignment'/filename).read_bytes()).hexdigest()==expected,'changed design')
    pages=[p for p in (home/'alignment/pages.txt').read_text().split('\f') if p.strip()]
    require(len(pages)==8 and all(f'{n:02d} OF 08' in p for n,p in enumerate(pages,1)),'wrong design pages')
    lines=(ROOT/'ARCHITECTURE.md').read_bytes().splitlines(keepends=True)
    sections(lines,spec['sections'])
    check_pages(spec['pages'],review['pages'])
    before,after=[read(home/'evidence'/p) for p in ('architecture-base.json','architecture.json')]
    for data in (before,after):
        ledger(data,{k:v['label'] for k,v in spec['checks'].items()})
    moves=changes(before,after,review)
    refs={}
    for item in review['pages']+list(review['changes'].values()):
        name=item['evidence']
        p=(home/name).resolve()
        require(p.is_relative_to(home.resolve()) and p.is_file() and p.stat().st_size>0,'missing evidence')
        refs[name]=hashlib.sha256(p.read_bytes()).hexdigest()
    register=adoption.check()
    require(register['version']==after['version'].removesuffix('-dev'),'checklist and ledger disagree')
    register['sha256']=hashlib.sha256((ROOT/adoption.PATH).read_bytes()).hexdigest()
    return dict(adoption=register,version=after['version'],baseline=before['version'],lines=len(lines),sections=len(spec['sections']),
                checkpoint_deltas=moves,design_pages={x['page']:x['status'] for x in review['pages']},
                evidence=refs,review_sha256=digest(review),map_sha256=digest(spec))


if __name__=='__main__':
    print(json.dumps(verify(Path(sys.argv[1])),sort_keys=True,indent=2))
