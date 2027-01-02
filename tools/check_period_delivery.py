"""Check a reviewed period report ZIP as a standalone customer delivery."""
import hashlib
import io
import json
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


ENTRY = 'period_report.py'
MODULES = {ENTRY, 'period_log.py', 'period_stats.py'}
MEMBERS = MODULES | {'README.md', 'examples.json', 'sample.in', 'expected.out',
                     'check_delivery.py', 'manifest.json'}


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _unique(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs), 'duplicate JSON field')
    return obj


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _inspect(payload):
    with ZipFile(io.BytesIO(payload)) as bundle:
        _require(sorted(bundle.namelist()) == sorted(MEMBERS), 'unexpected ZIP inventory')
        for item in bundle.infolist():
            _require(item.orig_filename == item.filename and item.file_size <= 128 * 1024
                     and stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG),
                     'unsafe ZIP member')
        files = {name: bundle.read(name) for name in MEMBERS}

    manifest = json.loads(files['manifest.json'], object_pairs_hook=_unique)
    app = json.loads(files['examples.json'], object_pairs_hook=_unique)
    sums = {n: _sha(data) for n, data in files.items() if n != 'manifest.json'}
    source = {n: files[n].decode('utf-8') for n in MODULES}
    _require(manifest['sha256'] == sums and manifest['source'] == _sha(_canonical(source))
             and manifest['contract'] == _sha(_canonical(app)), 'delivery digest mismatch')
    _require(manifest['entrypoint'] == app['entrypoint'] == ENTRY
             and manifest['status'] == 'READY_FOR_REVIEW' and manifest['audit'] == 'PASS'
             and manifest['command_runs'] == 2 * len(app['cases']) == 10,
             'incomplete period report delivery')
    checkout = Path(__file__).resolve().parents[1]
    checker = (checkout / 'aura/application_checks.py').read_bytes()
    contract = json.loads((checkout / 'examples/period_report/design.json').read_bytes())['application']
    _require(files['check_delivery.py'] == checker and _canonical(app) == _canonical(contract),
             'bundled acceptance differs from reviewed checks or examples')
    return files, manifest['command_runs']


def _trace():
    """Build interleaved rows from known steps. Count by construction, without parsing."""
    starts = {'RX': 65535, 'rx': 7, 'tx-1': 32768, 'A_' * 16: 0}
    rounds = 128
    rows = []
    stats = {}
    for i, (name, position) in enumerate(starts.items()):
        trace = [position]
        for _ in range(rounds):
            # Duplicate, three advances, three late records and one final advance.
            trace += [position, position + 1, position + 3]
            position += 3 + 32767
            trace += [position, position + 32768, position + 32769, position - 1]
            position += 4 + i
            trace.append(position)
        rows.append([_canonical({'stream': name, 'seq': n % 65536}) for n in trace])
        stats[name] = dict(accepted=1 + 4 * rounds, duplicates=rounds,
                           late=3 * rounds, missing=(32770 + i) * rounds)
    records = [row for group in zip(*rows, strict=True) for row in group]
    expected = dict(streams=stats, total_missing=sum(s['missing'] for s in stats.values()))
    return b'\r\n'.join(records), _canonical(expected) + b'\n', len(records), len(stats)


def _run(cwd, *args):
    return subprocess.run([sys.executable, '-BS', *args], cwd=cwd, env={},
                          stdin=subprocess.DEVNULL, capture_output=True, timeout=15)


def _unchanged(path, data):
    return (not path.is_symlink() and path.is_file() and path.stat().st_size == len(data)
            and path.read_bytes() == data)


def _exercise(entry, data, expected, *, alias=False):
    with TemporaryDirectory() as tmp:
        cwd = Path(tmp)
        source, target = cwd / 'audio trace', cwd / 'report out'
        source.write_bytes(data)
        previous = b'previous\x00\xff'
        if alias:
            target.hardlink_to(source)
        else:
            target.write_bytes(previous)
        result = _run(cwd, entry, source.name, target.name)
        _require(not result.stdout and _unchanged(source, data)
                 and set(cwd.iterdir()) == {source, target}, 'unexpected command side effect')
        if expected is not None:
            _require(result.returncode == 0 and not result.stderr and _unchanged(target, expected),
                     'wrong standalone report')
        else:
            _require(result.returncode == 2 and len(result.stderr.strip().splitlines()) == 1
                     and b'Traceback' not in result.stderr, 'invalid input was not clearly rejected')
            _require((_unchanged(target, data) and target.samefile(source)) if alias
                     else _unchanged(target, previous), 'rejection damaged an existing file')


def verify(archive: Path, *, trusted: bool) -> dict:
    """Execute only caller-reviewed code. ZIP hashes do not authenticate the sender."""
    _require(trusted is True, 'explicit trust required to execute the delivered code')
    _require(not archive.is_symlink() and archive.is_file() and archive.stat().st_size <= 2 << 20,
             'expected a bounded regular archive')
    payload = archive.read_bytes()
    files, runs = _inspect(payload)
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name, data in files.items():
            (root / name).write_bytes(data)
        result = _run(root, 'check_delivery.py')
        _require(result.returncode == 0 and b'Ran 1 test in ' in result.stderr
                 and result.stderr.rstrip().endswith(b'\nOK'), 'bundled acceptance failed')
        entry = root / ENTRY
        _exercise(entry, files['sample.in'], files['expected.out'])
        data, expected, count, streams = _trace()
        _exercise(entry, data, expected)
        invalid = [b'\xff', b'{"stream":"x","seq":-1}', b'{"stream":"x","seq":65536}',
                   b'{"stream":"x","seq":1.0}', b'{"stream":"x","stream":"y","seq":1}']
        for row in invalid:
            _exercise(entry, b'{"stream":"x","seq":0}\n' + row, None)
        _exercise(entry, files['sample.in'], None, alias=True)
        _require({p.name for p in root.iterdir()} == MEMBERS
                 and all(_unchanged(root / n, b) for n, b in files.items()), 'delivery files changed')
    return dict(status='PASS', archive_sha256=_sha(payload), members=len(files),
                bundled_command_runs=runs, valid_runs=2, synthetic_records=count,
                streams=streams, rejections=len(invalid) + 1)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--trusted-code', action='store_true', required=True,
                        help='execute the reviewed archive on this host')
    args = parser.parse_args()
    print(json.dumps(verify(args.archive, trusted=args.trusted_code), indent=2))
