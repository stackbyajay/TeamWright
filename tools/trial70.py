"""Local-only diagnostic creation trial on the TeamWright SQLite queue."""
import ast
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from aura import allocate, providers, tools70 as t, worker
from aura.engineering import digest, require
from aura.queue import Queue
from aura.trace66 import CONFIG
from tools.trace66 import read, write, sha, meter_for

ADMISSION = 'dcb870633b664950f76df5d7ffef632fbb05425f63f5842140f8d032b7aea071'
RULE = ("For nonnegative amount and positive capacity, count is the minimum number of "
        "equal-capacity groups needed to fit all units. Empty input needs zero. "
        "A partial last group counts. Amount is at most 9007199254740991 and capacity "
        "at most 2147483647. All inputs are integers.")
GRAMMAR = ("Only your named parameters, integer constants 0 or 1, parentheses, + - * // %, "
           "comparisons, and/or/not, or a conditional expression. Exact integer arithmetic. "
           "No calls, floats, imports, comments or markdown.")
ORDER = ['tool','network_target','network_rewrite','network_direct',
         'warehouse_rewrite','warehouse_target','warehouse_direct','printing']
CALLS = [x for x in ORDER if x!='printing' and not x.endswith('_direct')]


def project(name, args, expr, public, goal):
    return dict(function=name, params=args, source=f"def {name}({', '.join(args)}):\n    return {expr}\n",
                public=public, goal=goal, schema=t.SCHEMA)


def plan():
    projects = dict(
        network=project('packet_count',['byte_count','mtu'],'byte_count // mtu',
                        [[0,19],[1,19],[38,19],[44,19],[123,7]],
                        'Return the minimum number of packets carrying byte_count bytes, up to mtu bytes per packet.'),
        warehouse=project('cartons',['items','capacity'],'items // capacity + 1',
                          [[0,13],[2,13],[39,13],[42,13],[169,1]],
                          'Return the minimum number of cartons to hold items, each holding up to capacity items.'),
        printing=project('page_count',['records','page_size'],'records // page_size',
                         [[0,27],[27,27],[9,27],[88,27],[301,2]],
                         'Return the minimum number of pages needed for records, up to page_size per page.'))
    return dict(version='0.7.0', projects=projects, profile=CONFIG, order=ORDER, calls=CALLS,
                max_calls=len(CALLS), attempt_limit=1, registry_initial=[], independent=ADMISSION,
                criteria=dict(E9='2 to 3 only for successful queue join of independent live outputs',
                              T4='1 to 2 only for cross-project rule reuse and verified renamed donor',
                              other='hold all other ratings'),
                direct='shift failing results by a common unit inferred from diagnostic observations',
                transfer='printing from verified network_target only, identical normalized input expression')


def suite(module, fn, pairs, tool=False):
    lines = ['import unittest',f'from {module} import {fn}','class Checks(unittest.TestCase):']
    for i,(n,w) in enumerate(pairs):
        q,r=divmod(n,w)
        k=q+int(r>0)
        lines.append(f'    def test_row_{i}(self):')
        if tool:
            lines.extend([f'        self.assertIs({fn}({n}, {w}, {k}), True)',
                          f'        self.assertIs({fn}({n}, {w}, {max(0,k-1) if k else 1}), False)'])
        else:
            lines.extend([f'        self.assertIs(type({fn}({n}, {w})), int)',
                          f'        self.assertEqual({fn}({n}, {w}), {k})'])
    return '\n'.join(lines)+'\n'


def manifest(p):
    jobs={}
    integration=['import unittest','import tool']
    checks=[]
    for role in ORDER:
        tool=role=='tool'
        if tool:
            brief=RULE
            code='def validates(amount, capacity, count):\n    return False\n'
            public=[[0,3],[2,3],[3,3],[4,3]]
            fn='validates'
            needs=[]
        else:
            a=p['projects'][role.split('_')[0]]
            brief,code,fn,public=a['goal'],a['source'],a['function'],a['public']
            needs=['tool']+(['network_target'] if role=='printing' else [])
            integration.append('import '+role)
            for n,w in [[0,11],[22,11],[258,11],[t.LIMIT,19]]:
                checks.append(f'        self.assertIs(tool.validates({n},{w},{role}.{fn}({n},{w})), True)')
        hidden=[[0,1],[1,1],[513,17],[256,16],[t.LIMIT,1],[t.LIMIT,2**31-1]]
        jobs[role]=dict(files={role+'.py':code}, brief=brief, instructions=GRAMMAR, needs=needs,
                        public={'test_'+role+'.py':suite(role,fn,public,tool)},
                        private={'test_extra_'+role+'.py':suite(role,fn,hidden,tool)})
    integration+=['class Joint(unittest.TestCase):','    def test_joint(self):']+checks
    return dict(jobs=jobs,final={'test_joined.py':'\n'.join(integration)+'\n'})


