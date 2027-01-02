"""Run an offline release check from a pinned, clean Linux checkout.

This executes trusted code under a dedicated non-root account. Private network
and PID namespaces isolate the run, but do not restrict local file access.
The result identifies tested bytes and checks, not the machine or operator.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SHARDS = 4


def require(value, why):
    if not value:
        raise ValueError(why)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def checkout(root, destination, commit, tree, env):
    """Require the exact clean tree, including ignored and index-hidden paths."""
    require(all(re.fullmatch('[0-9a-f]{40}', pin) for pin in (commit, tree)), 'full Git IDs required')

    def git(*args):
        return subprocess.check_output(
            ['git', '--no-optional-locks', '-c', 'core.fsmonitor=false', *args],
            cwd=root, stdin=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=60,
            env=dict(env, GIT_CONFIG_NOSYSTEM='1', GIT_NO_REPLACE_OBJECTS='1',
                     GIT_ALLOW_PROTOCOL='file', GIT_TERMINAL_PROMPT='0'))

    pins = git('rev-parse', '--show-toplevel', 'HEAD', 'HEAD^{tree}').decode().splitlines()
    require(pins == [str(root), commit, tree], 'checkout revision or tree differs')
    require(not git('status', '--porcelain', '--untracked-files=all', '--ignored'), 'dirty checkout')
    data = git('archive', '--format=tar', commit)
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        require(all(item.isfile() or item.isdir() for item in archive), 'unexpected archive type')
        archive.extractall(destination, filter='data')

    # Git status alone can miss assume-unchanged files and empty directories.
    def inventory(directory):
        files = {}
        for child in directory.iterdir():
            if child.name == '.git':
                continue
            for path in [child, *child.rglob('*')]:
                require(not path.is_symlink(), 'unexpected link')
                name = path.relative_to(directory)
                if path.is_dir():
                    files[name] = None
                else:
                    require(path.is_file(), 'unexpected file type')
                    files[name] = (path.stat().st_mode & 0o100, sha(path.read_bytes()))
        return files

    require(inventory(destination) == inventory(root), 'checkout differs from archive')


class Successes(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.ids = []

    def addSuccess(self, test):
        super().addSuccess(test)
        self.ids.append(test.id())


def run_tests(path, shard):
    # Discovery groups whole modules. Preserve their order within each shard.
    groups = list(unittest.defaultTestLoader.discover('tests', top_level_dir='.'))
    suite = unittest.TestSuite(groups[shard::SHARDS])
    expected = suite.countTestCases()
    complete = sum(group.countTestCases() for group in groups)
    result = unittest.TextTestRunner(verbosity=2, resultclass=Successes).run(suite)
    require(result.wasSuccessful() and not result.skipped and not result.expectedFailures and
            expected == result.testsRun == len(result.ids) == len(set(result.ids)) > 0,
            'full discovery did not produce one success per method')
    with Path(path).open('x', encoding='utf-8') as out:
        json.dump(dict(total=complete, passed=result.ids), out)


def collect(parts):
    names = sorted(name for part in parts for name in part['passed'])
    require(len(parts) == SHARDS and all(part['total'] == len(names) for part in parts)
            and names and len(names) == len(set(names))
            and all(s.startswith('tests.') and not any(c.isspace() for c in s) for s in names),
            'invalid passing test inventory')
    return names


def baseline_inventory(folder, report_digest, commit, tree):
    """Verify a previously qualified full inventory against external pins.

    A report is evidence, not a host attestation. The operator must obtain the
    digest independently. A portable subset cannot stand in for a full run.
    """
    require(re.fullmatch('[0-9a-f]{64}', report_digest), 'full report digest required')
    raw = (folder / 'report.json').read_bytes()
    require(sha(raw) == report_digest, 'prior report digest differs')
    report = json.loads(raw)
    require(isinstance(report, dict) and report.get('status') == 'PASS'
            and report.get('system') == 'Linux' and report.get('uid_nonzero') is True
            and report.get('commit') == commit and report.get('tree') == tree
            and type(report.get('tests')) is int, 'prior report scope or parent differs')
    inventory = (folder / 'tests.txt').read_bytes()
    names = inventory.decode('utf-8').splitlines()
    require(names and names == sorted(set(names)) and
            all(name.startswith('tests.') and not any(c.isspace() for c in name) for name in names)
            and inventory == ''.join(name + '\n' for name in names).encode()
            and report['tests'] == len(names) and report.get('tests_sha256') == sha(inventory),
            'invalid prior passing inventory')
    return dict(commit=commit, tree=tree, tests=len(names),
                tests_sha256=sha(inventory), report_sha256=report_digest), frozenset(names)


def retain_inventory(names, prior):
    """Do not exchange an earlier passing method for a new one."""
    record, expected = prior
    missing = expected.difference(names)
    require(not missing, f'{len(missing)} prior passing methods absent')
    return dict(record, retained=len(expected), added=len(set(names) - expected))


def parent_pins(root, commit, env):
    pins = subprocess.check_output(
        ['git', '--no-optional-locks', 'rev-parse', '--verify', '--end-of-options', commit + '^'],
        cwd=root, env=dict(env, GIT_CONFIG_NOSYSTEM='1', GIT_NO_REPLACE_OBJECTS='1',
                           GIT_ALLOW_PROTOCOL='file', GIT_TERMINAL_PROMPT='0'),
        stdin=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=60).decode().strip()
    tree = subprocess.check_output(
        ['git', '--no-optional-locks', 'rev-parse', '--verify', '--end-of-options', pins + '^{tree}'],
        cwd=root, env=dict(env, GIT_CONFIG_NOSYSTEM='1', GIT_NO_REPLACE_OBJECTS='1',
                           GIT_ALLOW_PROTOCOL='file', GIT_TERMINAL_PROMPT='0'),
        stdin=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=60).decode().strip()
    require(all(re.fullmatch('[0-9a-f]{40}', pin) for pin in (pins, tree)), 'invalid parent pins')
    return pins, tree



# Fresh network namespace. Local HTTP test fixtures require its loopback device.
# Clear ambient capabilities before executing the ordinary, unprivileged runner.
_LOOPBACK = """
import ctypes, fcntl, os, socket, struct, sys
with open('/proc/net/dev') as devices:
    links = [row.split(':')[0].strip() for row in devices if ':' in row]
