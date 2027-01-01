"""Admit cooperating provider calls across missions on one trusted POSIX host."""
from contextlib import ExitStack, contextmanager
import fcntl
import os
from pathlib import Path
import re
import stat

from .engineering import digest, require


class ResourceBusy(ValueError):
    """No pickup has been made. The existing reservation may still be usable."""


def validate(record):
    require(isinstance(record, dict) and record.keys() == {'name', 'slots'}
            and isinstance(record['name'], str)
            and re.fullmatch(r'[a-z][a-z0-9_-]{0,63}', record['name'])
            and type(record['slots']) is int and 1 <= record['slots'] <= 4,
            'expected a shared resource name and 1..4 slots')


def _directory():
    # All cooperating jobs must see the same location, even with different
    # working directories, per-run temporary directories or virtual environments.
    root = Path('/tmp') / ('teamwright-resources-' + str(os.geteuid()))
    root.mkdir(mode=0o700, exist_ok=True)
    meta = root.lstat()
    require(stat.S_ISDIR(meta.st_mode) and meta.st_uid == os.geteuid()
            and not meta.st_mode & 0o077, 'expected a private resource directory')
    return root


@contextmanager
def _file(path):
    # Never unlink an active or idle lock file. The stable inode is the identity.
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        meta = os.fstat(fd)
        require(stat.S_ISREG(meta.st_mode) and meta.st_uid == os.geteuid()
                and not meta.st_mode & 0o077, 'expected a private resource lock')
        yield fd
    finally:
        os.close(fd)


def _acquire(fd):
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False


@contextmanager
def guard(record):
    """Reserve a device slot until close or process exit. Idle files carry no state."""
    validate(record)
    root, name, slots = _directory(), record['name'], record['slots']
    # The brief enrolment lock serialises checking other limits and claiming a
    # slot. The provider never runs under it. Counting active slot files instead
    # of persisting a counter makes termination safe without a cleanup daemon.
    with ExitStack() as occupied:
        with _file(root / (name + '.gate')) as gate:
            fcntl.flock(gate, fcntl.LOCK_EX)
            for limit in range(1, 5):
                if limit == slots:
                    continue
                for i in range(limit):
                    with _file(root / f'{name}.{limit}.{i}') as other:
                        if not _acquire(other):
                            raise ResourceBusy('shared resource active with a different limit')
            for i in range(slots):
                fd = occupied.enter_context(_file(root / f'{name}.{slots}.{i}'))
                if _acquire(fd):
                    break
            else:
                raise ResourceBusy('shared resource busy before pickup')
        yield


@contextmanager
def admission(policy, profile):
    """A member can make one request at a time within the same project."""
    if policy is None:
        yield
        return
    require(profile in policy['roster'], 'expected an approved roster member')
    key = digest([policy['project_id'], profile.casefold()])
    with _file(_directory() / ('member.' + key)) as member:
        if not _acquire(member):
            raise ResourceBusy('project member busy before pickup')
        if 'resource' in policy:
            with guard(policy['resource']):
                yield
        else:
            yield
