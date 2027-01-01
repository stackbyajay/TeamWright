"""Offline v0.6.4 queue replay for the archived blocks failure.

Run python -m tools.workflow64 HOME from the repository root to verify a
closed replay. Never use this trusted exercise with unreviewed code.
This adapter imports text. It generates no code and makes no inference calls.
"""
from contextlib import closing, contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3

from aura import (allocate, cases56, dialogue, intake, knowledge, live_worker57,
                  manager, mission57, onboarding, progress, queue_handoff, routing,
                  supervision, worker, workforce)
from aura.audit import audit
from aura.engineering import digest, packet, require, unique_object
from aura.queue import Queue, identity
from tools import usage64

CASE = cases56.CASES['blocks']
MODULES = dict(a='chunks', b='peak_pos', c='block_peaks')
# SHA-256 of canonical source map decoded from phase56/closed/record/26.json.
ORIGINAL = '6c5bcfc39a8817b8f692f5bd6013c6274b37e501bdc7ae7edb129cdd83db2a0d'
CONFIG = dict(kind='custom', model='archive-import', adapter='tools.workflow64:archive')
RULE = 'Import only the inspected source for the assigned module. Never edit dependencies.'
QUESTION = 'Which source may be imported?'


def _save(path, value):
    with path.open('x', encoding='utf-8') as file:
        json.dump(value, file, indent=2, allow_nan=False)


def _sha(text):
    return sha256(text.encode('utf-8')).hexdigest()


def _original(home):
    drafts = dialogue.read(home/'original.json')
    require(digest(drafts) == ORIGINAL, 'wrong historical submission')
    return drafts


@contextmanager
def _local(home):
    """Single process, sequential use. Restore any existing workforce selection."""
    previous = os.environ.get('AURA_WORKFORCE')
    store = home/'team.sqlite'
    os.environ['AURA_WORKFORCE'] = str(store)
    try:
        yield store
    finally:
        if previous is None:
            os.environ.pop('AURA_WORKFORCE', None)
        else:
            os.environ['AURA_WORKFORCE'] = previous


def archive(packet, profile):
    """Trusted custom provider. Reads only the fixed import and public handoff."""
    require(profile['model'] == CONFIG['model'], 'wrong import adapter')
    if packet['ticket'] == 'planning-only':
        request = json.loads(packet['brief'])
        require(RULE in request['knowledge'] and request['questions'] == [QUESTION],
                'unexpected import terms')
        files = {'plan.json': json.dumps({'answers': ['assigned module']})}
    else:
        home = Path(os.environ['AURA_WORKFORCE']).parent
        filename, = packet['files']
        if filename == 'block_peaks.py':
            admission = dialogue.read(home/'consumer.json')
            source = admission['source']
            require(_sha(source) == admission['approved_sha256'] and
                    digest(packet) == admission['packet'], 'import or delivery changed')
        else:
            require(filename in ('peak_pos.py', 'chunks.py'), 'unexpected module')
            source = _original(home)[filename[:-3]]
        files = {filename: source}
    return dict(ticket=packet['ticket'], files=files)


def _enrol(store, config=CONFIG):
    workforce.create(store)
    with workforce.connection(store, write=True) as db:
        workforce.enrol(db, 'audio', 'archive', routing.describe(config, ['python']))
        fact = knowledge.propose(db, 'audio', 'policy', 'decision', RULE,
                                 author='lead', source='archive', visibility='public')
        knowledge.review(db, fact['id'], 'quality')
        onboarding.exam(db, 'audio', [dict(question=QUESTION, answer='assigned module')],
                        author='trainer', reviewer='quality')
    receipt = onboarding.check(store, 'audio', 'archive', config, approved=True)
    _save(store.parent/'induction.json', receipt)
    require(receipt['status'] == 'PASS' and receipt['identity']['mode'] == 'FIXTURE',
            'archive admission failed')


