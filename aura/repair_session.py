"""Durable, single-host practice repairs on operator-inspected Python sources only.

The accepted snapshot is the workspace. Proposals run in disposable directories.
Neither a rejected proposal nor recovery writes to the operator's checkout.
"""
from contextlib import closing, contextmanager
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import sqlite3

from . import engineering as eng
from . import verified_findings as findings
from .change import compare_sources
from .engineering import digest, require
from .repair import choose, progress
from .review_store import encode, lease


_ACCEPT = ('BASELINE', 'PARTIAL', 'PUBLIC_PASS')


class _Unverified(ValueError):
    """A controlled reason for stopping, safe to persist without runner output."""


def _measure(job):
    """Two fresh processes must agree on the public evidence, including witnesses."""
    key = findings._key(job, public_details=True)

    def run():
        raw = eng.run_suite(job.files, job.tests, timeout=job.timeout, public_details=True)
        raw.pop('log', None)
        if raw.get('status') == 'TIMEOUT':
            raise _Unverified('TIMEOUT')
        if raw.get('status') == 'ERROR':
            raise _Unverified('TEST_ERROR' if raw.get('error_ids') else 'RUNNER_ERROR')
        try:
            trial = findings._observation(job, key, raw)
            notes = raw['observations']
            require(isinstance(notes, list) and all(
                set(n) == {'test', 'kind', 'detail'} and all(type(v) is str for v in n.values())
                and n['kind'] and len(n['detail']) <= 140 for n in notes)
                and sorted(n['test'] for n in notes) == list(trial.failed), 'missing witness')
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise _Unverified('INVALID_EVIDENCE') from exc
        return raw

    result = run()
    if result != run() or findings._key(job, public_details=True) != key:
        raise _Unverified('REPLAY_MISMATCH')
    return result


def _write(db, plan, rows):
    """Commit the newest slot and the digest of the entire ordered history together."""
    with db:
        db.execute('INSERT OR REPLACE INTO attempts VALUES (?, ?)', (len(rows), encode(rows[-1])))
        db.execute('UPDATE session SET seal=?', (digest([plan, rows]),))


def _best(rows):
    return next(row for row in reversed(rows) if row['outcome'] in _ACCEPT)


def _action(rows, remaining):
    last = rows[-1]
    state = last['outcome']
    if state == 'UNVERIFIED':
        return 'ESCALATE'
    if state == 'INTERRUPTED':
        return 'NEW_PROPOSAL' if remaining else 'ESCALATE'
    if state == 'BASELINE':
        return 'TARGET_REMAINING'
    if last.get('repeats_failure_of'):
        return 'ESCALATE'
    return choose(last, remaining=remaining)


