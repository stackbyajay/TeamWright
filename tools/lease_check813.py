"""Supplemental state-01 checks on manually inspected UTF-8 source.

Read-only, no provider or release path. These results are separate from the
frozen v0.8.13 benchmark. Use the same credential-free Linux host policy as
aura.verify813. The caller records the inspection and retains the source.
"""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from aura import oracles813, verify813 as policy
from aura.engineering import require


_TASK = 'state-01'
# Hand-counted results. The contract puts no upper bound on a lease ID.
_CASES = (
    ('byte-collision', (1, 257), (1, 2)),
    ('revoke-high', (1, 257, -257), (1, 2, 1)),
    ('unknown-revocation', (257, -1), (1, 1)),
    ('idle-and-repeat', (1, 257, 0, 1, 257, 257), (1, 2, 2, 2, 2, 2)),
    ('word-collision', (1, 65537, -1, -65537), (1, 2, 1, 0)),
    ('uint32-collision', (1, 4294967297, -1), (1, 2, 1)),
    ('float-precision', (2**53, 2**53 + 1, -(2**53)), (1, 2, 1)),
    ('uint64-collision', (1, 2**64 + 1, -(2**64 + 1)), (1, 2, 1)),
)


def _child(pin):
    """Admit only the exact source under the original parser, limits and isolation."""
    try:
        require(sys.flags.isolated and sys.flags.no_site, 'isolated interpreter required')
        policy._limits()
        data = sys.stdin.buffer.read(policy._MAX_BYTES + 1)
        require(0 < len(data) <= policy._MAX_BYTES and sha256(data).hexdigest() == pin,
                'inspection mismatch')
        tree = policy._parse(_TASK, data.decode('utf-8'))
        code = compile(tree, '<inspected lease check>', 'exec', dont_inherit=True)
    except Exception:
        raise SystemExit(65) from None
    try:
        policy._isolate()
    except Exception:
        raise SystemExit(66) from None
    env = {'__builtins__': dict(policy._FUNCTIONS)}
    exec(code, env)
    returned = {}
    # Reuse only the plain-type, aliasing and input checks. The expected
    # counts above do not come from the benchmark reference implementation.
    results = [oracles813._passes(env['solve'], [list(events)], list(want), returned)
               for _, events, want in _CASES]
    sys.stdout.buffer.write(pin.encode('ascii') + bytes(results))


def verify(source, inspected_sha256):
    """Measure extra cases independently. Raise on infrastructure or policy failure."""
    require(sys.platform == 'linux', 'Linux with libseccomp required')
    require(type(source) is str and 0 < len(source) <= policy._MAX_BYTES, 'invalid source size')
    data = source.encode('utf-8')
    require(len(data) <= policy._MAX_BYTES and type(inspected_sha256) is str
            and sha256(data).hexdigest() == inspected_sha256, 'inspect exact source bytes first')
    entry = ('import sys; sys.path.insert(0,sys.argv[1]); '
             'from tools.lease_check813 import _child; _child(sys.argv[2])')
    args = [sys.executable, '-IBS', '-c', entry, str(Path(__file__).resolve().parents[1]),
            inspected_sha256]
    try:
        with tempfile.TemporaryDirectory(prefix='tw813-lease-') as cwd:
            done = subprocess.run(args, input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  cwd=cwd, close_fds=True, env={'PATH': os.defpath}, timeout=policy._WALL)
    except subprocess.TimeoutExpired as exc:
        raise ValueError('lease check exceeded wall limit') from exc
    except OSError as exc:
        raise ValueError('verification process unavailable') from exc
    require(done.returncode != 65, 'source rejected by verifier policy')
    require(done.returncode != 66, 'verification isolation unavailable')
    require(done.returncode == 0, 'bounded lease comparison failed')
    pin, flags = done.stdout[:64], done.stdout[64:]
    require(pin == inspected_sha256.encode('ascii') and len(flags) == len(_CASES)
            and all(flag in (0, 1) for flag in flags), 'invalid lease measurement')
    failures = [case[0] for case, flag in zip(_CASES, flags, strict=True) if not flag]
    return dict(id=_TASK, scope='SUPPLEMENTAL_ONLY', source=inspected_sha256,
                status='FAIL' if failures else 'PASS', total=len(flags),
                passed=sum(flags), failed_cases=failures)