def _suite(name, stage):
    text = 'import unittest\nimport '+name+' as subject\n'
    if name == 'block_peaks':
        if stage == 'integrated':
            text = mission57.MARKER + json.dumps(CASE, separators=(',', ':')) + '\n' + text
            text += 'from peak_pos import peak_pos\nfrom chunks import chunks\n'
        else:
            # Isolated component checks supply independent helper implementations.
            text += ('def peak_pos(block): return max(range(len(block)), key=lambda i: abs(block[i]))\n'
                     'def chunks(samples, width): return [samples[i:i+width] for i in range(0,len(samples),width)]\n')
        text += 'subject.peak_pos = peak_pos\nsubject.chunks = chunks\n'
    text += 'class Test(unittest.TestCase):\n'
    checks = CASE['public_checks' if stage == 'public' else 'checks'][name]
    for i, (args, expected) in enumerate(checks):
        text += (f'    def test_{i}(self):\n'
                 f'        self.assertEqual(subject.{name}(*{args!r}), {expected!r})\n')
    return text


def _starter(name):
    spec = next(p['spec'] for p in CASE['parts'] if p['name'] == name)
    return 'def '+spec.split(':')[0]+':\n    return None\n'


def _project(project, store):
    for branch in ('base', 'public', 'private'):
        (project/branch).mkdir(parents=True)
    spec = dict(goal=CASE['title'], outcome='Report peak positions in the original samples.',
                inputs=['block', 'samples'], contracts=[], questions={},
                constraints=['Use one plain Python function per module without imports.'],
                limits=dict(workers=1, tokens_per_call=512, total_output_tokens=1536,
                            seconds_per_call=300))
    for part, reads in zip(CASE['parts'], [['block'], ['samples'], ['peak_pos', 'chunks']]):
        name, detail = part['name'], part['spec']
        spec['contracts'].append(dict(module=name, produces=name, reads=reads,
                                      check=detail, risk='standard'))
        (project/'base'/(name+'.py')).write_text(_starter(name))
        (project/('brief_'+name+'.md')).write_text(detail)
        for stage in ('public', 'private'):
            (project/stage/('test_'+name+'.py')).write_text(_suite(name, stage))
    (project/'private/test_integrated.py').write_text(_suite('block_peaks', 'integrated'))
    spec['routing'] = dict(needs={name: ['python'] for name in MODULES.values()})
    with workforce.connection(store) as db:
        spec = allocate.prepare(db, 'audio', spec)
    spec['management']['verified_source'] = True
    _save(project/'design.json', spec)


def _review(home, queue, task, approved, handoff=None):
    path = home/'run/proposals'/(task+'-1.json')
    receipt = worker.generate(queue, queue.snapshot(), task, CONFIG, path, profile='archive')
    proposal = dialogue.read(path)
    files = {MODULES[task]+'.py': approved}
    require(proposal['files'] == files and receipt['candidate'] == digest(files),
            'proposal differs from inspected bytes')
    if handoff:
        require(receipt['guide_ref'] == handoff['id'] and receipt['guided_packet'] == handoff['packet'],
                'wrong consumer handoff')
    handle = queue.submit(task, proposal, worker='provider-'+task)
    review = queue.check(task, 'quality', handle)
    _save(home/(task+'-review.json'), review)
    return review


def _handoff(ref, packet):
    """Return only the verified sources and their packet commitment."""
    sources = json.loads(packet['brief'].splitlines()[-1], object_pairs_hook=unique_object)
    flat = {MODULES[t]: sources[t][MODULES[t]+'.py'] for t in 'ab'}
    require(sources == {t: {MODULES[t]+'.py': flat[MODULES[t]]} for t in 'ab'},
            'unexpected helper scope')
    return dict(id=ref, sources=flat, packet=digest(packet))


def prepare(home: Path, drafts: dict):
    """Approve both historical producers and lease a new consumer once."""
    require(digest(drafts) == ORIGINAL, 'only the reviewed historical project is eligible')
    home = Path(home).resolve()
    home.mkdir(parents=True)
    _save(home/'original.json', drafts)
    run = home/'run'
    with _local(home) as store:
        _enrol(store)
        _project(home/'project', store)
        shown = dialogue.begin(run, home/'project')
        _save(home/'scope.json', shown)
        require(shown['status'] == 'AWAITING_CONFIRMATION', 'scope requires review')
        dialogue.respond(run, 'yes', fixture=True)
        queue = Queue(run/'run.db')
        for t in 'ab':
            manager.dispatch(run)
            result = _review(home, queue, t, drafts[MODULES[t]])
            require(result['status'] == 'PASS', 'helper failed independent checks')
        manager.dispatch(run)
        ref = queue_handoff.prepare(run, 'c')['id']
        handoff = _handoff(ref, queue_handoff.consume(run, 'c', ref))
        require(all(drafts[k] == v for k,v in handoff['sources'].items()), 'changed helper')
        _save(home/'handoff.json', handoff)
        return handoff