class RepairSession:
    """Reopen with the same original PracticeJob, component test IDs and attempt limit."""

    def __init__(self, home, job, *, components, limit=1):
        self.home = Path(home)
        self.job = deepcopy(job)
        self.components = deepcopy(components)
        self.limit = limit
        require(type(limit) is int and 1 <= limit <= 16, 'invalid practice limit')
        require(isinstance(components, dict) and components.keys() <= job.files.keys() and
                all(isinstance(ids, (list, tuple)) and ids and set(ids) <= set(job.inventory)
                    for ids in components.values()), 'invalid component checks')
        self.plan = self._identity()

    def _identity(self):
        key = findings._key(self.job, public_details=True)
        policy = [Path(__file__).with_name(name + '.py').read_text(encoding='utf-8')
                  for name in ('repair_session', 'repair', 'audit', 'change',
                               'engineering', 'verified_findings')]
        return digest(['practice-repair-v1', key, self.components, self.limit, policy])

    def start(self):
        """Create once, only for a reproducible public failure."""
        require(self._identity() == self.plan, 'changed plan')
        self.home.mkdir(mode=0o700)
        raw = _measure(self.job)
        require(raw['failed_ids'], 'no failing baseline')
        rows = [dict(ticket='baseline', base=None, files=self.job.files,
                     public=raw, outcome='BASELINE')]
        with closing(sqlite3.connect(self.home / 'repair.sqlite3')) as db:
            db.execute('CREATE TABLE attempts (slot INTEGER PRIMARY KEY, body TEXT NOT NULL)')
            db.execute('CREATE TABLE session (seal TEXT)')
            db.execute('INSERT INTO session VALUES (NULL)')
            _write(db, self.plan, rows)
        return self._view(rows)

    @contextmanager
    def _open(self):
        # The lease covers both commits AND the measurement between them. A live
        # writer must never be mistaken for a dead one by a second coordinator.
        require(self.plan == self._identity(), 'changed plan')
        with lease(self.home, 'repair') as owned:
            require(owned, 'repair in progress')
            uri = (self.home / 'repair.sqlite3').resolve().as_uri() + '?mode=rw'
            with closing(sqlite3.connect(uri, uri=True)) as db:
                rows = []
                for slot, body in db.execute('SELECT slot, body FROM attempts ORDER BY slot'):
                    require(slot == len(rows) + 1, 'missing attempt')
                    rows.append(json.loads(body, object_pairs_hook=eng.unique_object))
                require(rows and db.execute('SELECT seal FROM session').fetchall() ==
                        [(digest([self.plan, rows]),)], 'changed plan or damaged journal')
                if rows[-1]['outcome'] == 'PENDING':
                    rows[-1]['outcome'] = 'INTERRUPTED'
                    _write(db, self.plan, rows)
                yield db, rows

    def _view(self, rows):
        active = _best(rows)
        failed = active['public']['failed_ids']
        locked = sorted(name for name, ids in self.components.items() if set(ids).isdisjoint(failed))
        remaining = self.limit - (len(rows) - 1)
        return dict(files=deepcopy(active['files']), revision=digest(active['files']),
                    failed=failed, protected=locked, remaining=remaining,
                    next_action=_action(rows, remaining),
                    history=[{k: v for k, v in r.items() if k != 'files'} for r in rows])

    def current(self):
        """Recover abandoned work once. Read the last accepted sources and failure evidence."""
        with self._open() as (_, rows):
            return self._view(rows)

    def checkpoint(self, ticket):
        """Read an earlier accepted tree without moving the head or refunding attempts."""
        with self._open() as (_, rows):
            for row in rows:
                if row['ticket'] == ticket and row['outcome'] in _ACCEPT:
                    return row['files']
            raise ValueError('no accepted checkpoint for ticket')

    def attempt(self, ticket, base, files):
        """Stage one complete, trusted project. No provider, automatic retry or approval."""
        files = deepcopy(files)
        with self._open() as (db, rows):
            current = self._view(rows)
            require(type(ticket) is str and ticket.strip() and len(ticket) <= 128 and
                    all(r['ticket'] != ticket for r in rows), 'invalid or spent ticket')
            require(base == current['revision'], 'stale base')
            require(current['next_action'] not in ('ESCALATE', 'INDEPENDENT_REVIEW'),
                    'session closed')
            eng.check_sources(files)
            delta = compare_sources(current['files'], files)
            require(delta['kind'] != 'INVALID', 'invalid source or scope')
            require(all(files[k] == current['files'][k] for k in current['protected']),
                    'protected component changed')
            for prior in rows:
                kind = compare_sources(prior['files'], files)['kind']
                require(kind == 'CHANGED', f"{kind} repeat of {prior['ticket']}")

            row = dict(ticket=ticket, base=base, files=files, outcome='PENDING',
                       changed=sorted(k for k, v in delta['files'].items() if v != 'IDENTICAL'))
            rows.append(row)
            _write(db, self.plan, rows)  # Spend before execution, including on process death.
            try:
                raw = _measure(replace(self.job, files=files))
                require(self._identity() == self.plan, 'changed plan')
                report = progress(_best(rows), dict(files=files, public=raw),
                                  control=rows[0]['public'])
            except _Unverified as exc:
                row.update(outcome='UNVERIFIED', reason=str(exc))
            except OSError:
                row.update(outcome='UNVERIFIED', reason='RUNNER_IO')
            except (ValueError, KeyError, TypeError):
                row.update(outcome='UNVERIFIED', reason='INVALID_EVIDENCE')
            else:
                row.update(public=raw, outcome=report['outcome'], fixed=report['fixed'],
                           regressed=report['regressed'])
                # Different edits can stall on the same failed cases. Escalate
                # the second occurrence, even if another failure intervened.
                if row['outcome'] in ('NO_PROGRESS', 'REGRESSION'):
                    for earlier in rows[:-1]:
                        if (earlier['base'] == base and earlier['outcome'] == row['outcome']
                                and earlier['public']['failed_ids'] == raw['failed_ids']):
                            row['repeats_failure_of'] = earlier['ticket']
                            break
            _write(db, self.plan, rows)  # Only a strict improvement changes _best.
            return self._view(rows)
