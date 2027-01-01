"""Build a four-task PCM16 repair project using the regular TeamWright contracts."""
import json
import shutil
from pathlib import Path

from aura import allocate, dialogue, knowledge, manager, mission57, onboarding, routing, workforce
from aura.audit import audit
from aura.engineering import digest, require
from aura.queue import Queue

PROJECT, PROFILE = 'wave', 'localcoder'
CONFIG = dict(kind='ollama', model='qwen2.5-coder:7b', endpoint='http://127.0.0.1:11555/api/chat',
              num_thread=4, timeout=300, max_tokens=512)
FACT = 'The input format is PCM16.'
EXAM = dict(question='What is the input format? Reply with the format code only.', answer='PCM16')
A, B, C, D = 'channel_samples', 'rail_frames', 'diagnosis', 'scan_rails'
NAMES = dict(zip('abcd', (A,B,C,D)))
BASE = {
    A: 'def channel_samples(samples, channels, channel):\n    return samples[channel::2]\n',
    B: 'def rail_frames(samples):\n    return [i for i, x in enumerate(samples) if abs(x) >= 32767]\n',
    C: 'DIAGNOSIS = {}\n',
    D: '''def scan_rails(samples, channels):
    result = []
    for channel in range(channels):
        signal = channel_samples(samples, channels, channel)
        frames = rail_frames(signal)
        result.append([i * channels + channel for i in frames])
    return result
'''}
GOLD = dict(cause='C', block=0, local=2, expected=1, probe=1)
PUBLIC = {
    A: [[[[1,2,3,4,5,6],3,1],[2,5]]],
    B: [[[[0,-32767,-32768,32767,8]],[2,3]]],
    D: [[[[0,32767,-32768,0,42,32767],2],[[1],[0,2]]]]}
PRIVATE = {
    A: [[[[],3,2],[]], [[[6,7,8],1,0],[6,7,8]], [[[10,-5,20,-1],2,1],[-5,-1]],
        [[[0,1,2,3,4,5,6,7],4,3],[3,7]], [[[-32768,0,32767,0,2,1],3,0],[-32768,0]]],
    B: [[[[]],[]], [[[32766,1,-32767,-2]],[]], [[[-32768,32767,0,-32768]],[0,1,3]],
        [[[32767]],[0]], [[[2,-32768,-32768]],[1,2]]],
    D: [[[[],3],[[],[],[]]], [[[-32768,9,32767],1],[[0,2]]],
        [[[0,2,32767,-32768,3,0,9,32767,-32768],3],[[1],[2],[0,2]]],
        [[[-32767,-32767,32766,5],2],[[],[]]],
        [[[32767,0,-32768,32767,-32768,1,0,-32768],2],[[0,1,2],[1,3]]]]}
SPECS = {
    A: 'channel_samples(samples, channels, channel) returns a list of the samples of one zero-based channel in order from complete interleaved frames. Support any channel count from 1 to 32.',
    B: 'rail_frames(samples) returns the ascending list of all zero-based positions where the sample is exactly -32768 or 32767. A value of -32767 is in range and must be excluded.',
    C: 'Diagnose the incorrect units in the report and predict an independent frame number.',
    D: 'scan_rails(samples, channels) returns one list of zero-based frame numbers per channel, in channel order. Include empty lists. Use the two verified functions directly for each channel.'}
QUESTION = '''Diagnose only the faulty consumer below, using the two verified helpers.
For stereo [0,32767,-32768,0,42,32767], it reports [[2],[1,5]] instead of [[1],[0,2]].
A = skips the first frame. B = swaps channels. C = converts frame numbers to interleaved sample offsets. D = wrong sample rate.
Replace diagnosis.py with a single line DIAGNOSIS = followed by one JSON object with double-quoted keys and string cause. No other code or comments.
cause: one uppercase letter A to D.
block: first wrong zero-based channel.
local: first reported wrong number in that channel.
expected: corresponding correct number.
probe: correct zero-based frame for the rail on channel 1 in stereo [0,1,2,-32768].
All fields except cause must be integers.
''' + BASE[D]
DIAG_TEST = '''import json, unittest
from pathlib import Path
class Test(unittest.TestCase):
    def test_record(self):
        raw = Path('src/diagnosis.py').read_text().strip()
        self.assertTrue(raw.startswith('DIAGNOSIS = '))
        d = json.loads(raw.split(' = ', 1)[1])
        self.assertEqual(set(d), {'block','local','expected','probe','cause'})
        self.assertIn(d['cause'], ['A','B','C','D'])
        for key in set(d) - {'cause'}:
            self.assertIs(type(d[key]), int)
'''
# Component-level unit tests inject the public dependency interfaces via mocks.
# No answer source appears in the public tests. Integration uses the actual modules.
def suite(name, stage):
    if name == C:
        if stage == 'public':
            return DIAG_TEST
        return DIAG_TEST + f"        self.assertEqual(d, {GOLD!r})\n"
    header = f'import unittest\nimport {name} as m\n'
    if name == D:
        if stage == 'public':
            header += '''# The host supplies these functions. Do not import or redefine them.
m.channel_samples = lambda samples, channels, channel: [[0,-32768,42],[32767,0,32767]][channel]
m.rail_frames = lambda signal: [1] if signal == [0,-32768,42] else [0,2]
'''
        elif stage == 'private':
            header += '''m.channel_samples = lambda samples,channels,channel: [v for i,v in enumerate(samples) if i%channels == channel]
m.rail_frames = lambda samples: [i for i,v in enumerate(samples) if v in {-32768,32767}]
'''
        else:
            header += '''from channel_samples import channel_samples
from rail_frames import rail_frames
m.channel_samples = channel_samples
m.rail_frames = rail_frames
'''
    text = header + 'class Test(unittest.TestCase):\n'
    rows = (PUBLIC if stage=='public' else PRIVATE)[name]
    for i, (args, target) in enumerate(rows):
        text += f'    def test_{i}(self):\n        self.assertEqual(m.{name}(*{args!r}), {target!r})\n'
    if stage == 'integrated':
        text += '''    def test_dependency_per_channel(self):
        x = [0,32767,-32768, 32767,0,1, 4,-32768,0]
        normal = [[1],[0,2],[0]]
        self.assertEqual(m.scan_rails(x, 3), normal)
        signals = [channel_samples(x,3,c) for c in range(3)]
        for k in range(3):
            m.channel_samples = lambda samples,channels,channel: [0,0,32767] if channel == k else channel_samples(samples,channels,channel)
            self.assertEqual(m.scan_rails(x,3), normal[:k]+[[2]]+normal[k+1:])
            m.channel_samples = channel_samples
            m.rail_frames = lambda samples: [1,2] if samples == signals[k] else rail_frames(samples)
            self.assertEqual(m.scan_rails(x,3), normal[:k]+[[1,2]]+normal[k+1:])
            m.rail_frames = rail_frames
'''
    return text