def payload(role, packet, release):
    system='You are a Python engineer. Return exactly the requested JSON object with a single string field.'
    if role=='tool':
        key='expression'
        text=(packet['brief']+'\nWrite a single Python boolean expression in amount, capacity and count. '
              'It must be True exactly when the supplied count is correct, otherwise False. '
              'The proposed count is between 0 and 9007199254740992 inclusive. '
              'Include the comparison to count. Return the expression alone in the expression field.')
    else:
        text=(packet['brief']+'\n'+RULE+' Use the function parameter names. Return an int.\n'
              'Current source:\n'+next(iter(packet['files'].values()))+
              'Diagnostic rows [first argument, second argument, observed result, is correct]: '+
              str(release['rows'])+'\n')
        if role.endswith('_target'):
            key='expression'
            text+='Replace only the return value. Supply one Python expression in expression without the return keyword.'
        else:
            key='source'
            text+='Rewrite the entire function. Preserve the exact signature. Supply the full Python def with one return statement in source.'
    schema=dict(type='object',required=[key],properties={key:dict(type='string')},additionalProperties=False)
    return providers._chat_payload(CONFIG,system,text+'\n'+packet['instructions'],schema)


def gate(base, value, kind):
    index=base/'ADMISSION.sha256'
    require(sha(index)==ADMISSION,'unrecognized verifier')
    for row in index.read_text().splitlines():
        h,name=row.split()
        require(sha(base/name)==h, 'changed verifier')
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/'candidate.txt'
        path.write_bytes(value.encode('ascii'))
        result=subprocess.run([sys.executable,'-IBS',str(base/'verify.py'),'--'+kind,str(path)],
                              capture_output=True,check=False,timeout=25)
    require(result.returncode in (0,1) and result.stdout, 'verifier unavailable')
    record=providers._decode(result.stdout)
    require((result.returncode==0)==(record['status']=='PASS'), 'verifier result differs')
    return record

def create(path, value):
    with path.open('xb') as f:
        f.write(value.encode('ascii'))


def decode(role, raw):
    record=providers._decode(providers._content(raw,'ollama'))
    key='source' if role.endswith('_rewrite') else 'expression'
    require(type(record) is dict and set(record)=={key} and type(record[key]) is str,'bad response')
    return record[key]


def ask(home, role, packet, evidence, replay):
    require(role in CALLS, 'unexpected call')
    body=payload(role,packet,evidence)
    request=dict(role=role, plan=digest(plan()), profile=CONFIG, request=providers._decode(body),
                 handoff=digest(evidence) if evidence else None)
    folder=(replay or home)/role
    if not replay:
        allocate.check_transport(CONFIG)
        folder.mkdir()
        write(folder/'request.json',dict(request,ticket=packet['ticket'],started_ns=time.time_ns()))
        mark=dict(status='INCOMPLETE', request_sha256=sha(folder/'request.json'),reply_sha256=None)
        start=time.monotonic()
        try:
            with worker.deadline(300):
                data=providers._request(providers._settings(CONFIG),CONFIG,None,body)
            with (folder/'reply.json').open('xb') as f:
                f.write(data)
            mark['reply_sha256']=sha(folder/'reply.json')
            mark.update(meter_for(read(folder/'reply.json')))
        except (TimeoutError,providers.ProviderTimeout):
            mark['status']='TIMEOUT'
        except (OSError,ValueError,TypeError,AttributeError,RecursionError) as exc:
            mark.update(status='INCOMPLETE',error=type(exc).__name__)
        mark['elapsed_seconds']=round(time.monotonic()-start,4)
        if mark['elapsed_seconds']>=300:
            mark['status']='TIMEOUT'
        write(folder/'meter.json',mark)
    saved=read(folder/'request.json')
    require({k:v for k,v in saved.items() if k not in ('ticket','started_ns')}==request,'request changed')
    meter=read(folder/'meter.json')
    require(meter['request_sha256']==sha(folder/'request.json'),'request digest')
    if meter['status']!='OK':
        return None,meter['status']
    require(0<=meter['elapsed_seconds']<300 and meter['reply_sha256']==sha(folder/'reply.json'),'invalid meter')
    reply=read(folder/'reply.json')
    require(all(meter[k]==v for k,v in meter_for(reply).items()),'receipt changed')
    return decode(role,reply),meter['status']


