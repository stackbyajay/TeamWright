"""One local four-task assignment. The default rehearsal never contacts a provider."""
from contextlib import contextmanager
from pathlib import Path
import hashlib
import json
import os
import time

from aura import (allocate, diagnosis65, dialogue, evaluation57, knowledge, manager,
                  mission57, onboarding, providers, routing, worker, workforce)
from aura.engineering import digest, require
from aura.queue import Queue
from aura.audit import audit
from tools import local_recovery65 as queue_demo, workflow64 as local

JOB = 'clip-periods-01'
MEMBER = 'engineer'
MODULES = dict(a='first_clip', b='periods', c='diagnosis', d='clip_positions')
CONFIG = dict(kind='ollama', model='qwen2.5-coder:7b',
              endpoint='http://127.0.0.1:11555/api/chat', max_tokens=512, timeout=300)
FIXTURE = dict(kind='custom', model='clip-rehearsal', adapter='tools.clip65:offline',
               max_tokens=512, timeout=300)
MAIN = [[2,-8,0,1,2,9,0,0,0,-7],3,7]
PROBE = [[-6,1,0,0,0,3,-6],4,6]
BROKEN = """def clip_positions(samples, width, limit):
    out = []
    for i, block in enumerate(periods(samples, width)):
        local = first_clip(block, limit)
        out.append(-1 if local < 0 else i + local)
    return out
"""
REFERENCE = {
    'first_clip': """def first_clip(block, limit):
    for i, value in enumerate(block):
        if abs(value) >= limit:
            return i
    return -1
""",
    'periods': """def periods(samples, width):
    return [samples[i:i+width] for i in range(0, len(samples), width)]
""",
    'clip_positions': BROKEN.replace('else i + local', 'else i * width + local'),
}
GOLD = dict(cause='B', block=1, local=2, expected=5, probe=6)
PARTS = [
    dict(name='first_clip', skill='threshold', needs=[],
         spec='first_clip(block, limit): return the first zero-based index whose absolute sample '
              'value is at least the positive limit. Return -1 for no clip, including an empty list.'),
    dict(name='periods', skill='split', needs=[],
         spec='periods(samples, width): split the integer list into consecutive lists of positive '
              'width, keeping a final partial period. Empty input returns [].'),
    dict(name='clip_positions', skill='integration', needs=['first_clip','periods'],
         spec='clip_positions(samples, width, limit): return a list with the first clipped absolute '
              'sample index per period, or -1 for each clean period. Call periods(samples, width) '
              'once even on empty input. Call first_clip(block, limit) once on each period in order. '
              'Use both results. Keep helpers unchanged. They are supplied as globals.'),
]
CASE = dict(title='Locate clipped samples in a PCM recording',level='medium',parts=PARTS,
            public_checks=dict(
                first_clip=[[[[2,-8,0],7],1]],
                periods=[[[[7,1,5,9],3],[[7,1,5],[9]]]],
                clip_positions=[[MAIN,[1,5,-1,9]]]),
            checks=dict(
                first_clip=[[[[],1],-1],[[[1,2,3],4],-1],[[[-5,9],5],0],
                            [[[0,0,7,8],7],2],[[[2,-10,20],6],1]],
                periods=[[[[],2],[]],[[[6],4],[[6]]],[[[3,-1,7,9],2],[[3,-1],[7,9]]],
                         [[[1,2,3],1],[[1],[2],[3]]],[[[1,0,-2,3,7],2],[[1,0],[-2,3],[7]]]],
                clip_positions=[[[[],3,5],[]],[[[2,-9],5,8],[1]],
                                [[[1,1,4,-3,5],2,4],[-1,2,4]],
                                [[[0,1,0,2,3,-9,0],3,9],[-1,5,-1]],
                                [[[-3,4,2,0],1,3],[0,1,-1,-1]]]))
RULE='Keep clean periods in the output. Use the integer -1 for each clean period.'
EXAM='Which integer represents a clean period? Reply with just the integer as a string.'
GUIDE='Write only the specified plain Python function. No imports, annotations, tests or extra definitions.'


