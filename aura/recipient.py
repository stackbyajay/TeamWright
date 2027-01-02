"""Recipient-side check of a reviewed TeamWright command ZIP, with independent pins."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import stat
import sys
from zipfile import BadZipFile, ZipFile

from . import application
from .engineering import check_sources, digest, require, unique_object

MAX = 2 << 20
EXTRAS = frozenset(('README.md','sample.in','expected.out','examples.json','check_delivery.py','manifest.json'))


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _json(raw):
    return json.loads(raw, object_pairs_hook=unique_object)


def _bytes(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= MAX,
            'expected a bounded regular file')
    raw = path.read_bytes()
    require(len(raw) <= MAX, 'file too large')
    return raw


def _contract(app):
    require(isinstance(app, dict) and isinstance(app.get('entrypoint'), str) and
            re.fullmatch(r'[a-zA-Z][a-zA-Z0-9_]*\.py', app['entrypoint']), 'invalid entrypoint')
    entry = app['entrypoint'][:-3]
    application.describe({'application':app,'deliverables':['result']},
                         {'owner':{'module':entry,'outputs':['result']}})


def inspect(payload, request):
    """Do not import or execute a member of the archive during inspection."""
    require(isinstance(request, dict) and set(request)=={'archive_sha256','source','contract','recipient_cases'},
            'expected independent archive pin, source pin, contract and recipient cases')
    require(all(isinstance(request[k],str) and re.fullmatch('[0-9a-f]{64}',request[k])
                for k in ('archive_sha256','source')), 'full SHA-256 pins required')
    require(len(payload)<=MAX and _sha(payload)==request['archive_sha256'], 'archive digest differs')
    app=request['contract']
    _contract(app)
    private=dict(app,cases=request['recipient_cases'])
    _contract(private)
    require(not {c['input'] for c in app['cases']} & {c['input'] for c in private['cases']},
            'recipient inputs must be independent of bundled examples')
    with ZipFile(io.BytesIO(payload)) as z:
        infos=z.infolist()
        names=[m.filename for m in infos]
        require(7<=len(names)<=38 and len(set(names))==len(names) and EXTRAS<=set(names),
                'missing, extra or duplicate ZIP members')
        require(sum(m.file_size for m in infos)<=MAX and all(
            re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*\.[A-Za-z]+',m.filename)
            and not m.is_dir() and not m.flag_bits & 1
            and stat.S_IFMT(m.external_attr>>16) in (0,stat.S_IFREG) for m in infos),
            'unsafe ZIP member or expanded size')
        files={m.filename:z.read(m) for m in infos}
    source={n:raw.decode('utf8') for n,raw in files.items() if n not in EXTRAS}
    check_sources(source)
    require(app['entrypoint'] in source and not {n[:-3] for n in source}&sys.stdlib_module_names,
            'missing entrypoint or standard library shadow')
    require(digest(source)==request['source'], 'reviewed source digest differs')
    manifest=_json(files['manifest.json'])
    bundled=_json(files['examples.json'])
    checks={n:_sha(v) for n,v in files.items() if n!='manifest.json'}
    require(isinstance(manifest,dict) and manifest.get('sha256')==checks
            and manifest.get('status')=='READY_FOR_REVIEW' and manifest.get('audit')=='PASS'
            and manifest.get('entrypoint')==app['entrypoint'] and manifest.get('source')==digest(source)
            and manifest.get('contract')==digest(app) and bundled==app
            and type(manifest.get('test_methods')) is int and manifest['test_methods']>0
            and type(manifest.get('command_runs')) is int and manifest['command_runs']==2*len(app['cases']),
            'inconsistent delivery manifest')
    require(files['check_delivery.py']==Path(application.__file__).with_name('application_checks.py').read_bytes(),
            'bundled checker differs from installed checker')
    sample=next(c for c in app['cases'] if c['output'] is not None)
    require(files['sample.in']==sample['input'].encode() and files['expected.out']==sample['output'].encode(),
            'sample differs from independent contract')
    # Exact production archive format also binds the README commands and metadata.
    require(payload==application._bundle(app,source,{k:v for k,v in manifest.items() if k!='sha256'}),
            'archive differs from reviewed packaging format')
    return source


def verify(archive, request, *, trusted=False):
    """Replay both public and independent recipient commands inside existing sandbox."""
    require(trusted is True, 'explicit reviewed-code authorization required')
    raw=_bytes(Path(archive))
    source=inspect(raw,request)
    entry=request['contract']['entrypoint']
    groups={'public':request['contract']['cases'],'recipient':request['recipient_cases']}
    counts={}
    for group,cases in groups.items():
        for case in cases:
            expected=None if case['output'] is None else case['output'].encode()
            for existing in (False,True):
                actual=application._run(source,entry,case,existing=existing)
                require(actual==expected,f'{group} command failed: {case["name"]} (existing={existing})')
        counts[group]=2*len(cases)
    require(_bytes(Path(archive))==raw,'archive changed during recipient check')
    return dict(status='PASS',source=request['source'],archive_sha256=request['archive_sha256'],
                contract=digest(request['contract']),command_runs=counts)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    parser.add_argument('expected',type=Path,help='independently obtained pins, contract, and recipient cases')
    parser.add_argument('--trusted-code',action='store_true',required=True)
    args=parser.parse_args()
    try:
        print(json.dumps(verify(args.archive,_json(_bytes(args.expected)),trusted=args.trusted_code),
                         sort_keys=True))
    except (OSError, ValueError, BadZipFile, RuntimeError, KeyError, TypeError) as exc:
        parser.exit(2, f'Recipient verification held: {exc}\n')


if __name__=='__main__':
    main()
