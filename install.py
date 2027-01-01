"""Offline, project-local install using Python venv and the bundled wheel."""
import argparse
import importlib.util
from pathlib import Path
import shlex
import subprocess
import sys
import venv


def install():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--venv', type=Path, help='directory for the isolated environment')
    args = parser.parse_args()
    if sys.version_info < (3,11) or sys.platform=='win32':
        raise SystemExit('Use Python 3.11+ on Linux, macOS or WSL.')
    source = Path(__file__).resolve().parent
    target = (args.venv or source/'.aura-venv').expanduser().absolute()
    wheels = list((source/'dist').glob('aura_engineering_fresh-*-py3-none-any.whl'))
    if len(wheels)!=1:
        raise SystemExit('Expected one release wheel in dist/. For a Git checkout use python3 -m aura or pip install .')
    marker = target/'.aura-environment'
    if target.exists() and (not target.is_dir() or
                            (any(target.iterdir()) and not marker.is_file())):
        raise SystemExit('Choose a new --venv directory. Existing contents were left alone.')
    if importlib.util.find_spec('ensurepip') is None:
        raise SystemExit('This Python lacks ensurepip. On Debian install the matching python3-venv '
                         'package, or use python3 -B -m aura from the project root without installing.')
    target.mkdir(parents=True,exist_ok=True)
    marker.touch()
    try:
        venv.EnvBuilder(with_pip=True).create(target)
        py = target/'bin/python'
        subprocess.run([str(py),'-I','-m','pip','--isolated','--disable-pip-version-check',
                        'install','--no-deps','--no-index','--force-reinstall',str(wheels[0])],
                       cwd=target,check=True)
        subprocess.run([str(py),'-I','-m','aura','--help'],cwd=target,check=True,
                       stdout=subprocess.DEVNULL)
    except (subprocess.CalledProcessError,OSError,SystemExit) as error:
        raise SystemExit('Installation failed. Check Python venv and pip availability. '
                         'Use python3 -B -m aura from the project root without installing. '
                         + str(error)) from None
    print('Installed in', target)
    command = shlex.quote(str(target/'bin/aura'))
    print('Run',command,'--help')
    print('Optional provider setup',command,'init-config')


if __name__=='__main__':
    install()