def diagnosis_brief():
    return ('Diagnose this failed consumer using the verified helpers. All positions are zero-based.\n'
            + BROKEN + '\nMain input (samples, width, limit) = ' + repr(tuple(MAIN))
            + '\nObserved [1, 3, -1, 3]. Required [1, 5, -1, 9].'
            '\nMeasured period starts [0, 3, 6, 9]. Measured first_clip results [1, 2, -1, 0].'
            '\nChoose the cause: A drops the short tail, B uses the period number as its sample '
            'offset, C compares signed values, D ignores equality.'
            '\nSecond input = ' + repr(tuple(PROBE)) +
            '\nReturn one line of data in diagnosis.py. Start the line exactly with DIAGNOSIS = '
            'then a JSON object with only the five keys below, double quoted. No extra lines or code.'
            '\ncause: the correct letter A to D. block: number of first wrong period in main. '
            'local: first_clip index in that period. expected: required recording index there. '
            'probe: correct absolute sample index of the first clip in the FINAL period of the '
            'second input. Use integers for all four numbers.')


def suite(name, stage):
    code = 'import unittest\nimport '+name+' as subject\n'
    if name == 'clip_positions':
        if stage == 'integrated':
            header = json.dumps(dict(CASE,diagnosis=digest(GOLD)),separators=(',',':'))
            code = mission57.MARKER + header + '\n' + code
            code += 'from first_clip import first_clip\nfrom periods import periods\n'
        else:
            code += ('def first_clip(block,limit): return next((i for i,v in enumerate(block) if abs(v)>=limit), -1)\n'
                     'def periods(samples,width): return [samples[i:i+width] for i in range(0,len(samples),width)]\n')
        code += 'subject.first_clip = first_clip\nsubject.periods = periods\n'
    code += 'class Contract(unittest.TestCase):\n'
    for i,(args,want) in enumerate(CASE['public_checks' if stage=='public' else 'checks'][name]):
        code += (f'    def test_{i}(self):\n        got = subject.{name}(*{args!r})\n'
                 f'        self.assertEqual(repr(got), repr({want!r}))\n')
    return code


def make_project(project, store):
    for sub in ('base','public','private'):
        (project/sub).mkdir(parents=True)
    contracts = []
    for part in PARTS:
        name, detail = part['name'], part['spec']
        repair = name=='clip_positions'
        reads = dict(first_clip=['block','limit'], periods=['samples','width'],
                     clip_positions=['samples','width','limit','first_clip','periods','diagnosis'])[name]
        contracts.append(dict(module=name,produces=name,reads=reads,check=detail,risk='standard'))
        initial = BROKEN if repair else 'def '+detail.split(':')[0]+':\n    return None\n'
        (project/'base'/(name+'.py')).write_text(initial)
        (project/('brief_'+name+'.md')).write_text(detail+'\n'+GUIDE)
        for stage in ('public','private'):
            (project/stage/('test_'+name+'.py')).write_text(suite(name,stage))
    contracts.append(dict(module='diagnosis',produces='diagnosis',reads=['first_clip','periods'],
                          check='Diagnose the first incorrect period and predict a second input.',risk='standard'))
    (project/'base/diagnosis.py').write_text('DIAGNOSIS = {}\n')
    (project/'brief_diagnosis.md').write_text(diagnosis_brief())
    (project/'public/test_diagnosis.py').write_text(queue_demo.SUITE)
    (project/'private/test_diagnosis.py').write_text(queue_demo.SUITE +
        "        from hashlib import sha256\n"
        "        raw = json.dumps(d,sort_keys=True,separators=(',',':')).encode()\n"
        f"        self.assertEqual(sha256(raw).hexdigest(), {digest(GOLD)!r})\n")
    (project/'private/test_integrated.py').write_text(suite('clip_positions','integrated'))
    spec = dict(goal=CASE['title'],outcome='Identify each period’s first absolute clipping position.',
                inputs=['samples','block','width','limit'],contracts=contracts,questions={},
                constraints=['One module per task. Preserve input samples. Use zero-based positions.'],
                limits=dict(workers=1,tokens_per_call=512,total_output_tokens=2048,seconds_per_call=300),
                routing=dict(needs={v:['python'] for v in MODULES.values()}))
    with workforce.connection(store) as db:
        spec = allocate.prepare(db,JOB,spec)
    spec['management']['verified_source']=True
    local._save(project/'design.json',spec)