def consume(home: Path):
    """Recheck the active ticket right before building the public repair request."""
    home = Path(home).resolve()
    with _local(home):
        saved = dialogue.read(home/'handoff.json')
        actual = _handoff(saved['id'], queue_handoff.consume(home/'run', 'c', saved['id']))
        require(actual == saved, 'active handoff differs')
        return actual


def finish(home: Path, consumer: str, *, approved_sha256=None):
    """Submit inspected bytes once. Ordinary checks execute under the trusted runner.

    The historical failure is pinned. For a replacement, the caller must first
    inspect the complete source and supply its SHA-256 separately.
    """
    home = Path(home).resolve()
    run = home/'run'
    original = _original(home)
    if consumer == original['block_peaks'] and approved_sha256 is None:
        approved_sha256 = _sha(consumer)
    require(isinstance(consumer, str) and approved_sha256 == _sha(consumer),
            'supply the exact SHA-256 of the reviewed consumer')
    if consumer != original['block_peaks']:
        decision = usage64.check(dict(original, block_peaks=consumer))
        require(decision['status'] == 'PASS', 'replacement helper check: ' + decision['reason'])
    handoff = consume(home)
    _save(home/'consumer.json', dict(source=consumer, approved_sha256=approved_sha256,
                                     packet=handoff['packet']))
    with _local(home):
        queue = Queue(run/'run.db')
        review = _review(home, queue, 'c', consumer, handoff)
        if review['status'] == 'PASS':
            result = queue.join('quality')
            _save(home/'integration.json', result)
            if result['status'] == 'PASS':
                manager.export(run)
                _save(home/'audit.json', audit(home/'project', run, rerun=True))
        return _record(home, queue.snapshot())


def close_unrepaired(home: Path, reason: str):
    """Cancel a pending consumer after a failed diagnosis or withheld proposal."""
    require(isinstance(reason, str) and reason.strip() and len(reason) <= 512,
            'supply a short reason for withholding the consumer')
    home = Path(home).resolve()
    link = consume(home)
    with _local(home):
        queue = Queue(home/'run/run.db')
        _save(home/'unrepaired.json', dict(reason=reason, id=link['id']))
        queue.cancel()
        return _record(home, queue.snapshot())


def _record(home, state):
    board = progress.progress(home/'run', state=state)['supervision']
    require(board['approval_current'] and not board['evidence_gaps']
            and board['integration']['status'] != 'UNVERIFIED', 'incomplete mission evidence')
    _save(home/'supervision.json', board)
    outcome = _replay(home)
    _save(home/'outcome.json', outcome)
    return outcome


def _closed(home):
    """Read frozen receipts without opening a writable Queue or reissuing tickets."""
    run = home/'run'
    uri = (run/'run.db').as_uri()+'?mode=ro&immutable=1'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        raw, = db.execute('SELECT data FROM mission WHERE id=1').fetchone()
    state = json.loads(raw, object_pairs_hook=unique_object)
    plan = state['plan']
    require(state['state'] in ('BLOCKED', 'READY_FOR_REVIEW', 'CANCELLED') and
            state['attempt_limit'] == 1 and state['protocol'] == 2 and
            identity(state) == dialogue.read(run/'run.identity.json') and
            digest(plan) == state['plan_id'] == digest(intake.rebuild(home/'project', state)) and
            plan['scope'] == dialogue.read(run/'requirements.json') and
            dialogue.history(run) == plan['scope']['agreement']['turns'] and
            dialogue.read(home/'scope.json') == dialogue.history(run)[0]['presentation'] and
            plan['scope']['agreement']['source'] == 'demo_replay',
            'closed mission or project differs')
    require(set(state['tasks']) == set(plan['jobs']) == set(MODULES) and
            plan['final'] == {'test_integrated.py': _suite('block_peaks', 'integrated')},
            'wrong mission scope')
    live_worker57.validate(state, run)
    with _local(home) as store, workforce.gate(plan['scope']), workforce.connection(store) as db:
        receipt = dialogue.read(home/'induction.json')
        event = onboarding._events(db)[-1]
        require(receipt == {k:v for k,v in event.items() if k not in ('nonce','at')} and
                receipt['id'] == onboarding.ready(db, 'audio', 'archive') and
                receipt['identity']['mode'] == 'FIXTURE' and
                receipt['identity']['fingerprint'] == digest(CONFIG), 'induction changed')
    return state


