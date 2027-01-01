"""Exercise a diagnosis dependency on the normal local queue. No live provider."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from aura import allocate, diagnosis65, dialogue, manager, mission57, worker, workforce
from aura.audit import audit
from aura.engineering import digest, require
from aura.queue import Queue
from tools import usage64, workflow64 as prior

CONFIG = dict(kind='custom', model='offline-rehearsal', adapter='tools.local_recovery65:offline')
ORIGINAL = dict(
    peak_pos='def peak_pos(block): return block.index(max(block, key=abs)) if block else None',
    chunks='def chunks(samples, width): return [samples[i:i+width] for i in range(0, len(samples), width)]',
    block_peaks='def block_peaks(samples, width): return [peak_pos(chunk) for chunk in chunks(samples, width)]')
REFERENCE = ('def block_peaks(samples, width): return [i * width + peak_pos(chunk) '
             'for i, chunk in enumerate(chunks(samples, width))]')
GOLD = dict(cause='C', block=1, local=0, expected=2, probe=3)
REPLAYS = {
    'plain': dict(GOLD, probe=1),
    'measured': dict(cause='C', block=0, local=1, expected=1, probe=1),
    'reference': GOLD,
}
MODULES = dict(a='chunks', b='peak_pos', c='diagnosis', d='block_peaks')
QUESTION = """Diagnose the archived block_peaks consumer supplied below.
It got [1, 0] on ([0, 3, 4, -1], 2). Required output is [1, 2].
A drops a block. B picks the last tie. C omits the block start. D compares signed values.
Return one data assignment, DIAGNOSIS = followed by a JSON object on the same line.
Use cause (A-D), block (first wrong zero-based block), local (helper index there),
expected (correct recording index there), probe (last global peak on ([5,1,2,-7], 2)).
Use nonnegative integer positions. No code, comments or extra fields.
""" + ORIGINAL['block_peaks']

# The tests read data, never import a proposed diagnosis as Python.
SUITE = """import json
from pathlib import Path
import unittest

class Report(unittest.TestCase):
    def test_diagnosis(self):
        line = Path('src/diagnosis.py').read_text().removesuffix('\\n')
        self.assertTrue(line.startswith('DIAGNOSIS = {') and line.endswith('}'))
        self.assertTrue(line.isascii() and line.isprintable())
        def unique(items):
            self.assertEqual(len(items), len(dict(items)))
            return dict(items)
        d = json.loads(line.split(' = ', 1)[1], object_pairs_hook=unique)
        self.assertEqual(set(d), {'cause', 'block', 'local', 'expected', 'probe'})
        self.assertIn(d['cause'], ('A','B','C','D'))
        for key in set(d) - {'cause'}:
            self.assertTrue(type(d[key]) is int and 0 <= d[key] < 2**63)