def offline(packet,profile):
    require(profile['model']==FIXTURE['model'] and profile['kind']=='custom','offline only')
    if packet['ticket']=='planning-only':
        return dict(ticket=packet['ticket'],files={'plan.json':'{"answers":["-1"]}'})
    filename, = packet['files']
    folder = Path(os.environ['AURA_WORKFORCE']).parent
    local._save(folder/('seen-'+filename+'.json'),packet)
    text = (diagnosis65.PREFIX+json.dumps(GOLD) if filename=='diagnosis.py'
            else REFERENCE[filename[:-3]])
    return dict(ticket=packet['ticket'],files={filename:text})


def permit(home):
    """Scope fingerprint for a trusted operator. It does not grant permission."""
    return digest(dict(home=str(Path(home).resolve()), job=JOB, route=CONFIG, case=CASE,
                       broken=BROKEN, diagnosis=diagnosis_brief(), commitment=digest(GOLD),
                       stages=['onboard', *MODULES], onboarding_seconds=120,
                       source=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()))


def _route(home):
    lock = dialogue.read(home/'lock.json')
    require(type(lock['live']) is bool and lock['permit']==permit(home), 'changed scope or directory')
    config = CONFIG if lock['live'] else FIXTURE
    require(lock['profile']==digest(config), 'changed provider')
    allocate.check_transport(config)
    return config


@contextmanager
def _capture(home, stage):
    """Dedicated single-thread process only. Journal each request before sending."""
    prior = providers._request

    def invoke(url, profile, key, body):
        require(_route(home) is CONFIG and stage in ('onboard', *MODULES), 'no provider allowance')
        seconds = 120 if stage=='onboard' else 300
        require(profile==dict(CONFIG,timeout=seconds) and key is None and
                url==providers._settings(profile) and
                url.geturl()=='http://127.0.0.1:11555/api/chat', 'unexpected transport')
        data = providers._decode(body)
        require(data['model']=='qwen2.5-coder:7b' and data['stream'] is False and
                data['options']==dict(temperature=0,num_predict=512), 'unexpected request')
        record = home/'calls'/stage
        local._save(record.with_suffix('.start'),dict(request=data, seconds=seconds,
                                                     started_ns=time.time_ns()))
        start = time.monotonic()
        meter = dict(status='INCOMPLETE', output_tokens=None, prompt_tokens=None)
        try:
            raw = prior(url, profile, key, body)
            with record.with_suffix('.reply').open('xb') as stream:
                stream.write(raw)
            reply = providers._decode(raw)
            count, prompt = reply.get('eval_count'), reply.get('prompt_eval_count')
            meter.update(output_tokens=count,prompt_tokens=prompt,reason=reply.get('done_reason'))
            require(reply.get('model')==CONFIG['model'] and reply.get('done') is True
                    and not any(k in reply for k in ('remote_host','remote_model','error')),
                    'unconfirmed local completion')
            if type(count) is not int or type(prompt) is not int or min(count,prompt)<=0:
                meter.update(status='UNMETERED')
            elif count>512:
                meter.update(status='OVER_LIMIT')
            elif reply.get('done_reason')=='length':
                meter.update(status='LIMIT_REACHED')
            elif reply.get('done_reason')=='stop':
                meter.update(status='OK',at_token_ceiling=(count==512))
            if time.monotonic()-start >= seconds:
                meter.update(status='TIMEOUT')
            require(meter['status']=='OK', 'unusable reply: '+meter['status'])
            return raw
        except (TimeoutError,providers.ProviderTimeout):
            meter.update(status='TIMEOUT')
            raise
        finally:
            meter.update(elapsed_seconds=round(time.monotonic()-start,3))
            local._save(record.with_suffix('.meter'),meter)
            if meter['status']=='OK':
                local._save(home/('record-'+stage+'.json'),_fingerprints(record))

    providers._request = invoke
    try:
        yield
    finally:
        providers._request = prior