def case():
    return dict(parts=[dict(name=n, needs=[] if n!=D else [A,B], spec=SPECS[n]) for n in (A,B,D)],
                checks=PRIVATE, public_checks=PUBLIC, diagnosis=digest(GOLD))


def create_project(path):
    for folder in ('base','public','private'):
        (path/folder).mkdir(parents=True)
    for n in NAMES.values():
        (path/'base'/(n+'.py')).write_text(BASE[n])
        brief = QUESTION if n == C else SPECS[n] + (
            ' Only one plain Python function with the same signature. No imports, type hints, '
            'annotations, helper definitions, calls outside the function or markdown. Do not mutate inputs.')
        if n==D:
            brief += ' Use the verified diagnosis. The host supplies both helpers. Keep the code short.'
        (path/('brief_'+n+'.md')).write_text(brief)
        for stage in ('public','private'):
            (path/stage/('test_'+n+'.py')).write_text(suite(n,stage))
    text = mission57.MARKER+json.dumps(case(),separators=(',',':'))+'\n'+suite(D,'integrated')
    (path/'private/test_integrated.py').write_text(text)


def enrol(home, store, config):
    workforce.create(store)
    with workforce.connection(store,write=True) as db:
        workforce.enrol(db,PROJECT,PROFILE,routing.describe(config,['python']))
        fact=knowledge.propose(db,PROJECT,'policy','decision',FACT,
                               author='lead',source='project',visibility='public')
        knowledge.review(db,fact['id'],'quality')
        onboarding.exam(db,PROJECT,[EXAM],author='trainer',reviewer='quality')
    result = onboarding.check(store,PROJECT,PROFILE,config,approved=True)
    manager.dump(home/'induction.json',result)
    require(result['status']=='PASS','onboarding did not pass')


def begin(home, store, *, fixture=False, prediction=False):
    project=home/'project'
    reads={A:['samples'], B:['samples'], C:[A,B], D:[A,B,C]}
    spec=dict(goal='Repair a PCM16 WAV full-scale sample locator.',
              outcome='Report exact frame numbers for every channel.',
              inputs=['samples'],questions={},constraints=['Edit only your assigned module.'],
              contracts=[dict(module=n,produces=n,reads=deps,check={A:'Extract one channel.', B:'Find PCM16 rail indices.', C:'Diagnose units and predict a frame.', D:'Combine verified results per channel.'}[n],risk='standard')
                         for n,deps in reads.items()],
              limits=dict(workers=1,tokens_per_call=512,total_output_tokens=2048,seconds_per_call=300),
              routing=dict(needs={n:['python'] for n in reads}))
    with workforce.connection(store) as db:
        spec=allocate.prepare(db,PROJECT,spec)
    spec['management']['verified_source']=True
    if prediction:
        if prediction == 'v2':
            from aura.trace82 import CONSENT
            spec['constraints'].append(CONSENT)
        if prediction == 'v3':
            from aura.investigate83 import CONSENT as HYBRID
            spec['constraints'].append(HYBRID)
        spec['wav_prediction']=prediction if prediction in ('v2','v3') else 'v1'
        spec['limits']['total_output_tokens']=3072 if prediction=='v3' else 4096
        spec['constraints'].append('Predict the PCM failure before repair. At most one correction per module after public contradiction.')
    manager.dump(project/'design.json',spec)
    root=home/'run'
    report=dialogue.begin(root,project)
    manager.dump(home/'scope.json',report)
    require(report['status']=='AWAITING_CONFIRMATION','scope unavailable')
    dialogue.respond(root,'yes',fixture=fixture)
    q=Queue(root/'run.db')
    state=q.snapshot()
    require({k:list(job['files']) for k,job in state['plan']['jobs'].items()}==
            {k:[n+'.py'] for k,n in NAMES.items()},'scope differs')
    return q


def finish(home,q):
    root=home/'run'
    joined=q.join('quality')
    manager.dump(home/'join.json',joined)
    require(joined['status']=='PASS','integration blocked')
    manager.export(root)
    checked=audit(home/'project',root,rerun=True)
    manager.dump(home/'audit.json',checked)
    product=home/'product'
    shutil.copytree(root/'candidate',product)
    shutil.copyfile(Path(__file__).with_name('scan_wav.py'),product/'scan_wav.py')
    return checked
