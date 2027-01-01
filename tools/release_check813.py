"""Read-only, offline continuity check for the custodian's four-stage JSON map.

Run python3 -B -m tools.release_check813 PATH with an explicit private file.
This is not the single-stage operator release. A match never grants permission,
authorizes spending, transmits a request or changes a release.
"""
from hashlib import sha256
from hmac import compare_digest
import json
import os
from pathlib import Path
import re
import stat
import sys

from tools import dispatch813

_LIMIT = 4096


class Refused(Exception):
    """Only fixed, safe diagnostics may be raised here."""


def _object(pairs):
    out = dict(pairs)
    if len(out) != len(pairs):
        raise Refused('duplicate JSON field')
    return out


def _private_file(path):
    # Open each component relative to its already opened parent. Never follow links.
    p = Path(path)
    if not p.name or p.name == '..':
        raise Refused('expected a private regular file')
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    directory = os.open(p.anchor or '.', flags | os.O_DIRECTORY)
    try:
        for part in p.parts[bool(p.anchor):-1]:
            child = os.open(part, flags | os.O_DIRECTORY, dir_fd=directory)
            os.close(directory)
            directory = child
        fd = os.open(p.name, flags, dir_fd=directory)
    finally:
        os.close(directory)
    try:
        meta = os.fstat(fd)
        if (not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1 or
                meta.st_uid != os.geteuid() or stat.S_IMODE(meta.st_mode) not in (0o400, 0o600)):
            raise Refused('require a private, owned regular file, mode 0400 or 0600, without links')
        raw = os.read(fd, _LIMIT + 1)
        if len(raw) > _LIMIT or len(raw) != meta.st_size:
            raise Refused('oversized or incomplete file')
        return raw
    finally:
        os.close(fd)


def check(path):
    """Return only fixed stage names and statuses. Never return supplied values."""
    try:
        data = json.loads(_private_file(path).decode('utf-8'), object_pairs_hook=_object)
    except FileNotFoundError:
        raise Refused('file or parent missing') from None
    except OSError:
        raise Refused('path unreadable or contains a symbolic link') from None
    except (ValueError, RecursionError):
        raise Refused('invalid UTF-8 JSON') from None
    expected = dispatch813.RELEASES
    if type(data) is not dict or set(data) - set(expected):
        raise Refused('expected only the four known stage names')
    result = {}
    for stage, pin in expected.items():
        token = data.get(stage)
        if stage not in data:
            status = 'MISSING'
        elif type(token) is not str or not re.fullmatch('[0-9a-f]{48}', token):
            status = 'MALFORMED'
        elif list(data.values()).count(token) != 1:
            status = 'DUPLICATE'
        elif compare_digest(sha256(token.encode('ascii')).hexdigest(), pin):
            status = 'MATCH'
        else:
            status = 'MISMATCH'
        result[stage] = status
    return result


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print('Usage: python3 -B -m tools.release_check813 PATH', file=sys.stderr)
        return 2
    try:
        statuses = check(args[0])
    except Refused as exc:
        print('HOLD', exc, file=sys.stderr)
        return 2
    for stage, status in statuses.items():
        print(stage, status)
    return 0 if all(s == 'MATCH' for s in statuses.values()) else 1


if __name__ == '__main__':
    raise SystemExit(main())
