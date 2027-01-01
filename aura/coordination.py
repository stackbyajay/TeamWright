"""Queue manually correlated readiness replies. No mail transport or execution."""
import argparse
from contextlib import closing, contextmanager
import json
from pathlib import Path
import re
import sqlite3

from .engineering import digest, require
from .routing import _hex, _label


def _job(job):
    require(isinstance(job, str) and re.fullmatch('tw-ready-[a-z0-9-]{1,48}', job),
            'expected a tw-ready- job identifier')


def _identifier(value):
    require(isinstance(value, str) and re.fullmatch('[a-zA-Z0-9_-]{1,128}', value),
            'use the exact mailbox thread or message identifier')
    return digest(value)


def _route(job, thread, parent, sender):
    _job(job)
    require(isinstance(sender, str) and len(sender) <= 254 and
            re.fullmatch(r'[A-Za-z0-9_+.-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}', sender),
            'expected a bare sender address')
    return job, _identifier(thread), _identifier(parent), digest(sender.lower())


@contextmanager
def _store(path, create=False):
    uri = Path(path).resolve().as_uri() + ('?mode=rwc' if create else '?mode=rw')
    with closing(sqlite3.connect(uri, uri=True, timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute('BEGIN IMMEDIATE')
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not tables and create:
            db.execute('CREATE TABLE readiness_v1('
                       'job TEXT PRIMARY KEY, thread TEXT UNIQUE, parent TEXT UNIQUE, '
                       'sender TEXT, executor TEXT, reviewer TEXT, binding TEXT, '
                       'message TEXT UNIQUE, body_sha256 TEXT, evidence TEXT, '
                       'ack TEXT, conflict TEXT, state_digest TEXT)')
        else:
            require(tables == {'readiness_v1'}, 'use a dedicated readiness ledger')
        yield db


def _fetch(db, job):
    _job(job)
    row = db.execute('SELECT * FROM readiness_v1 WHERE job=?', (job,)).fetchone()
    require(row is not None, 'unknown readiness job')
    return row


def _active(db, job):
    row = _fetch(db, job)
    require(row['state_digest'] == digest(row[:-1]), 'readiness record changed')
    return row


def _save(db, job, event):
    # Only called inside the write transaction, after checking the prior state.
    checksum = digest(_fetch(db, job)[:-1])
    db.execute('UPDATE readiness_v1 SET state_digest=? WHERE job=?', (checksum, job))
    return _report(_active(db, job), event)


def _conflicts(row):
    return json.loads(row['conflict']) if row['conflict'] is not None else []


def _report(row, event):
    state = ('CONFLICT' if row['conflict'] is not None else
             'ACKNOWLEDGED' if row['ack'] else
             'AWAITING_REVIEW' if row['evidence'] else 'AWAITING_REPLY')
    conflicts = _conflicts(row)
    return dict(job=row['job'], event=event, status=state, reviewer=row['reviewer'],
                evidence=row['evidence'], conflict=conflicts[0][1] if conflicts else None,
                conflict_count=len(conflicts), acknowledgement=row['ack'],
                automatic_delivery_verified=False, authority_granted=False)


def _reserved(db, value, own_job=None):
    for job, in db.execute('SELECT job FROM readiness_v1'):
        row = _active(db, job)
        if value in (row['thread'], row['parent']):
            return True
        if own_job != job and (value == row['message'] or
                               any(value == msg for msg, _ in _conflicts(row))):
            return True
    return False


def pin(path, job, thread, parent, sender, reviewer, *, executor='muse'):
    """Use independently verified outbound details before accepting a reply."""
    route = _route(job, thread, parent, sender)
    require(_label(executor) and _label(reviewer) and
            reviewer.casefold() not in (executor.casefold(), sender.partition('@')[0].lower()),
            'assign a separate reviewer')
    binding = digest(['readiness-v1', *route, executor, reviewer])
    with _store(path, create=True) as db:
        if db.execute('SELECT 1 FROM readiness_v1 WHERE job=?', (job,)).fetchone():
            row = _active(db, job)
            require(row['binding'] == binding, 'existing job has different terms')
            return _report(row, 'UNCHANGED')
        require(not any(_reserved(db, v) for v in route[1:3]), 'thread or parent already used')
        db.execute('INSERT INTO readiness_v1 (job,thread,parent,sender,executor,reviewer,binding) '
                   'VALUES(?,?,?,?,?,?,?)', (*route, executor, reviewer, binding))
        return _save(db, job, 'PINNED')


def receive(path, job, thread, parent, sender, message, body_sha256):
    route = _route(job, thread, parent, sender)
    msg = _identifier(message)
    require(_hex(body_sha256), 'provide only a lowercase SHA-256 body digest')
    with _store(path) as db:
        row = _active(db, job)
        require(row[:4] == route, 'sender, thread or parent mismatch')
        evidence = digest([row['binding'], msg, body_sha256])
        conflicts = _conflicts(row)
        if row['evidence'] == evidence or [msg, evidence] in conflicts:
            return _report(row, 'DUPLICATE')
        require(not _reserved(db, msg, job), 'message identifier already bound')
        if row['evidence'] is not None:
            # Preserve both the first delivery and its review, even on a late conflict.
            conflicts.append([msg, evidence])
            db.execute('UPDATE readiness_v1 SET conflict=? WHERE job=?', (json.dumps(conflicts), job))
            return _save(db, job, 'CONFLICT')
        db.execute('UPDATE readiness_v1 SET message=?,body_sha256=?,evidence=? WHERE job=?',
                   (msg, body_sha256, evidence, job))
        return _save(db, job, 'QUEUED')


def acknowledge(path, job, reviewer, evidence):
    """Record review of this exact receipt only. No inference or spending rights."""
    with _store(path) as db:
        row = _active(db, job)
        require(row['conflict'] is None and row['reviewer'] == reviewer and
                _hex(evidence) and row['evidence'] == evidence, 'need matching uncontested evidence and reviewer')
        if row['ack']:
            return _report(row, 'UNCHANGED')
        db.execute('UPDATE readiness_v1 SET ack=? WHERE job=?', (digest([reviewer, evidence]), job))
        return _save(db, job, 'ACKNOWLEDGED')


def status(path, job):
    with _store(path) as db:
        return _report(_active(db, job), 'STATUS')


def pending(path):
    with _store(path) as db:
        jobs = [r[0] for r in db.execute('SELECT job FROM readiness_v1 ORDER BY rowid')]
        rows = [_report(_active(db, job), 'STATUS') for job in jobs]
        return [r for r in rows if r['status'] != 'ACKNOWLEDGED']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    for name, fn, keys in (
        ('pin', pin, 'job thread parent sender reviewer'),
        ('receive', receive, 'job thread parent sender message body_sha256'),
        ('ack', acknowledge, 'job reviewer evidence'),
        ('status', status, 'job'), ('pending', pending, '')):
        cmd = sub.add_parser(name)
        cmd.set_defaults(fn=fn)
        cmd.add_argument('path', type=Path)
        for field in keys.split():
            cmd.add_argument(field)
        if name == 'pin':
            cmd.add_argument('--executor', default='muse')
    options = vars(parser.parse_args())
    options.pop('command')
    fn = options.pop('fn')
    try:
        report = fn(**options)
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2))
    return int(isinstance(report, dict) and report['status'] == 'CONFLICT')


if __name__ == '__main__':
    raise SystemExit(main())
