"""Single-host journal for one approved batch of read-only Ollama reviews."""
from contextlib import contextmanager
from dataclasses import asdict
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time

from .engineering import digest, require
from .providers import _decode, _ollama_name
from .watchdog import Limits, due, tripped, TIMEOUTS

OPEN = ('PENDING', 'RUNNING', 'BUFFERED')
SCHEMA = """
CREATE TABLE config (port INTEGER, limits TEXT, plan TEXT);
CREATE TABLE jobs (id TEXT PRIMARY KEY, identity TEXT UNIQUE, request BLOB, state TEXT);
CREATE TABLE attempts (id TEXT PRIMARY KEY, identity TEXT UNIQUE, at REAL, origin TEXT);
CREATE TABLE frames (id TEXT, seq INTEGER, at REAL, data TEXT, PRIMARY KEY(id,seq));
CREATE TABLE events (id TEXT, at REAL, utc REAL, pid INTEGER, kind TEXT, data TEXT);
"""
def encode(x):
    return json.dumps(x, sort_keys=True, separators=(',', ':'), allow_nan=False)


def sha(body):
    return hashlib.sha256(body).hexdigest()


def boot():
    # Monotonic clocks are meaningful only across processes on the same boot.
    p = Path('/proc/sys/kernel/random/boot_id')
    if p.exists():
        return p.read_text().strip()
    import subprocess
    return subprocess.check_output(['sysctl', '-n', 'kern.boottime'], text=True).strip()


@contextmanager
def lease(home, role):
    """A released process lock never gives back a spent model attempt."""
    with (Path(home)/(role + '.lock')).open('a+b') as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True


def event(con, key, kind, **data):
    con.execute('INSERT INTO events VALUES(?,?,?,?,?,?)',
                (key, time.monotonic(), time.time(), os.getpid(), kind, encode(data)))


def create(home, requests, port, *, limits=Limits(), previous=None):
    """Create once. Historical reservations are tombstones, never retryable."""
    home = Path(home)
    previous = previous or {}
    require(type(port) is int and 0 < port < 65536 and isinstance(limits, Limits)
            and limits.heartbeat < limits.stale, 'invalid local profile')
    require(type(requests) is dict and requests and set(previous) <= requests.keys(), 'invalid batch')
    from .ollama_stream import _request
    rows = []
    for key, body in requests.items():
        require(type(key) is str and key.strip() and type(body) is bytes, 'invalid request')
        _request(body)
        spec = _decode(body)
        require(spec.get('stream') is True and type(spec.get('model')) is str
                and spec['model'] and not spec['model'].endswith((':cloud', '-cloud'))
                and not any(k in spec for k in ('remote_host', 'remote_model', 'tools')),
                'local streaming review required')
        # Names, timestamps, generation limits and indentation cannot buy a repeat.
        require(isinstance(spec.get('messages'), list) and spec['messages'], 'missing messages')
        identity = digest([_ollama_name(spec['model']), spec['messages']])
        status = previous.get(key, 'PENDING')
        require(status in TIMEOUTS | {'INTERRUPTED','PENDING'}, 'bad previous status')
        data = dict(status=status, sha256=sha(body), dispatched=False, launches=0,
                    cursor=0, count=0, last_frame=None, first_answer=None)
        rows.append((key, identity, body, encode(data)))
    require(len({r[1] for r in rows}) == len(rows), 'duplicate assignment')
    home.mkdir(mode=0o700, exist_ok=False)
    con = sqlite3.connect(home/'reviews.db')
    try:
        con.execute('PRAGMA synchronous=FULL')
        con.executescript(SCHEMA)
        with con:
            con.execute('INSERT INTO config VALUES(?,?,?)',
                        (port, encode(asdict(limits)), digest([[k,sha(b)] for k,_,b,_ in rows])))
            con.executemany('INSERT INTO jobs VALUES(?,?,?,?)', rows)
            for key, identity, _, raw in rows:
                status = _decode(raw)['status']
                if status != 'PENDING':
                    con.execute('INSERT INTO attempts VALUES(?,?,?,?)',
                                (key,identity,time.monotonic(),'prior'))
                event(con,key,'IMPORTED' if status!='PENDING' else 'ENQUEUED',status=status)
    finally:
        con.close()


class Store:
    def __init__(self, home):
        self.home = Path(home).resolve()
        path = self.home/'reviews.db'
        self.db = sqlite3.connect(path.as_uri()+'?mode=rw',uri=True,timeout=5)
        self.db.execute('PRAGMA synchronous=FULL')
        self.port, policy, plan = self.db.execute('SELECT * FROM config').fetchone()
        self.limits = Limits(**_decode(policy))
        self.boot = boot()
        self.requests = dict(self.db.execute('SELECT id,request FROM jobs ORDER BY rowid'))
        require(digest([[k,sha(b)] for k,b in self.requests.items()]) == plan, 'request changed')

    def read(self, key):
        raw, = self.db.execute('SELECT state FROM jobs WHERE id=?',(key,)).fetchone()
        return _decode(raw)

    @contextmanager
    def edit(self, key):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            job = self.read(key)
            before = encode(job)
            require(sha(self.requests[key]) == job['sha256'], 'request identity changed')
            now = time.monotonic()
            if job['status']=='RUNNING':
                deadline, reason = due(self.limits, start=job['start'], heartbeat=job['heartbeat'],
                                       last_frame=job['last_frame'], first_answer=job['first_answer'])
                if job['boot'] != self.boot or now < job['start']:
                    job['status']='INTERRUPTED'
                elif now >= deadline:
                    job['status']=reason
            yield job, now
            if encode(job) != before:
                if job['status'] not in OPEN:
                    job['end'] = time.monotonic()
                    event(self.db,key,'CLOSED',status=job['status'])
                self.db.execute('UPDATE jobs SET state=? WHERE id=?',(encode(job),key))

    def spend(self, key):
        with self.edit(key) as (job, now):
            if job['status'] != 'RUNNING' or job['dispatched']:
                return False
            # The unique row and the dispatch intent commit before any I/O.
            self.db.execute("INSERT INTO attempts SELECT id,identity,?,'current' FROM jobs WHERE id=?",
                            (now,key))
            job.update(dispatched=True,transport_pid=os.getpid())
            event(self.db,key,'DISPATCH',sha256=job['sha256'])
            return True

    def next_job(self):
        recent = []
        for key in self.requests:
            status=self.read(key)['status']
            if status in OPEN:
                if status=='PENDING' and tripped(self.limits,recent):
                    return None, 'CIRCUIT_OPEN'
                return key, status
            recent.append(status)
        return None,'FINISHED'

    def snapshot(self):
        with self.db:
            self.db.execute('BEGIN')
            return dict(status=self.next_job()[1], policy=asdict(self.limits),
                        jobs={k:self.read(k) for k in self.requests},
                        attempts=dict(self.db.execute('SELECT id,origin FROM attempts')),
                        events=[dict(id=k,at=t,utc=u,pid=p,kind=e,**_decode(d))
                                for k,t,u,p,e,d in self.db.execute('SELECT * FROM events ORDER BY rowid')])
