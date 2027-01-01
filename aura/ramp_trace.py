"""Observed public gain-ramp behavior and a separate, private scoring key.

The only executable input is the byte-pinned starter in this checkout.
No submitted Python or review text is executed here.
"""
from hashlib import sha256
import sys

from .engineering import ROOT, require

_FIXTURES = ROOT / 'examples' / 'gain_slew'
_DIGESTS = {
    'contract.txt': 'e36844934ea00b971078e2c6ab6af2b53a226f57c5856e5508361e9cb2eada1b',
    'starter.py': '8c71f010adefd7a460130a3f8becfd1a57b141e7b2cfec2d9287ef2b5aa43323',
}


def _read(name):
    data = (_FIXTURES / name).read_bytes()
    require(sha256(data).hexdigest() == _DIGESTS[name], 'gain-ramp fixture changed')
    return data.decode('utf-8')


def starter():
    """Return a callable compiled from the exact reviewed file."""
    source = _read('starter.py')
    env = {'__builtins__': {'divmod': divmod, 'min': min, 'max': max}}
    exec(compile(source, '<pinned gain ramp>', 'exec', dont_inherit=True), env)
    return env['ramp']


def _trace(function, inputs):
    """Capture the actual state immediately before each output append."""
    rows = []

    def observe(frame, event, value):
        if frame.f_code is not function.__code__:
            return None
        if event == 'line' and frame.f_lineno == 14:
            state = frame.f_locals
            rows.append(dict(tick=len(rows)+1, target=state['target'],
                             level=state['level'], credit=state['credit']))
        return observe

    previous = sys.gettrace()
    try:
        sys.settrace(observe)
        actual = function(**inputs)
    finally:
        sys.settrace(previous)
    require([row['target'] for row in rows] == inputs['targets']
            and [row['level'] for row in rows] == actual, 'incomplete public trace')
    return rows, actual


def public_task():
    """Build the public packet without invoking the private checker."""
    source = _read('starter.py')
    numbered = '\n'.join(f'{n} {line}' for n, line in enumerate(source.splitlines(), 1))
    inputs = dict(start=0, targets=[1, 1, 5, 5], num=2, den=3)
    trace, actual = _trace(starter(), inputs)
    public = dict(input=inputs, trace=trace, actual=actual, expected=[0, 1, 1, 2])
    probes = {
        'A': dict(start=0, targets=[5, 5, -5, -5, -5], num=2, den=3),
        'B': dict(start=1, targets=[0, 4, 4, 4, -3], num=5, den=3),
    }
    return dict(contract=_read('contract.txt').strip(), starter=source, numbered=numbered,
                public=public, probes=probes)


def private_key():
    """Check the public example and calculate the two hidden answer pairs."""
    from .ramp_oracle import oracle

    task = public_task()
    public = task['public']
    require(oracle(**public['input']) == public['expected'], 'public example disagrees with oracle')
    first = next((tick for tick, (actual, expected) in enumerate(
        zip(public['actual'], public['expected'], strict=True), 1) if actual != expected), None)
    require(first is not None, 'starter no longer fails the public assignment')
    function = starter()
    actual = {key: function(**args) for key, args in task['probes'].items()}
    expected = {key: oracle(**args) for key, args in task['probes'].items()}
    # Number of the existing conditional governing the credit reset.
    return dict(line=6, first_wrong_tick=first, actual=actual, expected=expected)