if links != ['lo']:
    raise RuntimeError('expected an isolated network')
with socket.socket() as sock:
    fcntl.ioctl(sock, 0x8914, struct.pack('16sh', b'lo', 1))
if ctypes.CDLL(None).prctl(47, 4, 0, 0, 0):
    raise RuntimeError('cannot drop ambient capabilities')
os.execv(sys.executable, [sys.executable, '-BS', *sys.argv[1:]])
"""


def execute(root, env, log, args, timeout):
    command = ['/usr/bin/unshare', '--user', '--map-current-user', '--net', '--keep-caps',
               '--pid', '--mount-proc', '--fork', '--kill-child=SIGKILL',
               sys.executable, '-IBS', '-c', _LOOPBACK, *args]
    with log.open('xb') as errors:
        return subprocess.check_output(command, cwd=root, env=env, timeout=timeout,
                                       stdin=subprocess.DEVNULL, stderr=errors)


def validate(commit, tree, output, *, prior_result=None, prior_report_sha256=None):
    require(sys.platform == 'linux' and os.getuid() != 0 and os.geteuid() != 0,
            'use a dedicated non-root Linux account')
    require((prior_result is None) == (prior_report_sha256 is None), 'provide both prior result and digest')
    require(not output.is_symlink(), 'output cannot be a link')
    output = output.resolve()
    require(not output.is_relative_to(ROOT), 'output must be outside the checkout')
    output.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(prefix='tw-check-', dir='/tmp') as folder:
        scratch = Path(folder)
        home, source = scratch / 'home', scratch / 'src'
        home.mkdir()
        env = dict(PATH=os.defpath, HOME=str(home), LC_ALL='C.UTF-8', PYTHONDONTWRITEBYTECODE='1')
        checkout(ROOT, source, commit, tree, env)
        prior = (baseline_inventory(prior_result, prior_report_sha256, *parent_pins(ROOT, commit, env))
                 if prior_result is not None else None)
        def shard(index):
            part = scratch / f'suite-{index}'
            part.mkdir()
            (part / 'home').mkdir()
            shutil.copytree(source, part / 'src')
            path = part / 'result.json'
            program = ('import sys; from tools.validate_host import run_tests; '
                       'run_tests(sys.argv[1], int(sys.argv[2]))')
            execute(part / 'src', dict(env, HOME=str(part / 'home')), output / f'tests-{index}.log',
                    ['-c', program, path, str(index)], 1800)
            return json.loads(path.read_bytes())

        with ThreadPoolExecutor(max_workers=SHARDS) as pool:
            names = collect(list(pool.map(shard, range(SHARDS))))
        inventory = ''.join(name + '\n' for name in names).encode()
        with (output / 'tests.txt').open('xb') as passed:
            passed.write(inventory)
        retention = retain_inventory(names, prior) if prior is not None else None
        run = scratch / 'qualification'
        raw = execute(source, env, output / 'qualification.log',
                      ['-m', 'tools.qualify830', '--trusted-code', run], 300)
        evidence = (run / 'evidence.json').read_bytes()
        delivery = (run / 'periods.zip').read_bytes()
        result = json.loads(evidence)
        require(isinstance(result, dict) and result == json.loads(raw) and result.get('status') == 'PASS'
                and delivery and result.get('archive_sha256') == sha(delivery), 'inconsistent qualification')
        for filename, data in [('evidence.json', evidence), ('periods.zip', delivery)]:
            with (output / filename).open('xb') as returned:
                returned.write(data)
    report = dict(status='PASS', commit=commit, tree=tree, python=platform.python_version(),
                  system=platform.system(), machine=platform.machine(), uid_nonzero=True,
                  tests=len(names), tests_sha256=sha(inventory), evidence_sha256=sha(evidence),
                  archive_sha256=sha(delivery))
    if retention is not None:
        report['prior_inventory'] = retention
    with (output / 'report.json').open('x', encoding='utf-8') as file:
        print(json.dumps(report, sort_keys=True, indent=2), file=file)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--trusted-code', action='store_true', required=True)
    parser.add_argument('--commit', required=True)
    parser.add_argument('--tree', required=True)
    parser.add_argument('--output', type=Path, required=True, help='new folder outside checkout')
    parser.add_argument('--prior-result', type=Path, help='independently qualified first-parent full result')
    parser.add_argument('--prior-report-sha256', help='independently pinned digest of the prior report')
    args = parser.parse_args()
    try:
        report = validate(args.commit, args.tree, args.output, prior_result=args.prior_result,
                          prior_report_sha256=args.prior_report_sha256)
    except (OSError, ValueError, tarfile.TarError, subprocess.SubprocessError) as exc:
        parser.exit(2, f'Validation stopped ({type(exc).__name__}). Check the pins, checkout and local logs.\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