def begin(home, *, live=False, approval=None):
    """Start once. An operator must obtain user consent before choosing live mode."""
    home = Path(home).resolve()
    scope = permit(home)
    require(type(live) is bool and (approval==scope if live else approval is None),
            'assignment approval missing or for a different scope')
    config = CONFIG if live else FIXTURE
    home.mkdir(parents=True,exist_ok=False)
    (home/'calls').mkdir()
    local._save(home/'lock.json',dict(live=live,permit=scope,profile=digest(config)))
    with local._local(home) as store:
        workforce.create(store)
        with workforce.connection(store,write=True) as db:
            workforce.enrol(db,JOB,MEMBER,routing.describe(_route(home),['python']))
            fact = knowledge.propose(db,JOB,'policy','decision',RULE,author='lead',
                                     source='contract',visibility='public')
            knowledge.review(db,fact['id'],'quality')
            onboarding.exam(db,JOB,[dict(question=EXAM,answer='-1')],author='trainer',reviewer='quality')
        with _capture(home,'onboard'):
            receipt = onboarding.check(store,JOB,MEMBER,config,approved=True)
        local._save(home/'induction.json',receipt)
        require(receipt['status']=='PASS' and receipt['identity']['mode']==('PROVIDER' if live else 'FIXTURE'),
                'admission failed')
        make_project(home/'project',store)
        root = home/'run'
        require(dialogue.begin(root,home/'project')['status']=='AWAITING_CONFIRMATION','invalid scope')
        dialogue.respond(root,'yes',fixture=not live)
        return receipt


def propose(home,task):
    """Reserve one task and persist the worker's output without executing it."""
    home = Path(home).resolve()
    config = _route(home)
    require(task in MODULES,'unknown task')
    root = home/'run'
    with local._local(home):
        manager.dispatch(root,only=task)
        q = Queue(root/'run.db')
        path = root/'proposals'/(task+'-1.json')
        with _capture(home,task):
            receipt = worker.generate(q,q.snapshot(),task,config,path,profile=MEMBER)
        proposal = dialogue.read(path)
        require(receipt['candidate']==digest(proposal['files']) and
                set(proposal['files'])=={MODULES[task]+'.py'}, 'wrong proposal')
        if config is FIXTURE:
            seen = dialogue.read(home/('seen-'+MODULES[task]+'.py.json'))
            require(digest(seen)==receipt.get('guided_packet',receipt['packet']), 'changed packet')
            require(digest(GOLD) not in json.dumps(seen),'private commitment disclosed')
        return proposal


def inspect_step(home,task,expected):
    """Submit only the exact source digest approved after external inspection."""
    home = Path(home).resolve()
    _route(home)
    require(task in MODULES,'unknown task')
    root = home/'run'
    with local._local(home):
        q = Queue(root/'run.db')
        proposal = dialogue.read(root/'proposals'/(task+'-1.json'))
        receipt = dialogue.read(root/'receipts'/(task+'-1.json'))
        require(expected==digest(proposal['files'])==receipt['candidate'] and
                set(proposal['files'])=={MODULES[task]+'.py'} and
                proposal['ticket']==receipt['ticket'], 'proposal differs from inspected submission')
        if task=='c':
            diagnosis65.parse(proposal['files']['diagnosis.py'])
        handle = q.submit(task,proposal,worker='provider-'+task)
        review = q.check(task,'quality',handle)
        local._save(home/('review-'+task+'.json'),review)
        return review


def _fingerprints(record):
    return {kind:hashlib.sha256(record.with_suffix('.'+kind).read_bytes()).hexdigest()
            for kind in ('start','reply','meter')}