"""


def make_project(project, store):
    """Build a four-owner project before the normal proposal and approval step."""
    require(digest(ORIGINAL) == prior.ORIGINAL, 'wrong archived source')
    for folder in ('base', 'public', 'private'):
        (project/folder).mkdir(parents=True)
    parts = prior.CASE['parts']
    contracts = []
    for part, reads in zip(parts, [['block'], ['samples'], ['peak_pos','chunks','diagnosis']]):
        name = part['name']
        spec = part['spec']
        contracts.append(dict(module=name, produces=name, reads=reads, check=spec, risk='standard'))
        initial = ORIGINAL[name] if name == 'block_peaks' else prior._starter(name)
        (project/'base'/(name+'.py')).write_text(initial)
        (project/('brief_'+name+'.md')).write_text(spec)
        for stage in ('public','private'):
            (project/stage/('test_'+name+'.py')).write_text(prior._suite(name,stage))
    contracts.append(dict(module='diagnosis', produces='diagnosis', reads=['peak_pos','chunks'],
                          check='Explain the first wrong index and predict the second recording.',
                          risk='standard'))
    (project/'base/diagnosis.py').write_text('DIAGNOSIS = {}\n')
    (project/'brief_diagnosis.md').write_text(QUESTION)
    (project/'public/test_diagnosis.py').write_text(SUITE)
    key = digest(GOLD)
    private = ("        from hashlib import sha256\n"
               "        raw = json.dumps(d,sort_keys=True,separators=(',',':')).encode()\n"
               f"        self.assertEqual(sha256(raw).hexdigest(), {key!r})\n")
    (project/'private/test_diagnosis.py').write_text(SUITE + private)
    suite = prior._suite('block_peaks', 'integrated').split('\n',1)[1]
    header = mission57.MARKER + json.dumps(dict(prior.CASE,diagnosis=key),separators=(',',':'))
    (project/'private/test_integrated.py').write_text(header+'\n'+suite)
    spec = dict(goal=prior.CASE['title'], outcome='Verify the diagnosis before repairing the consumer.',
                inputs=['block','samples'], contracts=contracts, questions={},
                constraints=['One module per task. Use the approved dependencies.'],
                limits=dict(workers=1, tokens_per_call=512, total_output_tokens=2048,
                            seconds_per_call=300),
                routing=dict(needs={n:['python'] for n in MODULES.values()}))
    with workforce.connection(store) as db:
        spec = allocate.prepare(db, 'audio', spec)
    spec['management']['verified_source'] = True
    prior._save(project/'design.json',spec)


def offline(packet, profile):
    require(profile['kind'] == 'custom' and profile['model'] == CONFIG['model'], 'wrong fixture')
    if packet['ticket'] == 'planning-only':
        return dict(ticket=packet['ticket'],files={'plan.json':'{"answers":["assigned module"]}'})
    home = Path(os.environ['AURA_WORKFORCE']).parent
    filename, = packet['files']
    prior._save(home/('seen-'+filename+'.json'),packet)
    name=filename[:-3]
    if name == 'diagnosis':
        source = diagnosis65.PREFIX + json.dumps(dialogue.read(home/'answer.json'), sort_keys=True)
    else:
        source = REFERENCE if name == 'block_peaks' else ORIGINAL[name]
    return dict(ticket=packet['ticket'], files={filename:source})


def step(home, queue, task):
    root = home/'run'
    destination = root/'proposals'/(task+'-1.json')
    receipt = worker.generate(queue, queue.snapshot(), task, CONFIG, destination, profile='archive')
    proposal = dialogue.read(destination)
    name = MODULES[task]
    seen = dialogue.read(home/('seen-'+name+'.py.json'))
    require(receipt.get('guided_packet', receipt['packet']) == digest(seen), 'wrong provider input')
    require(digest(GOLD) not in json.dumps(seen), 'private diagnosis disclosed')
    if task == 'd':
        require(proposal['files'] == {'block_peaks.py':REFERENCE}, 'not an inspected reference')
        require(usage64.check(dict(ORIGINAL,block_peaks=REFERENCE))['status']=='PASS',
                'per-block contract failed')
    elif task == 'c':
        diagnosis65.parse(proposal['files']['diagnosis.py'])
    else:
        require(proposal['files'] == {name+'.py':ORIGINAL[name]}, 'uninspected helper')
    handle = queue.submit(task, proposal, worker='provider-'+task)
    return queue.check(task, 'quality', handle)


def start(home, answer):
    home = Path(home).resolve()
    home.mkdir(parents=True, exist_ok=True)
    prior._save(home/'answer.json',answer)
    with prior._local(home) as store:
        prior._enrol(store, CONFIG)
        make_project(home/'project',store)
        root = home/'run'
        require(dialogue.begin(root,home/'project')['status']=='AWAITING_CONFIRMATION','scope')
        dialogue.respond(root, 'yes', fixture=True)
        queue=Queue(root/'run.db')
        for task in 'ab':
            manager.dispatch(root)
            require(step(home, queue, task)['status']=='PASS','helper failed')
        manager.dispatch(root)
        return queue


def trial(home, answer):
    root = home/'run'
    queue = start(home, answer)
    with prior._local(home):
        diagnosis = step(home,queue,'c')
        result = dict(diagnosis=diagnosis['status'], model_calls=0, live_credit=False,
                      workflow='offline', repair_dispatched=False, integrated=False)
        if diagnosis['status'] == 'PASS':
            manager.dispatch(root)
            require(step(home,queue,'d')['status']=='PASS','reference failed')
            joined=queue.join('quality')
            require(joined['status']=='PASS', 'join failed')
            manager.export(root)
            check=audit(home/'project',root,rerun=True)
            result.update(repair_dispatched=True, integrated=True,
                          checked=joined['evaluation57']['passed'], methods=check['test_methods'],
                          audit=check['rerun'])
        else:
            require(not (root/'outbox/d-1.json').exists()
                    and not (home/'seen-block_peaks.py.json').exists(), 'premature repair')
        state=queue.snapshot()
        result.update(state=state['state'],pickups=[e['task'] for e in state['events']
                                                  if e['action']=='PICKUP'])
        return result


if __name__ == '__main__':
    with TemporaryDirectory() as tmp:
        print(json.dumps({k:trial(Path(tmp)/k,v) for k,v in REPLAYS.items()},indent=2,sort_keys=True))