def _replay(home):
    """Verify the submitted and withheld paths using the same frozen handoff."""
    state = _closed(home)
    run, plan = home/'run', state['plan']
    handoff = dialogue.read(home/'handoff.json')
    drafts = _original(home)
    require(handoff['sources'] == {k: drafts[k] for k in ('chunks', 'peak_pos')} and
            all(state['tasks'][k]['state'] == 'VERIFIED' for k in 'ab'), 'unverified helpers')
    board = dialogue.read(home/'supervision.json')
    require(board['mission'] == state['id'] and board['plan_id'] == state['plan_id']
            and board['state'] == state['state'] and board['event_id'] == digest(state['events'])
            and board['approval_current'] and not board['evidence_gaps'], 'supervision changed')
    withheld = state['state'] == 'CANCELLED'
    if not withheld:
        admission = dialogue.read(home/'consumer.json')
        require(_sha(admission['source']) == admission['approved_sha256'] and
                admission['packet'] == handoff['packet'] and not (home/'unrepaired.json').exists(),
                'import changed')
        if drafts['block_peaks'] != admission['source']:
            drafts['block_peaks'] = admission['source']
            require(usage64.check(drafts)['status'] == 'PASS', 'replacement helper use changed')
    changes, receipts, reviews = {}, {}, {}
    for task, name in MODULES.items():
        job = plan['jobs'][task]
        require(job['files'] == {name+'.py': _starter(name)} and
                all(job[k] == {'test_'+name+'.py': _suite(name, k)} for k in ('public', 'private')),
                'changed starter or tests')
        if withheld and task == 'c':
            continue
        item = state['tasks'][task]
        check, = item['history']
        require(item['attempt'] == 1 and check == dialogue.read(home/(task+'-review.json')),
                'changed component review')
        proposal = item.get('proposal') or check['returned']
        changes[task] = proposal['files']
        require(changes[task] == {name+'.py': drafts[name]}, 'changed source')
        info = plan['organisation']['assignments'][task]
        row = {}
        supervision._component(run, state, task, item, info, row)
        receipts[task] = row['receipt_id']
        reviews[task] = row['review']
        require(all(board['tasks'][task][k] == row[k] for k in row), 'review summary changed')
        receipt = dialogue.read(run/'receipts'/(task+'-1.json'))
        require(receipt['provider'] == 'custom' and receipt['requested_model'] == 'archive-import'
                and receipt['route']['mode'] == 'TRIAL' and digest(receipt) == receipts[task],
                'expected a recorded offline import')
        if task == 'c':
            require(receipt['guide_ref'] == handoff['id'] and receipt['guided_packet'] == handoff['packet'],
                    'unbound handoff')
    if withheld:
        return _withheld(home, state, handoff, receipts, reviews)
    verdict = mission57.evaluate(plan['final'], changes)
    require(verdict and verdict['total'] == 15 and verdict['status'] != 'ERROR', 'invalid evaluation')
    joined = state.get('integration')
    if joined:
        require(state['joins'] == 1 and joined == dialogue.read(home/'integration.json')
                and joined['evaluation57'] == verdict and joined['candidate'] == verdict['candidate']
                and state['events'][-1]['integration_id'] == digest(joined), 'changed integration')
    else:
        require(state['joins'] == 0 and state['tasks']['c']['state'] == 'BLOCKED',
                'missing integration')
    passed = state['state'] == 'READY_FOR_REVIEW'
    replay = None
    if passed:
        require(state == dialogue.read(run/'evidence.json') and joined['status'] == 'PASS',
                'export changed')
        replay = dialogue.read(home/'audit.json')
        checks = audit(home/'project', run, rerun=False)
        require(replay == dict(checks, baseline_replay='PASS', rerun='PASS') and
                replay['test_methods'] == 23, 'incomplete trusted replay')
    else:
        require(not (run/'candidate').exists() and not (run/'evidence.json').exists()
                and not (home/'audit.json').exists(), 'blocked mission cannot export')
    return dict(status='PASS' if passed else 'BLOCKED', queue_state=state['state'],
                mission=state['id'], plan=state['plan_id'], id=handoff['id'],
                packet=handoff['packet'], receipts=receipts, reviews=reviews,
                integration=joined['status'] if joined else 'NOT_RUN', audit=replay,
                evaluation57=verdict, approved_sha256=admission['approved_sha256'],
                source_sha256={k: _sha(v) for k, v in drafts.items()},
                events=digest(state['events']), adapter='archive-import', inference_calls=0)


