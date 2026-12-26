"""Check the first wave only. Uses the neighbouring plan_oracle.py inputs.

Run from the project root, or pass its location. Every queue is temporary and
uses a simulated confirmation. No proposal is submitted. No test code runs.
"""
import json
from pathlib import Path
import random
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from plan_oracle import FAMILIES, sample


def make(root, spec):
    p = root / 'project'
    p.mkdir()
    for sub in ('base', 'public', 'private'):
        (p/sub).mkdir()
    (p/'design.json').write_text(json.dumps(spec))
    for c in spec['contracts']:
        m = c['module']
        (p/f'brief_{m}.md').write_text('Return the original value plus one.')
        (p/'base'/f'{m}.py').write_text('def change(value): return value')
        for sub in ('public', 'private'):
            (p/sub/f'test_{m}.py').write_text('import unittest')
    (p/'private'/'test_integrated.py').write_text('import unittest')
    return p


def launch(root, spec):
    from aura import dialogue
    from aura.intake import rebuild
    from aura.queue import Queue

    p = make(root, spec)
    r = root/'run'
    s = dialogue.begin(r, p)
    assert not (r/'run.db').exists() and not (r/'outbox').exists()
    try:
        dialogue.respond(r, 'yes', attempt_limit=2, fixture=True)
    except ValueError:
        pass
    else:
        raise AssertionError('Attempt budget could be raised at launch.')
    assert not (r/'requirements.json').exists()
    result = dialogue.respond(r, 'yes', fixture=True)
    a = Queue(r/'run.db').snapshot()
    assert a['plan'] == rebuild(p, a) and a['attempt_limit'] == 1
    assert a['plan']['scope']['agreement']['source'] == 'demo_replay'
    cap = s['recommendation']['selected']['cap']
    assert cap == a['cap'] == result['slots']['cap']
    eligible = [t for t,k in s['work'].items() if not k['needs']]
    initial = [t for t,k in a['tasks'].items() if k['state'] == 'BUILDING']
    assert eligible[:cap] == initial
    assert {f.name for f in (r/'outbox').glob('*.json')} == {f'{t}-1.json' for t in initial}
    return len(initial)


def main():
    if not __debug__:
        raise SystemExit('Use a regular interpreter with assertions enabled.')
    repo = Path(sys.argv[1] if len(sys.argv)>1 else '.').resolve()
    sys.path.insert(0, str(repo))
    rng = random.Random(401)
    launches = assignments = started = 0
    with patch('aura.providers.propose', side_effect=AssertionError('Unexpected proposal')) as provider:
        for n in range(1, 13):
            for family in FAMILIES:
                spec, _ = sample(n, family, rng)
                with tempfile.TemporaryDirectory() as td:
                    started += launch(Path(td), spec)
                    launches += 1
                    assignments += n
        provider.assert_not_called()
    print(json.dumps(dict(result='PASS', seed=401, synthetic_queues=launches,
                          assignments=assignments, initial_tickets=started,
                          provider_calls=provider.call_count), indent=2))


if __name__=='__main__':
    main()
