"""Local operator-mediated task capabilities. Not an OS or network security boundary.

Only the trusted coordinator may invoke issue/revoke or access the operator files.
The delegated path accepts a secret capability, and has only two allowlisted actions.
"""
import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import sqlite3
import stat
import time

from .engineering import require
from .hierarchy import managed_tasks
from .intake import ensure_current
from .queue import Queue


def _key(token):
    require(isinstance(token, str) and len(token) == 64
            and all(c in '0123456789abcdef' for c in token), 'invalid task capability')
    return sha256(token.encode('ascii')).hexdigest()


class Delegations:
    def __init__(self, run, *, clock=time.time):
        self.run = Path(run).resolve()
        self.path = self.run / 'delegation-grants.sqlite3'
        self.clock = clock

    @contextmanager
    def _db(self, *, create=False):
        if create:
            try:
                fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:
                pass
            else:
                os.close(fd)
        info = self.path.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                and not info.st_mode & 0o077, 'requires a private operator grant store')
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                db.execute('BEGIN IMMEDIATE')
                if create:
                    db.execute("""CREATE TABLE IF NOT EXISTS grants (
                        id TEXT PRIMARY KEY, mission TEXT NOT NULL, plan TEXT NOT NULL,
                        manager TEXT NOT NULL, task TEXT NOT NULL, dispatch INTEGER NOT NULL,
                        until REAL NOT NULL, revoked INTEGER NOT NULL DEFAULT 0)""")
                yield db
        finally:
            db.close()

    def _state(self):
        state = Queue(self.run/'run.db').snapshot()
        scope = state['plan'].get('scope', {})
        require(state['state'] == 'OPEN' and scope.get('status') == 'ACCEPTED'
                and scope.get('approval') == 'explicit', 'no current accepted mission')
        ensure_current(self.run, state)
        return state

    def issue(self, manager, task, *, allow_dispatch=False, seconds=300):
        """Owner-only local action. The returned token is the sole delegated secret."""
        require(type(allow_dispatch) is bool, 'explicit dispatch decision required')
        require(type(seconds) is int and 0 < seconds <= 3600, 'invalid grant duration')
        with self._db(create=True) as db:
            state = self._state()
            require(task in managed_tasks(state['plan']['scope'], manager), 'task outside manager scope')
            token = secrets.token_hex(32)
            db.execute('INSERT INTO grants VALUES(?,?,?,?,?,?,?,0)',
                       (_key(token), state['id'], state['plan_id'], manager, task,
                        int(allow_dispatch), self.clock()+seconds))
        return token

    def revoke(self, token):
        """Owner-only action. Revocation and delegated operations serialize."""
        with self._db() as db:
            changed = db.execute('UPDATE grants SET revoked=1 WHERE id=? AND revoked=0', (_key(token),))
            require(changed.rowcount == 1, 'unknown or revoked delegation')

    def use(self, token, action, task):
        require(action in ('view', 'dispatch'), 'delegated action denied')
        with self._db() as db:
            row = db.execute('SELECT * FROM grants WHERE id=?', (_key(token),)).fetchone()
            require(row is not None and not row['revoked'] and self.clock() < row['until'],
                    'unknown, expired or revoked delegation')
            require(row['task'] == task and (action == 'view' or row['dispatch'] == 1),
                    'delegated task or action denied')
            state = self._state()
            require((row['mission'], row['plan']) == (state['id'], state['plan_id'])
                    and task in managed_tasks(state['plan']['scope'], row['manager']),
                    'stale delegated mission')
            if action == 'dispatch':
                from .manager import dispatch
                dispatch(self.run, manager=row['manager'], only=task, detailed=True)
                # Do not return the existing full-mission operator report to a delegate.
                state = Queue(self.run/'run.db').snapshot()
                require((state['id'], state['plan_id']) == (row['mission'], row['plan']),
                        'mission changed during dispatch')
            item = state['tasks'][task]
            waiting = sum(state['tasks'][dep]['state'] != 'VERIFIED'
                          for dep in state['plan']['jobs'][task]['needs'])
            return dict(task=task, state=item['state'], attempt=item['attempt'],
                        unmet_dependencies=waiting, action=action,
                        authority='TASK_ONLY', approval_granted=False, provider_calls=0)


def _read_token(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and not info.st_mode & 0o077 and info.st_size == 64,
            'use a private token file')
    return path.read_text(encoding='ascii')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    sub = parser.add_subparsers(dest='action', required=True)
    issue = sub.add_parser('issue', help='owner only: issue a new task capability')
    issue.add_argument('manager')
    issue.add_argument('task')
    issue.add_argument('--seconds', type=int, default=300)
    issue.add_argument('--allow-dispatch', action='store_true')
    issue.add_argument('--token-file', type=Path, required=True)
    for action in ('view', 'dispatch', 'revoke'):
        command = sub.add_parser(action)
        if action != 'revoke':
            command.add_argument('task')
        command.add_argument('--token-file', type=Path, required=True)
    args = parser.parse_args(argv)
    service = Delegations(args.run)
    try:
        if args.action == 'issue':
            # Reserve a private destination before creating the grant so a preexisting
            # file cannot consume a capability. Never print bearer material.
            fd = os.open(args.token_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            token = None
            try:
                with os.fdopen(fd, 'w', encoding='ascii') as handle:
                    token = service.issue(args.manager, args.task, allow_dispatch=args.allow_dispatch,
                                          seconds=args.seconds)
                    handle.write(token)
                    handle.flush()
                    os.fsync(handle.fileno())
            except BaseException:
                if token is not None:
                    service.revoke(token)
                args.token_file.unlink(missing_ok=True)
                raise
            result = dict(task=args.task, issued=True, dispatch=args.allow_dispatch)
        else:
            token = _read_token(args.token_file)
            if args.action == 'revoke':
                service.revoke(token)
                result = dict(revoked=True)
            else:
                result = service.use(token, args.action, args.task)
    except (OSError, ValueError, sqlite3.Error, KeyError, TypeError):
        parser.exit(2, 'Scoped action denied or unavailable. Review the local grant and mission.\n')
    print(json.dumps(result, allow_nan=False))


if __name__ == '__main__':
    main()