def _withheld(home, state, link, receipts, reviews):
    run, plan = home/'run', state['plan']
    record = dialogue.read(home/'unrepaired.json')
    consumer = state['tasks']['c']
    claims = [e for e in state['events'] if e.get('task') == 'c']
    require(len(claims) == 1 and claims[0]['action'] == 'CLAIM' and state['joins'] == 0
            and state['events'][-1]['action'] == 'CANCEL' and consumer['state'] == 'CANCELLED'
            and not consumer['history'] and 'proposal' not in consumer and 'worker' not in consumer
            and not any((home/k).exists() for k in ('consumer.json', 'c-review.json', 'audit.json',
                        'integration.json', 'run/candidate', 'run/evidence.json',
                        'run/proposals/c-1.json', 'run/receipts/c-1.json')),
            'a withheld consumer must have no pickup, proposal, review or integration')
    claim, = claims
    base = packet(plan['jobs']['c'], claim['ticket'], plan['scope'])
    proof = queue_handoff._proof(state, 'c', base, claim['ticket'], claim['builder'])
    queue_handoff._store(run, proof, publish=False)
    guided = queue_handoff._augment(base, queue_handoff._sources(state, proof))
    require(link == _handoff(proof['id'], guided) and record['id'] == link['id'] and
            (run/'outbox/c-1.json').read_bytes() == manager.encoded(base), 'withheld handoff changed')
    return dict(status='CANCELLED', reason=record['reason'], queue_state=state['state'],
                mission=state['id'], plan=state['plan_id'], id=link['id'], packet=link['packet'],
                receipts=receipts, reviews=reviews, integration='NOT_RUN', audit=None,
                evaluation57=None, approved_sha256=None, events=digest(state['events']),
                source_sha256={k:_sha(v) for k,v in link['sources'].items()},
                adapter='archive-import', inference_calls=0)


def verify(home: Path, *, approved_sha256=None):
    """Replay the offline evidence. A separately approved digest opts into ordinary tests.

    The default performs receipt verification and restricted evaluator replay.
    Inspect source before opting into trusted Python execution on a closed run.
    """
    home = Path(home).resolve()
    outcome = _replay(home)
    require(outcome == dialogue.read(home/'outcome.json'), 'outcome differs from evidence')
    if approved_sha256 is not None:
        require(approved_sha256 == outcome['approved_sha256'], 'wrong digest for trusted replay')
        if outcome['status'] == 'PASS':
            require(audit(home/'project', home/'run', rerun=True) == outcome['audit'],
                    'trusted replay changed')
        else:
            from aura import engineering
            state = _closed(home)
            for task, item in state['tasks'].items():
                old, = item['history']
                source = item.get('proposal') or old['returned']
                current = engineering.verify(state['plan']['jobs'][task], old['ticket'], source,
                                             builder=old['builder'], reviewer=old['reviewer'])
                require(current['status'] == old['status'], 'changed rejection')
                for suite in ('baseline', 'private_baseline', 'public', 'private'):
                    require({k:v for k,v in current.get(suite, {}).items() if k != 'log'} ==
                            {k:v for k,v in old.get(suite, {}).items() if k != 'log'},
                            'component replay differs')
    return outcome


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('home', type=Path)
    parser.add_argument('--approved-sha256', help='rerun ordinary tests on inspected source')
    args = parser.parse_args()
    print(json.dumps(verify(args.home, approved_sha256=args.approved_sha256), indent=2))
