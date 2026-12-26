"""Generate an offline explorer from freshly timed trusted assignment tests."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True  # Keep the evidence inventory unchanged.

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from aura.audit import audit

# A separate interpreter per suite keeps test discovery and imports independent.
# Do not use this measurement runner with unreviewed sources.
RUN = '''
import json,sys,time,unittest
sys.path.insert(0,sys.argv[1])
suite=unittest.defaultTestLoader.discover(sys.argv[2],pattern=sys.argv[3])
rows=[]
class Timed(unittest.TestResult):
    def startTest(self,case):
        self.t=time.perf_counter_ns()
        super().startTest(case)
    def record(self,case,status,message):
        rows.append(dict(key=case.id(),status=status,detail=message,
                         ms=round((time.perf_counter_ns()-self.t)/1e6)))
    def addSuccess(self,case):
        self.record(case,'PASS','All assertions passed.')
    def addFailure(self,case,err):
        self.record(case,'FAIL',str(err[1])[:400] or 'Assertion failed.')
    def addError(self,case,err):
        self.record(case,'ERROR',err[0].__name__+' · '+str(err[1])[:400])
result=Timed()
suite.run(result)
if result.testsRun!=len(rows) or result.skipped:
    raise ValueError('incomplete timed run')
print(json.dumps(rows))
'''


def timed(project_name, evidence_name, label):
    root=ROOT/'examples'/project_name
    records=ROOT/'evidence'/evidence_name
    audit(root,records)
    saved=json.loads((records/'evidence.json').read_text())
    for stage,source in [('Verified',records/'candidate'), ('Baseline',root/'base')]:
        for suite, checks in saved['integration']['suites'].items():
            if suite=='integrated':
                kind, filename='private', 'test_integrated.py'
            else:
                task,kind=suite.split('/')
                filename,=saved['plan']['jobs'][task][kind]
            result=subprocess.run([sys.executable,'-I','-B','-c',RUN,source,root/kind,filename],
                                  check=True,timeout=30,text=True,capture_output=True)
            rows=json.loads(result.stdout)
            if sorted(r['key'] for r in rows)!=checks['ids']:
                raise ValueError('test identity changed for '+suite)
            for case in rows:
                if stage=='Verified' and case['status']!='PASS':
                    raise ValueError('verified code no longer passes')
                name=case.pop('key')
                short=name.split('.')[-1].removeprefix('test_').replace('_',' ').capitalize()
                tag=suite.split('/')[0].capitalize()
                detail=f"{stage} · {suite} · {name}\n{case['detail']}"
                yield dict(name=short, suite=f'{label} · {stage}',detail=detail,
                           tag=tag,stage=stage,ms=case['ms'],status=case['status'])


def collect():
    cases=[*timed('lab','lab','Web & math'),*timed('capture_recovery','capture_revalidated','Audio')]
    cases.sort(key=lambda r:(r['stage']!='Baseline',r['status']=='PASS',r['status']!='ERROR'))
    for i,row in enumerate(cases,1):
        row['id']=f"{row.pop('tag').upper()[:3]}-{i:03}"
        row.pop('stage')
    for i,name in enumerate(['Real Ollama inference','Hosted API inference','Physical audio device','Native macOS installation'],1):
        cases.append(dict(id=f'ENV-{i:03}',suite='Environment',name=name,status='NOT_TESTED',
                          ms=None,detail='No run was recorded for this environment. Excluded from verified checks.'))
    return cases


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--rerun-trusted-code',action='store_true',required=True)
    args=parser.parse_args()
    rows=collect()
    sys.path.insert(0,str(ROOT/'evidence/lab/candidate'))
    from evidence_page import render
    html=render(rows)
    args.folder.mkdir(parents=True,exist_ok=False)
    (args.folder/'cases.json').write_text(json.dumps(rows,indent=2)+'\n',encoding='utf-8')
    (args.folder/'AURA-Verification.html').write_text(html,encoding='utf-8')
    print(json.dumps(Counter(x['status'] for x in rows),indent=2))


if __name__=='__main__':
    main()
