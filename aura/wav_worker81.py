"""Opt-in PCM16 experiment. One submitted proposal, at most two local requests.

The first draft may be corrected only on a measured public failure. A
transport, syntax, evaluator or private failure never earns another request.
"""
import json
import time
from pathlib import Path

from . import evaluation57, predict81, providers, trace82, investigate83
from .engineering import digest, require

MODULES = dict(a='channel_samples', b='rail_frames', c='diagnosis', d='scan_rails')
PROFILE = dict(kind='ollama', model='qwen2.5-coder:7b',
               endpoint='http://127.0.0.1:11555/api/chat', timeout=300, num_thread=4, max_tokens=512)
FIXTURE = dict(kind='custom', model='pcm-fixture81', adapter='tools.demo81:provide',
               timeout=300, max_tokens=512)
FAULTY = '''def scan_rails(samples, channels):
    result = []
    for channel in range(channels):
        signal = channel_samples(samples, channels, channel)
        frames = rail_frames(signal)
        result.append([i * channels + channel for i in frames])
    return result
'''
EXAMPLES = {
    'channel_samples': [[[[1,2,3,4,5,6],3,1],[2,5]]],
    'rail_frames': [[[[0,-32767,-32768,32767,8]],[2,3]]],
    'scan_rails': [[[predict81.SAMPLES,2],[[1],[0,2]]]]
}
PUBLIC = dict(parts=[dict(name=n,needs=[] if i<2 else list(EXAMPLES)[:2],spec=n)
                     for i,n in enumerate(EXAMPLES)],public_checks=EXAMPLES)
HELP = {
    'a': 'The public result must be [2,5]. These integers occupy positions 1 and 4. Derive the stride from the distance between them. It is independent of byte width.',
    'b': 'The public indices must be [2,3]. Test each signed endpoint independently. The negative endpoint is -32768, and -32767 is excluded.',
    'd': 'The required stereo rows are [[1],[0,2]]. Keep each verified detector result in its own channel and check both function calls.'
}
BRIEF = {
    'a': """A Python list contains already decoded integer samples. Each frame is a row of exactly channels integers. Return the selected column as a list, start at the zero-based channel and advance by one complete row. Support 1 to 32 channels. Use a single slice. No byte conversion.
Example: channel_samples([1,2,3,4,5,6], 3, 1) == [2,5].""",
    'b': """Return the positions of every sample equal to exactly -32768 or exactly 32767 in ascending order. Include both endpoints. -32767 must be excluded. Use a short list comprehension.
Example: rail_frames([0,-32767,-32768,32767,8]) == [2,3].""",
    'c': """Predict the output of the faulty function, not its repair. The input is stereo [0,32767,-32768,0,42,32767]. At channel 0 the scanner reports [2] instead of [1]. The helper results for channel 1 are frames [0,2]. Trace result.append for both channels. The second reported row is withheld.
Return six JSON fields:
prediction = the two lists actually returned by the faulty scan_rails
cause = the letter for the mechanism in the code: A skips first frame, B swaps channels, C converts frames to interleaved sample offsets, D wrong sample rate
block = zero-based channel of the first mismatch
local = first number actually reported on that channel
expected = correct frame at that position
probe = correct zero-based frame of the rail on channel 1 for a separate stereo input with frames [[0,1],[2,-32768]].""",
    'd': """Repair scan_rails(samples, channels). Return one list of zero-based frame numbers per channel, in channel order. Include empty lists. Call both supplied helpers directly for each channel. Prefer a short list comprehension. The host provides both helpers.
Example: scan_rails([0,32767,-32768,0,42,32767],2) == [[1],[0,2]]."""
}


def validate_design(spec, tasks):
    version = spec.get('wav_prediction')
    require(version=='v1' or (version=='v2' and trace82.CONSENT in spec.get('constraints', []))
            or (version=='v3' and investigate83.CONSENT in spec.get('constraints', [])),
            'unapproved PCM evidence policy')
    require('capacity' not in spec and
            'delegation' in spec and spec.get('management',{}).get('verified_source') is True and
            spec['limits']==dict(workers=1,tokens_per_call=512,total_output_tokens=3072 if version=="v3" else 4096,seconds_per_call=300),
            'expected explicit PCM prediction budget and verified delegation')
    require(tasks==[dict(id=k,module=n,needs=needs) for (k,n),needs in
                    zip(MODULES.items(), ([],[],['a','b'],['a','b','c']), strict=True)],
            'prediction mode requires the PCM graph')
    profiles=spec['routing']['profiles']
    require(len(profiles)==1 and all((p.get('kind'),p.get('fingerprint')) in {(x['kind'],digest(x)) for x in (PROFILE,FIXTURE)}
                                     for p in profiles.values()),'prediction mode requires the local 7B profile')