def execute(home, base, transport):
    p=plan()
    queue=Queue(home/'run.db')
    queue.create(manifest(p),cap=1,attempt_limit=1)
    for d in ('proposed','accepted','checks','handoffs'):
        (home/d).mkdir()
    history={}
    initial=t.discover(t.SCHEMA,[],None)
    require(initial['action']=='CREATE','unexpected catalog')
    for role in ORDER:
        tasks=queue.snapshot()['tasks']
        if not all(tasks[k]['state']=='VERIFIED' for k in manifest(p)['jobs'][role]['needs']):
            history[role]=dict(outcome='DEPENDENCY_HOLD')
            continue
        builder='builder-'+role
        actor='worker-'+role
        packet=queue.claim(role,builder,seconds=900)
        ticket=packet['ticket']
        queue.pickup(role,builder,ticket,actor)
        rec=history[role]=dict(outcome='HELD')
        problem=None
        evidence=None
        failure='INVALID_PROPOSAL'
        try:
            if role!='tool':
                problem=p['projects'][role.split('_')[0]]
                require(packet['files']=={role+'.py':problem['source']} and
                        packet['brief']==problem['goal'], 'incorrect task')
                data=read(home/'catalog.json')
                stored=(home/'accepted/tool.txt').read_text()
                require(data['entry']['source']==stored and
                        tasks['tool']['proposal']['files']=={'tool.py':module(stored)},'disconnected catalog')
                decision=t.discover(problem['schema'],[data['entry']],lambda s:gate(base,s,'tool'))
                evidence=t.diagnose(problem,decision)
                if role=='printing':
                    donor=(home/'accepted/network_target.py').read_text()
                    require(tasks['network_target']['proposal']['files']=={'network_target.py':donor},'wrong donor')
                    evidence['donor']=t.fingerprint(donor)
                write(home/'handoffs'/(role+'.json'),evidence)
                rec['handoff']=digest(evidence)
            if role in CALLS:
                answer,status=transport(role,packet,evidence)
                rec['request']=status
                if status!='OK':
                    failure='TIMEOUT' if status=='TIMEOUT' else 'REQUEST_FAILED'
                    raise ValueError(status)
                value=t.render(problem,answer) if role.endswith('_target') else answer
            elif role=='printing':
                value=t.transfer(p['projects']['network'], problem, donor, lambda s:gate(base,s,'function'))
            else:
                value=t.direct(problem,decision,evidence)
            filename='tool.txt' if role=='tool' else role+'.py'
            create(home/'proposed'/filename,value)
            proof=gate(base,value,'tool' if role=='tool' else 'function')
            write(home/'checks'/(role+'.json'),proof)
            t.verify_gate(proof,value,problem)
            code=module(value) if role=='tool' else value
            require(code!=packet['files'][role+'.py'],'unchanged proposal')
        except (ValueError,TypeError,ArithmeticError,RecursionError,SyntaxError) as exc:
            queue.fail_build(role,builder,ticket,failure,worker=actor)
            rec['reason']=str(exc)[:120]
            print(role,rec,flush=True)
            continue
        handle=queue.submit(role,dict(ticket=ticket,files={role+'.py':code}),worker=actor)
        review=queue.check(role,'quality',handle)
        rec.update(outcome=review['status'], candidate=review['candidate'], baseline=review['baseline']['status'])
        if review['status']=='PASS':
            create(home/'accepted'/filename,value)
            if role=='tool':
                write(home/'catalog.json',dict(entry=dict(schema=t.SCHEMA,source=value,verification=digest(proof))))
        print(role,rec['outcome'],flush=True)
    if all(r['outcome']=='PASS' for r in history.values()):
        queue.join('integration')
    state=queue.snapshot()
    summary=dict(plan=digest(p),queue_plan=state['plan_id'],state=state['state'],results=history,
                 integration=state.get('integration',{}).get('status','NOT_TESTED'))
    write(home/'summary.json',summary)
    write(home/'events.json',dict(events=state['events']))
    return summary


def module(value):
    return 'def validates(amount, capacity, count):\n    return '+ast.unparse(t.expression(value,t.ARGS))+'\n'


def collect(home, *, approval):
    require(approval==digest(plan())==digest(read(home/'plan.json')), 'incorrect scope')
    write(home/'lock.json',dict(approval=approval,started_ns=time.time_ns()))
    summary=execute(home,home.parent/'validation/independent',
                    lambda r,p,h:ask(home,r,p,h,None))
    write(home/'closed.json',dict(summary=digest(summary), ended_ns=time.time_ns()))
    print(summary['state'])


def replay(home):
    require(digest(plan())==digest(read(home/'plan.json'))==read(home/'lock.json')['approval'],'wrong plan')
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        summary=execute(root,home.parent/'validation/independent',lambda r,p,h:ask(root,r,p,h,home))
        require(summary==read(home/'summary.json') and digest(summary)==read(home/'closed.json')['summary'],
                'judgment changed')
        for name in ['proposed','accepted','checks','handoffs']:
            def files(path):
                return {p.name:sha(p) for p in (path/name).iterdir()}
            require(files(root)==files(home),'artifact changed')
        if (root/'catalog.json').is_file():
            require(sha(root/'catalog.json')==sha(home/'catalog.json'),'catalog changed')
        print(summary['state'])


if __name__=='__main__':
    replay(Path(sys.argv[1]))
