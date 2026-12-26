"""Standalone qualification of one trusted C17 translation unit with GNU Make."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from .engineering import require, MAX_BYTES, unique_object


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_source(path):
    data = path.read_bytes()
    require(data.strip() and len(data) <= MAX_BYTES, 'empty or oversized C source')
    return data


def snapshot(project, candidate):
    folder = Path(project)
    manifest = (folder/'suite.json').read_bytes()
    config = json.loads(manifest, object_pairs_hook=unique_object)
    require(set(config)=={'header','module','tests'}, 'invalid C manifest')
    module, header, tests = config['module'], config['header'], config['tests']
    for name, suffix in [(header,'h'),(module,'c')]:
        require(re.fullmatch(r'[a-zA-Z][a-zA-Z0-9_]*\.'+suffix,name), 'invalid source name')
    require(isinstance(tests,dict) and 2 <= len(tests) <= 32, 'missing C suites')
    for key,n in tests.items():
        require(re.fullmatch(r'(public|private)/[a-zA-Z][a-zA-Z_0-9]*\.c',key)
                and type(n) is int and n>0, 'invalid suite name or count')
    for kind in ('public','private'):
        paths = {p.relative_to(folder).as_posix() for p in (folder/kind).rglob('*.c')}
        require(paths and paths=={n for n in tests if n.startswith(kind+'/')},
                'unlisted or missing C suite')
    original = read_source(folder/'base'/module)
    proposed = read_source(Path(candidate))
    require(proposed != original, 'unchanged C source')
    return dict(config=config, header=read_source(folder/header), manifest=sha(manifest),
                tests={n:read_source(folder/n) for n in tests},
                makefile=Path(__file__).with_name('native.mk').read_bytes(),
                baseline=original, candidate=proposed)


def interpret(stdout, exit_code, expected):
    match = re.fullmatch(rb'AURA ([0-9]{1,12}) ([0-9]{1,12})\r?\n', stdout)
    if match and expected > 0:
        count, failed = map(int,match.groups())
        if count==expected and 0<=failed<=count and exit_code==int(failed>0):
            return dict(status='FAIL' if failed else 'PASS',checks=count,failures=failed)
    return dict(status='ERROR',reason='runtime report, check count or exit code disagrees')


def _run(cmd, root, env, timeout):
    # The make rule runs under a trusted, fixed recipe. Bound its subprocess tree.
    import signal
    with (root/'command.log').open('w+b') as log:
        p = subprocess.Popen(cmd,cwd=root,env=env,start_new_session=True,
                             stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT)
        try:
            code = p.wait(timeout)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid,signal.SIGKILL)
            p.wait()
            return None,b''
        if log.tell() > 8192:
            log.seek(-8192,os.SEEK_END)
            return code,b'[truncated] '+log.read()
        log.seek(0)
        return code,log.read()


def trial(inputs, version, label, cc, make, flags, link, env, timeout):
    row = dict(stage='build',status='ERROR',test=label,source=sha(inputs[version]),
               test_source=sha(inputs['tests'][label]))
    with tempfile.TemporaryDirectory(prefix='aura-c-') as tmp:
        root = Path(tmp)
        files = {'Makefile': inputs['makefile'], 'module.c':inputs[version],
                 'test.c':inputs['tests'][label], inputs['config']['header']:inputs['header']}
        for name, data in files.items():
            (root/name).write_bytes(data)
        cmd = [make,'-B','CC='+cc,'FLAGS='+flags,'LFLAGS='+link,'probe']
        code, log = _run(cmd, root, env, timeout)
        row.update(build_exit=code,build_log=log.decode(errors='replace'))
        if code is None:
            return dict(row,status='TIMEOUT')
        if code:
            return row
        for name in ('module.o','test.o','probe'):
            path = root/name
            if not path.is_file() or path.stat().st_size==0:
                return dict(row,reason='missing output '+name)
            row[name] = sha(path.read_bytes())
        row['stage'] = 'runtime'
        code, data = _run(['./probe'],root,env,timeout)
        row.update(runtime_exit=code,runtime_log=data.decode(errors='replace'))
        if code is None:
            return dict(row,status='TIMEOUT')
        row.update(interpret(data,code,inputs['config']['tests'][label]))
    return row


def qualify(project, candidate, *, builder, reviewer, compiler='cc', sanitize=False, timeout=15):
    require(builder.strip() and reviewer.strip() and builder.strip().casefold()!=reviewer.strip().casefold(),
            'independent reviewer required')
    require(type(timeout) is int and 1<=timeout<=300, 'invalid timeout')
    require(re.fullmatch(r'[a-zA-Z0-9_][a-zA-Z0-9_+.-]*',compiler), 'use a compiler name on PATH')
    inputs = snapshot(project,candidate)
    cc, make = shutil.which(compiler),shutil.which('make')
    require(cc and make,'C toolchain unavailable. Install make and a C17 compiler.')
    require(all(re.fullmatch(r'[/a-zA-Z0-9_+.-]+',p) for p in (cc,make)),
            'use a toolchain directory without spaces or shell metacharacters')
    env = {'PATH':os.defpath, 'LC_ALL':'C'}
    def version(*cmd):
        return subprocess.check_output(cmd,env=env,timeout=timeout,
                                       stderr=subprocess.STDOUT,text=True).splitlines()[0]
    flags = '-std=c17 -Wall -Wextra -Werror -pedantic'
    matrix = {'debug':(flags+' -O0 -fsigned-char -DNDEBUG',''),
              'optimised':(flags+' -O2 -funsigned-char','')}
    if sanitize:
        instrumentation = '-fsanitize=address,undefined -fno-sanitize-recover=all'
        matrix['sanitised']=(flags+' -O1 -fno-omit-frame-pointer -fno-pie '+instrumentation,
                             instrumentation+' -no-pie')
        env['ASAN_OPTIONS']='detect_leaks=0'
    result = dict(status='PASS',builder=builder,reviewer=reviewer,toolchain=version(cc,'--version'),
                  compiler=cc,target=version(cc,'-dumpmachine'),make=version(make,'--version'),
                  manifest=inputs['manifest'],header=sha(inputs['header']),recipe=sha(inputs['makefile']),
                  baseline=sha(inputs['baseline']),candidate=sha(inputs['candidate']),
                  leak_check='NOT_TESTED',profiles={})
    for key,(options,link) in matrix.items():
        profile = dict(flags=options,link_flags=link,baseline=[],candidate=[])
        result['profiles'][key] = profile
        for part in ('baseline','candidate'):
            for name in inputs['tests']:
                row = trial(inputs,part,name,cc,make,options,link,env,timeout)
                profile[part].append(row)
        valid_baseline = (all(t['status'] in ('PASS','FAIL') for t in profile['baseline']) and
                          any(t['test'].startswith('public/') and t['status']=='FAIL'
                              for t in profile['baseline']))
        statuses = {t['status'] for t in profile['candidate']}
        profile['status'] = ('BLOCKED' if not valid_baseline else
                             next(k for k in ('TIMEOUT','ERROR','FAIL','PASS') if k in statuses))
        if profile['status']!='PASS' and result['status']=='PASS':
            result.update(status=profile['status'], first_issue=key)
    return result
