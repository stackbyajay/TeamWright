"""Cross-check a draft against the real queue on synthetic projects. No model calls."""
import sys, tempfile, json, random, io
from pathlib import Path
repo = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repo))
from aura import lead, dialogue
from aura.queue import Queue
from aura.manager import dump
from aura.__main__ import main
from contextlib import redirect_stdout
if not __debug__:
    raise SystemExit('Run without -O so every check executes.')

def make(root, tot, cap, seed, pending=False):
    project = root / f'p{tot}c{cap}s{seed}'
    project.mkdir()
    r = random.Random(seed)
    names = ['j' + str(i) for i in range(tot)]
    jobs = []
    for i, name in enumerate(names):
        jobs.append(dict(id=name, module='module' + str(i), brief='Repair the assigned module.', needs=[k for k in names[:i] if r.random() < 0.28], minutes=[r.randint(1, 4), r.randint(5, 9)]))
    r.shuffle(jobs)
    draft = dict(outcome='Synthetic test', acceptance=['Verify every control.'], constraints=['Python.'], questions={} if not pending else {'city': dict(ask='Which city?', choices=['london', 'rome'])}, review_minutes=[1, 2], integration_minutes=[1, 2], tasks=jobs)
    report = lead.review('Synthetic test', draft, cap, None)
    for key in ('scope', 'mission'):
        dump(project / (key + '.json'), report[key])
    for folder in ('base', 'private', 'public'):
        (project / folder).mkdir()
    for module, brief in report['briefs'].items():
        (project / f'brief_{module}.md').write_text(brief)
        (project / 'base' / f'{module}.py').write_text('def fn(): return 0\n')
        for sub in ('private', 'public'):
            (project / sub / f'test_{module}.py').write_text(f'import unittest, {module}\nclass T(unittest.TestCase):\n def test_fail(self): self.assertEqual({module}.fn(), 1)\n')
    (project / 'private/test_integrated.py').write_text('import unittest\nclass Test(unittest.TestCase):\n def test_main(self):self.assertTrue(True)\n')
    return (project, report['delegation'])

def cli(*args):
    stream = io.StringIO()
    with redirect_stdout(stream):
        rc = main(list(map(str, args)))
    return (rc, json.loads(stream.getvalue()))

def check(root):
    p, d = make(root, 4, 1, 712, True)
    run = root / 'pending'
    for args in [('new', run, p), ('reply', run, 'london'), ('reply', run, 'yes but need more workers'), ('status', run), ('revise', run, 'use two workers', '--cap', '2'), ('reply', run, 'no'), ('status', run), ('revise', run, 'use one worker', '--cap', '1'), ('status', run)]:
        rc, row = cli(*args)
        deleg = row.get('delegation', {})
        print(args[0], row.get('status'), bool(deleg), deleg.get('first_after_confirmation'), (run / 'run.db').exists())
        assert not (run / 'run.db').exists() and (not (run / 'outbox').exists()) and (not (run / 'requirements.json').exists())
        if row.get('status') in ('NEEDS_REVISION', 'NEEDS_INPUT'):
            assert not deleg.get('first_after_confirmation')
    row = dialogue.respond(run, 'yes', fixture=True)
    print('confirmation', [(t, j['state']) for t, j in row['tasks'].items()])
    total = 0
    tasks = 0
    for n in range(1, 13):
        for cap in range(1, 5):
            p, d = make(root, n, cap, 710 + n * 3 + cap)
            run = p / 'run'
            proposed = dialogue.begin(run, p)
            assert not (run / 'run.db').exists() and (not (run / 'outbox').exists())
            assert lead.display(proposed)['delegation'] == d
            accepted = dialogue.respond(run, 'yes', fixture=True)
            state = Queue(run / 'run.db').snapshot()
            org = state['plan']['organisation']
            assert d['interface_owner'] in org['people'] and d['follow_up_owner'] in org['people']
            assert d['first_after_confirmation'] == [t for t, v in state['tasks'].items() if v['state'] == 'BUILDING']
            assert d['waiting_for_capacity'] == [t for t, v in accepted['tasks'].items() if v['state'] == 'QUEUED' and (not v['waiting_for'])]
            assert d['waiting_for_dependencies'] == [t for t, v in accepted['tasks'].items() if v['waiting_for']]
            assert d['integration_reviewer'] == org['integration_reviewer']
            for name, item in d['assignments'].items():
                assignment = org['assignments'][name]
                assert assignment['manager'] == item['manager'] and assignment['builder'] == item['owner'] and (assignment['reviewer'] == item['reviewer'])
                assert item['requires_verified'] == accepted['tasks'][name]['waiting_for']
                assert item['successors'] == [k for k, j in accepted['tasks'].items() if name in j['waiting_for']]
                if name in d['first_after_confirmation']:
                    assert accepted['tasks'][name]['owner'] == item['owner']
                    assert list(dialogue.read(run / f'outbox/{name}-1.json')['files']) == item['files']
                else:
                    assert item['manager'] == accepted['tasks'][name]['owner']
                tasks += 1
            total += 1
    print(total, 'projects', tasks, 'assignments verified')
if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder:
        check(Path(folder))
