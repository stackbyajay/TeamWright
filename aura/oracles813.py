"""Offline checks for the public 0.8.13 practice bank.

No file, network or provider access. Never include this module or its measurements
in model input. Only pass a previously inspected callable in an isolated process.
"""
from itertools import accumulate
from copy import deepcopy
from itertools import product
from random import Random

from .assignments813 import public_tasks
from .engineering import require

_TASKS = {x['id']: x for x in public_tasks()}


def _subscriptions(events):
    ids = set()
    result = []
    for e in events:
        if e > 0:
            ids.add(e)
        elif e < 0:
            ids.discard(-e)
        result.append(len(ids))
    return result


def _queue(events):
    length = 0
    for event in events:
        length = max(0, length + (event == 1) - (event == 2))
    return length


_EXPECT = {
    'audio-01': lambda xs,gain: [gain*x for x in xs],
    'audio-02': lambda xs,cap: [min(x,cap) for x in xs],
    'audio-03': lambda xs: [x*(-1)**(i%2) for i,x in enumerate(xs)],
    'audio-04': lambda xs: [(a+b)//2 for a,b in zip(xs[::2],xs[1::2])],
    'state-01': _subscriptions,
    'state-02': lambda xs: sum(b==1 and a!=1 for a,b in zip([0]+xs,xs)),
    'state-03': lambda xs: xs.count(1) % 2,
    'state-04': _queue,
    'bitmasks-01': lambda v,i: v | (1 << i),
    'bitmasks-02': lambda v,m: int(v & m == m),
    'bitmasks-03': lambda v,w: (v % (1 << w)).bit_count(),
    'bitmasks-04': lambda v: v//16 + (v%16)*16,
    'timing-01': lambda d,p: -(-d // p),
    'timing-02': lambda xs: list(accumulate(xs)),
    'timing-03': lambda xs,e: [x-e for x in xs],
    'timing-04': lambda h,m: h*60+m,
    'boundaries-01': lambda n,x: x % n,
    'boundaries-02': lambda xs,k: xs.count(k),
    'boundaries-03': lambda a,b: abs(a-b),
    'boundaries-04': lambda n,k: list(range(k,(n+1)*k,k)),
}

# Hand-counted checks independent of the public examples and probes.
_CONTROLS = {
    'audio-01': [
        ([[],0],[]), ([[-3,0,9],-2],[6,0,-18]), ([[1],1],[1]),
        ([[16384],2],[32768]), ([[-16385],2],[-32770]), ([[-32768,0,32767],-1],[32768,0,-32767]),
    ],
    'audio-02': [
        ([[-6],5],[-6]), ([[9,10,11],10],[9,10,10]), ([[],2],[]),
        ([[299,300,500],300],[299,300,300]), ([[-500,-2,0,257],256],[-500,-2,0,256]),
    ],
    'audio-03': [
        ([[2,-2,-4]],[2,2,-4]), ([[0,0]],[0,0]), ([[]],[]),
        ([[0,-32768,32768,65536]],[0,32768,32768,-65536]),
    ],
    'audio-04': [
        ([[-5,2,3,5]],[-2,4]), ([[]],[]), ([[0,0]],[0]),
        ([[20000,20000,-32768,-1]],[20000,-16385]), ([[2**53+1,2**53+1]],[2**53+1]),
    ],
    'state-01': [
        ([[8,-8,-8]],[1,0,0]), ([[6,6,0,-6]],[1,1,1,0]), ([[-6,6,0]],[0,1,1]),
        ([[1,257,-1,257,-257]],[1,2,1,1,0]),
        ([[1,2**64+1,0,-1,-(2**64+1)]],[1,2,2,1,0]),
    ],
    'state-02': [
        ([[1,1,2,1,1]],2), ([[2,0,1]],1), ([[]],0),
        ([[1,0]*256],256), ([[2,1]*256 + [1,2,1]],257),
    ],
    'state-03': [
        ([[1,2,1]],0), ([[1,1,1]],1), ([[2,0]],0),
        ([[0]*8 + [1]],1), ([[1] + [2]*255 + [1]],0),
    ],
    'state-04': [
        ([[2,1]],1), ([[1,0,1,2]],1), ([[]],0),
        ([[1]*17],17), ([[2]*20 + [1]*33 + [2]*16],17),
    ],
    'bitmasks-01': [([255,7],255), ([0,7],128), ([12,0],13)],
    'bitmasks-02': [
        ([0,0],1), ([255,1],1), ([1,129],0),
        ([255,255],1), ([254,255],0), ([170,85],0), ([128,128],1),
    ],
    'bitmasks-03': [([255,1],1), ([255,8],8), ([170,5],2)],
    'bitmasks-04': [([255],255), ([9],144), ([240],15)],
    'timing-01': [
        ([0,8],0), ([8,3],3), ([12,3],4),
        ([2**53+1,1],2**53+1), ([2**54+1,2],2**53+1), ([2**53+3,1],2**53+3),
        ([2**63,1],2**63), ([2**128,2**64],2**64), ([1,2**128],1),
    ],
    'timing-02': [
        ([[]],[]), ([[0,3,0]],[0,3,3]), ([[7,2,1]],[7,9,10]),
        ([[65535,1]],[65535,65536]), ([[65536,0]],[65536,65536]),
        ([[32768,32768,2]],[32768,65536,65538]),
        # Elapsed time keeps increasing across a day and fixed-width counters.
        ([[72000,18000,60]],[72000,90000,90060]),
        ([[2**63-1,0,1,2**63+1]],[2**63-1,2**63-1,2**63,2**64+1]),
    ],
    'timing-03': [
        ([[-1,3,5],3],[-4,0,2]), ([[],1],[]), ([[1],-1],[2]),
        ([[-2**31-1,2**31],0],[-2**31-1,2**31]), ([[2**53+1],2**53],[1]),
    ],
    'timing-04': [([0,0],0), ([12,0],720), ([23,59],1439)],
    'boundaries-01': [
        ([1,8],0), ([5,5],0), ([10,3],3),
        ([2,2**54+3],1), ([3,2**64],1),
    ],
    'boundaries-02': [
        ([[3,1,3,8],3],2), ([[],2],0), ([[-2,-3],-2],1),
        ([[1,257,-255,1],1],2), ([[7]*11,7],11),
    ],
    'boundaries-03': [
        ([-3,4],7), ([0,0],0), ([5,-3],8),
        ([65536,0],65536), ([-2**63,2**63-1],2**64-1),
    ],
    'boundaries-04': [
        ([3,4],[4,8,12]), ([0,1],[]), ([2,1],[1,2]),
        ([2,2**31],[2**31,2**32]), ([1,2**63],[2**63]),
    ],
}


def _generate(key):
    rng = Random(97000 + sorted(_TASKS).index(key))
    ri = rng.randint
    def seq(n, lo=-12, hi=12):
        return [ri(lo, hi) for _ in range(n)]
    if key.startswith('state'):
        alphabet = (-2,-1,0,1,2) if key=='state-01' else (0,1,2)
        for n in range(5 if key=='state-01' else 6):
            for xs in product(alphabet,repeat=n):
                yield [list(xs)]
    elif key in ('bitmasks-01','bitmasks-03'):
        first = int(key=='bitmasks-03')
        for v,i in product(range(256),range(first,first+8)):
            yield [v,i]
    elif key=='bitmasks-04':
        for v in range(256):
            yield [v]
    elif key=='timing-04':
        for h,m in product(range(24),range(60)):
            yield [h,m]
    else:
        for _ in range(256):
            n = ri(0,10)
            if key=='audio-01':
                yield [seq(n),ri(-4,4)]
            elif key=='audio-02':
                yield [seq(n),ri(1,10)]
            elif key=='audio-03':
                yield [seq(n)]
            elif key=='audio-04':
                yield [seq(2*n)]
            elif key=='bitmasks-02':
                yield seq(2,0,255)
            elif key=='timing-01':
                yield [ri(0,60),ri(1,8)]
            elif key=='timing-02':
                yield [seq(n,0,60)]
            elif key=='timing-03':
                yield [seq(n),ri(-9,9)]
            elif key=='boundaries-01':
                yield [ri(1,12),ri(0,60)]
            elif key=='boundaries-02':
                yield [seq(n,-3,3),ri(-4,4)]
            elif key=='boundaries-03':
                yield seq(2)
            elif key=='boundaries-04':
                yield [n,ri(1,10)]
            else:
                raise KeyError(key)


def _starter(key):
    # Only trusted, built-in exercise sources. No model submissions enter here.
    scope = dict(__builtins__=dict(len=len,range=range,zip=zip,divmod=divmod,
                                  int=int,sum=sum,enumerate=enumerate))
    exec(compile(_TASKS[key]['starter'], '<trusted exercise>', 'exec'),scope)
    return scope['solve']


def _frozen(x):
    if type(x) is list:
        return tuple(map(_frozen,x))
    if type(x) is not int:
        raise ValueError('expected a list or integer')
    return x


def _cases(key):
    task = _TASKS[key]
    seen = set()
    for args in [task['public']['args'], *task['probes'], *(a for a,_ in _CONTROLS[key]), *_generate(key)]:
        token = _frozen(args)
        if token not in seen:
            seen.add(token)
            yield args


def probe_key(task_id):
    task = _TASKS[task_id]
    return dict(actual=[_starter(task_id)(*deepcopy(a)) for a in task['probes']],
                expected=[_EXPECT[task_id](*deepcopy(a)) for a in task['probes']])


def _passes(fn, args, expected, returned=None):
    inputs = deepcopy(args)
    try:
        value = fn(*inputs)
        if type(value) is list and returned is not None:
            # Hold references so identity cannot be recycled by the interpreter.
            if id(value) in returned:
                return False
            returned[id(value)] = value
        return (all(value is not x for x in inputs if type(x) is list)
                and _frozen(inputs)==_frozen(args) and _frozen(value)==_frozen(expected))
    except Exception:
        return False


def _measure(key, candidate=None):
    task, original, reference = _TASKS[key], _starter(key), _EXPECT[key]
    public = task['public']
    require(_passes(original, public['args'], public['actual'])
            and _passes(reference, public['args'], public['expected'])
            and public['actual'] != public['expected'], 'public mismatch '+key)
    controls = _CONTROLS[key]
    require(all(_passes(reference,a,want) for a,want in controls), 'control mismatch '+key)
    result = dict(id=key, category=task['category'], total=0, original_failures=0,
                  original_passes=0, independent_controls=len(controls))
    returned = {}
    if candidate is not None:
        result.update(candidate_failures=0,candidate_passes=0,fixed=0,regressions=0,
                      controls_passed=sum(_passes(candidate,a,want,returned) for a,want in controls))
    for args in _cases(key):
        expected = reference(*deepcopy(args))
        baseline = _passes(original,args,expected)
        result['total'] += 1
        result['original_passes' if baseline else 'original_failures'] += 1
        if candidate is not None:
            ok = _passes(candidate,args,expected,returned)
            result['candidate_passes' if ok else 'candidate_failures'] += 1
            result['fixed'] += int(ok and not baseline)
            result['regressions'] += int(baseline and not ok)
    require(result['original_failures'] and result['original_passes'], 'missing baseline '+key)
    if candidate is not None:
        result['status'] = ('PASS' if result['candidate_failures']==0 and
                            result['controls_passed']==len(controls) else 'FAIL')
    return result


def compare(task_id, candidate):
    """Run a pre-inspected callable in an operator-provided isolated process only."""
    require(callable(candidate),'candidate required')
    return _measure(task_id,candidate)


def audit():
    for key in _TASKS:
        distinguishing_probe(key)
    return [_measure(key) for key in _TASKS]


# A competing behavioral explanation fits the visible failure and exactly one
# of the two observed probes. Only the textual hypothesis may be shown to a diagnostician.
# Tuple fields are hypothesis, public prediction, prediction A, prediction B.
_RIVALS = {
    'audio-01': ('Every sample has a fixed offset of two.', [5,1], [4,4], [6]),
    'audio-02': ('Only values larger than twice cap are muted, others are limited normally.', [0], [4,4], [3,4]),
    'audio-03': ('The first sample and all odd positions are negated.', [-3,-4], [0,-2], [-5,-2,7]),
    'audio-04': ('Use the larger sample of each pair.', [4], [3], [5]),
    'state-01': ('Only unsubscribe requests for ID 3 are ignored.', [1,1], [1,1,1], [0,1,0]),
    'state-02': ('Consecutive ones count separately except in runs immediately after a 2.', 2, 1, 2),
    'state-03': ('Return 1 exactly when the last command is 1.', 1, 0, 1),
    'state-04': ('Return the net number enqueued with a lower bound of minus one.', -1, 0, -1),
    'bitmasks-01': ('Always clear the selected bit.', 0, 0, 0),
    'bitmasks-02': ('Return 1 exactly when value is nonzero.', 1, 1, 1),
    'bitmasks-03': ('Return 1 for any nonzero byte.', 1, 1, 1),
    'bitmasks-04': ('Only the low two bits move up four places. All other bits are discarded.', 48, 16, 0),
    'timing-01': ('Round to the nearest whole number of ticks with ties upward.', 1, 1, 2),
    'timing-02': ('Every reported time is zero.', [0], [0,0], [0]),
    'timing-03': ('Subtract each timestamp from the epoch.', [5], [-2], [8,8]),
    'timing-04': ('Add 100 to the minute for any nonzero hour.', 125, 4, 110),
    'boundaries-01': ('Return the offset capped at two, independent of size.', 2, 1, 2),
    'boundaries-02': ('Count every element regardless of value.', 2, 2, 2),
    'boundaries-03': ('Return the negative of the absolute distance.', -5, -2, -2),
    'boundaries-04': ('Return the requested number of zeros.', [0], [], [0,0]),
}


def distinguishing_probe(task_id):
    """Return the sole label where observed behavior contradicts the private rival."""
    _, public, *rival = _RIVALS[task_id]
    packet = _TASKS[task_id]
    require(_frozen(packet['public']['actual']) == _frozen(public), 'rival public '+task_id)
    vals = probe_key(task_id)
    pairs = list(zip(vals['actual'],vals['expected'],strict=True))
    require(sum(_frozen(a) != _frozen(b) for a,b in pairs)==1,'unbalanced probes '+task_id)
    labels = [k for k,x,y in zip('AB',vals['actual'],rival,strict=True) if _frozen(x) != _frozen(y)]
    require(len(labels)==1,'ambiguous rival '+task_id)
    return labels[0]


def rival_description(task_id):
    """Expose only the competing claim, without answers or a proposed edit."""
    return _RIVALS[task_id][0]
