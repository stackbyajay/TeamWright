"""Supplementary checks for closed 0.3.8 trials. Never part of the score.

First inspect the sources and complete tools/patch_trial.py replay TRIAL --trusted-code.
Then run python3 -I -B stress.py TRIAL --trusted-code. The flag attests to both steps.
The checks below cannot authenticate an archive or sandbox untrusted code.
"""
import argparse
from copy import deepcopy
from hashlib import sha256
from itertools import pairwise
import json
from pathlib import Path
import random
import re
import resource
import subprocess
import sys
import tempfile

SEED, VALID, INVALID = 0xA038, 1200, 300
MODULES = {'pcm': ('pcm_packets.py', 'packetize'), 'framing': ('frames.py', 'decode'),
           'loadcurve': ('loadcurve.py', 'loadcurve')}


def check(ok, reason):
    if not ok:
        raise AssertionError(reason)


def same(x, y):
    return type(x) is type(y) and x == y and (
        not isinstance(x, (tuple, list)) or all(map(same, x, y)))


def call(fn, *args):
    before = deepcopy(args)
    try:
        return fn(*args)
    finally:
        check(same(args, before), 'input changed')


def stream(fn, task, rng, i):
    # Build a stream from known complete outputs and a deliberately incomplete suffix.
    if task == 'pcm':
        d = (1, 2, 3, 5, 16, 127, 1025, sys.maxsize, sys.maxsize + 1, 1 << 130)
        dims = (rng.choice(d), rng.choice(d))
        width = dims[0] * dims[1]
        limit = min(8192, width)
        sizes = (0, 1, limit - 1, rng.randrange(limit))
        tail = rng.randbytes(min(limit - 1, rng.choice(sizes)))
        packets = [rng.randbytes(width) for _ in range(rng.randint(0, min(12, 8192 // width)))]
        data = b''.join(packets) + tail
        prefix = min(width - 1, len(data))
    else:
        dims = ()
        sizes = (0, 1, 2, 255, 256, 257, rng.randrange(1024))
        packets = [rng.randbytes(rng.choice(sizes)) for _ in range(rng.randrange(10))]
        if i % 16 == 0:
            packets += [b'', rng.randbytes(65535), b'']
        size = rng.choice((1, 256, 65535, rng.randint(1, 512)))
        # Keep zero bytes, one header byte, a header, or a header and partial body.
        length = rng.choice((0, 1, 2, size + 1, rng.randrange(size + 2)))
        tail = size.to_bytes(2, 'big')[:length] + rng.randbytes(max(0, length - 2))
        data = b''.join(len(p).to_bytes(2, 'big') + p for p in packets) + tail
        prefix = len(data)

    k = rng.choice((0, prefix, rng.randint(0, prefix)))
    cuts = [k] + sorted(rng.randint(k, len(data)) for _ in range(10)) + [len(data)]
    chunks = [data[a:b] for a, b in pairwise(cuts)] if data else []
    if i % 40 == 0:
        chunks = [bytes([b]) for b in data[k:k+2048]] + [b'', data[k+2048:]]
    split = rng.randint(0, len(chunks))
    expected = (packets, tail)
    whole = call(fn, [data], *dims)
    check(same(whole, expected), 'single chunk')
    boundary = k + sum(map(len, chunks[:split]))
    consumed = count = 0
    for packet in packets:
        end = consumed + len(packet) + (2 if task == 'framing' else 0)
        if end > boundary:
            break
        consumed = end
        count += 1
    first = call(fn, chunks[:split], *dims, data[:k])
    check(same(first, (packets[:count], data[consumed:boundary])), 'intermediate carry')
    last = call(fn, chunks[split:], *dims, first[1])
    check(same(last, (packets[count:], tail)) and same(first[0] + last[0], packets),
          'stream composition')
    check(len({id(whole[0]), id(first[0]), id(last[0])}) == 3 and same(whole, expected),
          'outputs reused or changed')


def curve(fn, rng, i):
    huge = 1 << 130
    times = [-huge, -huge + 1, *range(-6, 7), huge - 1, huge]
    jobs = [(*sorted(rng.sample(times, 2)), rng.choice([1, 2, 5, huge]))
            for _ in range(rng.randrange(20))]
    if i % 4 == 0:
        jobs += [(-2, 0, 1), (-2, 0, 1), (0, 1, 2), (2, 3, 2)]
    rng.shuffle(jobs)
    # Recount every boundary interval directly, without a sweep or time stepping.
    expected = []
    for a, b in pairwise(sorted({t for x, y, _ in jobs for t in (x, y)})):
        demand = sum(u for x, y, u in jobs if x <= a < y)
        if demand:
            if expected and expected[-1][1:] == (a, demand):
                a = expected.pop()[0]
            expected.append((a, b, demand))
    original = call(fn, jobs)
    check(original is not jobs and same(original, expected), 'interval totals')
    transformed = [(2*a - 3, 2*b - 3, u) for a, b, u in reversed(jobs)] * 2
    doubled = call(fn, transformed)
    check(same(doubled, [(2*a - 3, 2*b - 3, 2*u) for a, b, u in expected]),
          'permutation, rescaling and duplication')
    check(original is not doubled and doubled is not transformed and same(original, expected),
          'outputs reused or changed')


class Int(int): pass
class Bytes(bytes): pass
class List(list): pass
class Tuple(tuple): pass


def invalid(fn, task, rng, i):
    items = [(0, 3, 1)] if task == 'loadcurve' else [rng.randbytes(4)]
    args = [items, 2, 3, b''] if task == 'pcm' else [items] if task == 'loadcurve' else [items, b'']
    errors = [(0, val) for val in (None, List(items), tuple(items))]
    bad = [None, 'a', Bytes(b''), bytearray(b'b')]
    if task == 'loadcurve':
        bad = [None, (1, 1, 2), (1, 0, 2), (1, 2, 0), (1, 2, -1), (1, 2), (0, 1, 2, 3),
               [0, 2, 1], Tuple((0, 2, 1))]
        for j in range(3):
            for value in (True, Int(1), 1.0):
                row = [-2, 3, 4]
                row[j] = value
                bad.append(tuple(row))
    else:
        errors += [(-1, v) for v in bad]
        if task == 'pcm':
            errors += [(j, v) for j in (1, 2) for v in (0, -1, True, 1.0, Int(1), None)]
            errors += [(-1, rng.randbytes(n)) for n in (6, 7)]
    errors += [(0, items * rng.randrange(4) + [v] + items) for v in bad]
    j, args_value = errors[i % len(errors)]
    args[j] = args_value
    try:
        call(fn, *args)
    except ValueError:
        return
    raise AssertionError('invalid input accepted')


def worker(task, source):
    for limit, cap in [(resource.RLIMIT_CPU, 6), (resource.RLIMIT_AS, 256 << 20),
                       (resource.RLIMIT_FSIZE, 2 << 20), (resource.RLIMIT_CORE, 0)]:
        resource.setrlimit(limit, (cap, cap))
    name, func = MODULES[task]
    namespace = {}
    exec(compile(source, name, 'exec'), namespace)
    fn = namespace[func]
    rng = random.Random(SEED)
    for i in range(VALID + INVALID):
        try:
            if i >= VALID:
                invalid(fn, task, rng, i - VALID)
            elif task == 'loadcurve':
                curve(fn, rng, i)
            else:
                stream(fn, task, rng, i)
        except Exception as exc:
            raise AssertionError(f'{task} seed={SEED} zero-based sample={i}') from exc
    print(json.dumps(dict(valid=VALID, invalid=INVALID)))


def digest(data):
    return sha256(json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def submissions(root):
    attempts = json.loads((root/'summary.json').read_bytes())['attempts']
    for model in ('7b', '14b'):
        seal = json.loads((root/f'{model}.sealed.json').read_bytes())
        rows = [a for a in attempts if a['size'] == model]
        check({a['task'] for a in rows} == set(MODULES) and seal['model'] == model and
              seal['decisions'] == digest(rows if model == '7b' else attempts), 'incomplete trial')
    for a in attempts:
        tag = '{size}-{task}-{attempt}'.format(**a)
        check(type(a['qualified']) is bool and a['qualified'] == (a['state'] == 'VERIFIED'), tag)
        if not a['qualified']:
            continue
        task, label = a['task'], a['packet']
        check(a['size'] in ('7b', '14b') and a['attempt'] in (1, 2) and
              re.fullmatch('[0-9a-f]{16}', label) and label == a['receipt'][:16], tag)
        folder = root/'blind'/label
        name = MODULES[task][0]
        review = json.loads((folder/'source.review.json').read_bytes())
        qa = json.loads((folder/'independent.json').read_bytes())
        source = (folder/name).read_bytes()
        sha = sha256(source).hexdigest()
        check((folder/'source.ready').is_file() and review['reviewer'] == 'independent-verifier'
              and all(review[k] is True for k in ('safe_to_run', 'correct', 'complexity_met'))
              and digest(review) == a['source_review'] and digest(qa) == a['qa']
              and sha == a['proposed_sha256'] == a['source_sha256'] == review['subject'] == qa['source_sha256']
              and qa['source_digest'] == digest({name: source.decode()}) and qa['task'] == task
              and qa['valid'] is True and 'integrated' in qa['cases'] and len(qa['cases']) >= 3
              and all(row and set(row.values()) == {'PASS'} for row in qa['cases'].values()),
              f'unverified bytes or evidence for {tag}')
        yield tag, task, source, sha


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('trial', type=Path)
    parser.add_argument('--trusted-code', action='store_true', required=True)
    args = parser.parse_args()
    ready = list(submissions(args.trial))
    results = {}
    launch = "import runpy,sys; runpy.run_path(sys.argv[1])['worker'](sys.argv[2],sys.stdin.buffer.read())"
    for tag, task, source, sha in ready:
        print(f'Checking {tag} with seed {SEED}', file=sys.stderr, flush=True)
        with tempfile.TemporaryDirectory() as tmp:
            child = subprocess.run([sys.executable, '-I', '-B', '-c', launch,
                                    str(Path(__file__).resolve()), task], input=source, cwd=tmp,
                                   env={'LC_ALL': 'C'}, capture_output=True, timeout=12)
            check(child.returncode == 0, f'{tag} exit {child.returncode}: {child.stderr.decode(errors="replace")}')
            counts = json.loads(child.stdout)
            check(counts == dict(valid=VALID, invalid=INVALID), 'incomplete worker')
            results[tag] = dict(source_sha256=sha, **counts)
    print(json.dumps(dict(status='pass' if ready else 'no qualified submissions', seed=SEED,
                          samples=len(ready)*(VALID + INVALID), results=results), indent=2))


if __name__ == '__main__':
    main()