def schema(role, *, measured=False):
    integer = dict(type='integer', minimum=0)
    if role == 'c':
        fields = dict(prediction=dict(type='array',minItems=2,maxItems=2,
                     items=dict(type='array',maxItems=3,items=integer)),
                     cause=dict(type='string',enum=list('ABCD')))
        if measured:
            fields = {'rule':dict(type='string',minLength=1,maxLength=96), **fields}
        fields.update({k:integer for k in predict81.FIELDS[1:]})
    else:
        fields = {MODULES[role]+'.py':dict(type='string')}
    return dict(type='object',properties=fields,required=list(fields),additionalProperties=False)


def request(role, starter, dependencies, prior=None, *, trace=None, diagnosis=None):
    if trace is not None:
        require(role=='c','unexpected PCM trace')
        trace82.validate(trace,dependencies,FAULTY)
    filename=MODULES[role]+'.py'
    require(set(starter)=={filename} and set(dependencies)==set(
        {'a':(), 'b':(), 'c':('a','b'), 'd':('a','b','c')}[role]),'wrong input scope')
    sources=[]
    for k in sorted(dependencies):
        name=MODULES[k]+'.py'
        require(set(dependencies[k])=={name},'wrong handoff scope')
        sources.append(dependencies[k][name])
    system=('Diagnose a PCM16 Python fault. Use zero-based indices. Output JSON only.' if role=='c' else
            'Return a JSON object mapping '+filename+' to a complete replacement. One plain Python function, same signature. No imports, type hints, mutation or markdown.')
    text=('Verified read-only dependencies:\n'+'\n'.join(sources)+'\n' if sources else '')
    if diagnosis is not None:
        require(role=='d' and files('c',diagnosis,measured=True)==dependencies['c'],
                'inconsistent diagnosis handoff')
        text+=investigate83.explains(diagnosis)+'\n'
    text+=(BRIEF[role] if trace is None else trace82.evidence(trace))+'\n'+(FAULTY if role=='c' else starter[filename])
    if prior is not None:
        require(prior['public']['status']=='REJECT' and prior['public']['feedback'],'unearned correction')
        text+='\nPrevious draft:\n'+json.dumps(prior['answer'],sort_keys=True,separators=(',',':'))
        text+='\nPublic counterexample:\n'+prior['public']['feedback']+' Return one corrected response.'
    return providers._chat_payload(PROFILE,system,text,schema(role,measured=trace is not None))


def grade(role, obj, dependencies, *, measured=False):
    if role=='c':
        return (trace82 if measured else predict81).assess(obj)
    n=MODULES[role]
    require(type(obj) is dict and set(obj)=={n+'.py'} and type(obj[n+'.py']) is str
            and 0<len(obj[n+'.py'])<=4096,'bad worker file')
    src=obj[n+'.py']
    if role=='d':
        sources={MODULES[k]:dependencies[k][MODULES[k]+'.py'] for k in 'ab'}
        result=evaluation57.public_observations(PUBLIC,dict(sources,scan_rails=src))['observations'][n]
    else:
        result=evaluation57.public_helper(PUBLIC,n,src)
    require(result['status']=='PASS' or (result['status']=='FAIL' and result['reason']=='WRONG_ANSWER'),
            'inconclusive public evaluation')
    ok=result['status']=='PASS'
    return dict(status='CONSISTENT' if ok else 'REJECT',feedback='' if ok else HELP[role],
                result=result, answer_id=digest(obj))


def outcome(role, old, current, *, measured=False):
    if role=='c':
        decide=(trace82 if measured else predict81).decide
        return decide(old['answer'],current['answer']) if old else decide(current['answer'])
    if current['public']['status']=='CONSISTENT':
        return 'INDEPENDENT_REVIEW'
    if old is None:
        return 'PUBLIC_CORRECTION'
    return 'ESCALATE_NO_PROGRESS' if old['answer']==current['answer'] else 'ESCALATE_EXHAUSTED'