def _verify_journal(home,state):
    """Compare local evidence with the queue before integration. No requests."""
    from aura.coaching import guide, guided

    stages = ['onboard',*MODULES]
    calls = home/'calls'
    expected = {s+'.'+k for s in stages for k in ('start','reply','meter')}
    require({f.name for f in calls.iterdir()}==expected and not any(f.is_symlink() for f in calls.iterdir()),
            'incomplete or extra call records')
    total = 0
    for stage in stages:
        record = calls/stage
        require(_fingerprints(record)==dialogue.read(home/('record-'+stage+'.json')),
                'changed call evidence')
        started = dialogue.read(record.with_suffix('.start'))
        meter = dialogue.read(record.with_suffix('.meter'))
        reply = providers._decode(record.with_suffix('.reply').read_bytes())
        seconds = 120 if stage=='onboard' else 300
        require(started['seconds']==seconds and meter['status']=='OK' and
                0<=meter['elapsed_seconds']<=seconds and
                reply['done'] is True and reply['done_reason']=='stop' and
                providers._reported_model(reply,CONFIG,None)==CONFIG['model'] and
                0<meter['output_tokens']==reply['eval_count']<=512 and
                0<meter['prompt_tokens']==reply['prompt_eval_count'], 'unverified completion')
        total += meter['output_tokens']
        answer = providers.decode_object(providers._content(reply,'ollama'),providers._decode)
        if stage=='onboard':
            prompt = json.dumps(dict(knowledge=[RULE],questions=[EXAM]))
            request = providers._chat_payload(CONFIG,onboarding._INSTRUCTIONS,prompt,'json')
            require(set(answer)=={'answers'} and len(answer['answers'])==1 and
                    onboarding._normal(answer['answers'][0])=='-1','different onboarding answer')
        else:
            path = stage+'-1.json'
            root = home/'run'
            sent = dialogue.read(root/'outbox'/path)
            advice = guide(state.get('coaching',{}).get(stage,{}))
            request = providers._payload(providers._packet(guided(sent,advice)),CONFIG)
            receipt = dialogue.read(root/'receipts'/path)
            require(receipt['candidate']==digest(answer) and
                    state['tasks'][stage]['proposal']['files']==answer and
                    receipt['input_tokens']==meter['prompt_tokens'] and
                    receipt['output_tokens']==meter['output_tokens'], 'reply and candidate differ')
        require(providers._decode(request)==started['request'],'changed request body')
    return total


def finish(home):
    """A failed or unfinished task cannot receive an integration pass."""
    home = Path(home).resolve()
    config = _route(home)
    root = home/'run'
    with local._local(home):
        q = Queue(root/'run.db')
        state = q.snapshot()
        tasks = {k:v['state'] for k,v in state['tasks'].items()}
        result = dict(mode='OFFLINE' if config is FIXTURE else 'PROVIDER',tasks=tasks,
                      requests=len(list((home/'calls').glob('*.start'))),integrated=False)
        if state['state']=='OPEN' and set(tasks)==set(MODULES) and set(tasks.values())=={'VERIFIED'}:
            if config is CONFIG:
                result['output_tokens'] = _verify_journal(home,state)
            else:
                require(not any((home/'calls').iterdir()),'unexpected fixture traffic')
            joined = q.join('quality')
            result.update(join=joined['status'])
            if joined['status']=='PASS':
                manager.export(root)
                check = audit(home/'project',root,rerun=True)
                evaluated = joined['evaluation57']
                result.update(passed=evaluated['passed'],total=evaluated['total'],
                              dependencies=evaluated['period_usage'],methods=check['test_methods'],
                              audit=check['rerun'],consistency=check['consistency'])
                result['integrated'] = check['consistency']==check['rerun']=='PASS'
        result['state'] = q.snapshot()['state']
        return result


def rehearse(home):
    begin(home)
    for task,name in MODULES.items():
        proposal = propose(home,task)
        known = diagnosis65.PREFIX+json.dumps(GOLD) if task=='c' else REFERENCE[name]
        require(proposal['files']=={name+'.py':known},'uninspected code')
        require(inspect_step(home,task,digest(proposal['files']))['status']=='PASS','reference failed')
    return finish(home)


if __name__=='__main__':
    from tempfile import TemporaryDirectory
    with TemporaryDirectory() as tmp:
        print(json.dumps(rehearse(Path(tmp)/'rehearsal'),sort_keys=True,indent=2))