def decode(raw):
    response=providers._decode(raw)
    require(providers._reported_model(response,PROFILE,None)==PROFILE['model']
            and response.get('done') is True and response.get('done_reason')=='stop'
            and type(response.get('eval_count')) is int and 0<response['eval_count']<=512
            and type(response.get('prompt_eval_count')) is int and response['prompt_eval_count']>0,
            'incomplete local reply')
    return providers._decode(providers._content(response,'ollama')),response


def files(role, obj, *, measured=False):
    if role=='c' and measured:
        obj=trace82.original(obj)
    return {'diagnosis.py':predict81.assignment(obj)} if role=='c' else obj


def propose(q, name, packet, config, receipt, usage, claim):
    from . import manager, worker
    from .coaching import guided
    require(config in (PROFILE,FIXTURE) and worker.assigned(q.snapshot(),name) is not None,'unapproved profile')
    simulated=config==FIXTURE
    require((q.snapshot()['plan']['scope']['agreement']['source']=='demo_replay')==simulated, 'incorrect run mode')
    if name=='c':
        require(FAULTY in packet['brief'] and q.snapshot()['plan']['jobs']['d']['files']=={'scan_rails.py':FAULTY},
                'wrong public scanner')
    dependencies=claim.get('guidance',{}).get('sources',{})
    limits=q.snapshot()['plan']['scope']['recommendation']['compute']
    measured=limits['wav_prediction']=='v2'
    diagnosis=None
    if limits['wav_prediction']=='v3':
        home=q.path.parent.parent
        if name=='c':
            investigate83.check_tool_receipt(receipt)
            obj=investigate83.load(home,dependencies,FAULTY,receipt,create=True)
            require(trace82.assess(obj)['status']=='CONSISTENT','inconsistent investigation')
            return dict(ticket=packet['ticket'],files=files(name,obj,measured=True))
        if name=='d':
            diagnosis=investigate83.delivery(home,dependencies,receipt,create=True)
    receipt['prediction_mode']='offline' if simulated else 'ollama'
    receipt['turns']=[]
    trace=None
    if measured and name=='c':
        trace=trace82.load(q.path.parent.parent,dependencies,FAULTY,receipt,create=True)
    folder=q.path.parent/'predictions'/name
    folder.mkdir(parents=True,exist_ok=False)
    prior=None
    receipt['prediction_records']=[]
    for turn in (1,2):
        current=q.snapshot()
        task=current['tasks'][name]
        require(current['state']=='OPEN' and task['state']=='BUILDING' and task['ticket']==packet['ticket']
                and task['worker']=='provider-'+name,'stale prediction reservation')
        base=manager.assignment(current,name)
        require(digest(guided(base,claim.get('guidance')))==digest(packet),'changed evidence')
        body=request(name,packet['files'],dependencies,prior,trace=trace,diagnosis=diagnosis)
        duration=min(claim['until']-time.time(),config['timeout'])
        require(duration>0,'expired prediction lease')
        start=time.monotonic()
        with worker.deadline(duration):
            if simulated:
                offline=dict(role=name,turn=turn,request=json.loads(body))
                if measured:
                    offline['measured']=True
                obj=providers._custom(offline,config)
                raw=json.dumps(obj).encode()
            else:
                raw=providers._request(providers._settings(config),config,None,body)
        if time.monotonic()-start>=duration:
            raise TimeoutError('prediction deadline exceeded')
        if simulated:
            obj,reply=providers._decode(raw),dict(model=FIXTURE['model'],prompt_eval_count=0,eval_count=0)
        else:
            obj,reply=decode(raw)
        receipt['turns'].append(dict(input_tokens=reply['prompt_eval_count'],output_tokens=reply['eval_count']))
        public=grade(name,obj,dependencies,measured=measured)
        record=dict(turn=turn,ticket=packet['ticket'],request=body.decode(),response=raw.decode(),
                    answer=obj,public=public)
        record['decision']=outcome(name,prior,record,measured=measured)
        manager.dump(folder/(str(turn)+'.json'),record)
        receipt['prediction_records'].append(digest(record))
        receipt['reported_model']=reply['model']
        usage.update(input_tokens=reply['prompt_eval_count'],output_tokens=reply['eval_count'])
        if record['decision']=='INDEPENDENT_REVIEW':
            return dict(ticket=packet['ticket'],files=files(name,obj,measured=measured))
        require(turn==1 and record['decision']=='PUBLIC_CORRECTION',record['decision'])
        prior=record
    raise ValueError('correction exhausted')


def check_origin(root, state, name, receipt, proposal):
    """Verify proof lineage on every pickup without executing any stored source."""
    from .dialogue import read
    job=state['plan']['jobs'][name]
    incoming={k:state['tasks'][k]['proposal']['files'] for k in job['needs']}
    limits=state['plan']['scope']['recommendation']['compute']
    measured=limits['wav_prediction']=='v2'
    diagnosis=None
    if limits['wav_prediction']=='v3':
        home=Path(root).parent
        if name=='c':
            investigate83.check_tool_receipt(receipt)
            require(not (Path(root)/'predictions/c').exists(),'unexpected diagnosis generation')
            obj=investigate83.load(home,incoming,FAULTY,receipt)
            require(files('c',obj,measured=True)==proposal['files'],'unexpected tool answer')
            check_clearance(home,name,proposal,receipt,obj)
            check_rule(home,obj)
            return
        if name=='d':
            diagnosis=investigate83.delivery(home,incoming,receipt)
    trace=None
    if measured and name=='c':
        trace=trace82.load(Path(root).parent,incoming,FAULTY,receipt)
    folder=Path(root)/'predictions'/name
    pins=receipt.get('prediction_records')
    require(type(pins) is list and len(pins) in (1,2) and
            {p.name for p in folder.iterdir()}=={str(i+1)+'.json' for i in range(len(pins))},
            'invalid prediction inventory')
    simulated=state['plan']['scope']['agreement']['source']=='demo_replay'
    require(receipt.get('prediction_mode')==('offline' if simulated else 'ollama'),'invalid generation mode')
    before=None
    turns=[]
    for turn,pin in enumerate(pins,1):
        record=read(folder/(str(turn)+'.json'))
        require(digest(record)==pin and record['turn']==turn and record['ticket']==proposal['ticket']
                and record['request'].encode()==request(name,job['files'],incoming,before,trace=trace,diagnosis=diagnosis),
                'changed predictive request')
        if simulated:
            obj,reply=providers._decode(record['response']),dict(prompt_eval_count=0,eval_count=0)
        else:
            obj,reply=decode(record['response'])
        turns.append(dict(input_tokens=reply['prompt_eval_count'],output_tokens=reply['eval_count']))
        require(digest(obj)==digest(record['answer'])==record['public']['answer_id'],'changed predictive answer')
        if name=='c':
            require(digest((trace82 if measured else predict81).assess(obj))==digest(record['public']),'changed diagnosis grade')
        require(outcome(name,before,record,measured=measured)==record['decision']==(
            'PUBLIC_CORRECTION' if turn<len(pins) else 'INDEPENDENT_REVIEW'),'invalid prediction sequence')
        before=record
    require(digest(receipt.get('turns'))==digest(turns) and digest(files(name,obj,measured=measured))==digest(proposal['files']) and
            receipt['input_tokens']==reply['prompt_eval_count'] and receipt['output_tokens']==reply['eval_count'],
            'unexpected final worker proposal')
    # The separate verifier sits outside the provider. Reconcile its approval
    # at submission, each consumer pickup and replay, including the six fields.
    check_clearance(Path(root).parent, name, proposal, receipt, obj)
    if measured and name=='c':
        check_rule(Path(root).parent,obj)


def check_rule(home,obj):
    from .dialogue import read
    report = read(home/'checks/c.json')
    require(report['diagnosis'].get('rule_checked') is True
            and report['diagnosis'].get('rule_sha256')==digest(obj['rule'])
            and report['diagnosis'].get('rule_cases')==2640, 'missing independent rule check')


def check_clearance(home, name, proposal, receipt, obj):
    from hashlib import sha256
    from .dialogue import read
    approval=read(home/'clearance'/(name+'.json'))
    report=read(home/'checks'/(name+'.json'))
    require(report['status']=='PASS' and report['role']==approval['role']==name and
            approval['proposal']==digest(proposal) and approval['receipt']==digest(receipt)
            and approval['check']==digest(report),'missing independent approval')
    for key,source in proposal['files'].items():
        require(sha256(source.encode()).hexdigest()==report['file_sha256'][key]
                and (home/'reviewed'/key).read_bytes()==source.encode(),'unverified worker source')
    if name=='c':
        sidecar=home/'reviewed/diagnosis.json'
        require(sha256(sidecar.read_bytes()).hexdigest()==report['file_sha256']['diagnosis.json']
                and digest(read(sidecar))==digest(obj)
                and all(report['diagnosis'].get(k) is True for k in
                        ('assignment_checked','complete_prediction','coordinates','original_commitment',
                         'probe','unique_mechanism')), 'incomplete independent prediction evidence')
