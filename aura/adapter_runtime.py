"""Single-host, at-most-once invocation of trusted Python adapters.

The detached owner reserves a call before running any adapter code. A replacement
coordinator may consume a saved answer or observe the original worker. It cannot
reclaim a spent key. Process separation and a clean environment are not a sandbox.
"""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import selectors
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aura.engineering import digest, require, unique_object

MAX_OUTPUT = 1024 * 1024
PULSE = 0.25
STALE = 5
_SCHEMA = """CREATE TABLE IF NOT EXISTS agent_calls (
    key TEXT PRIMARY KEY, fingerprint TEXT NOT NULL,
    role TEXT NOT NULL, agent TEXT NOT NULL, task TEXT NOT NULL,
    pid INTEGER NOT NULL, started REAL NOT NULL, heartbeat REAL NOT NULL,
    timeout INTEGER NOT NULL, status TEXT NOT NULL, output BLOB
)"""


def _connect(db):
    con = sqlite3.connect(Path(db).resolve().as_uri() + '?mode=rw',
                          uri=True, timeout=3, isolation_level=None)
    con.row_factory = sqlite3.Row
    return con


def records(db):
    """Return call metadata in claim order, never request data or adapter output."""
    with closing(_connect(db)) as con:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='agent_calls'").fetchone():
            return []
        return [dict(row) for row in con.execute(
            'SELECT key,role,agent,task,status,pid,started,heartbeat,timeout FROM agent_calls ORDER BY rowid')]


def saved_answers(db, keys):
    """Read the original results again before using any committed decisions."""
    if not keys:
        return
    with closing(_connect(db)) as con:
        require(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='agent_calls'").fetchone(),
                'missing adapter journal')
        for key in keys:
            row = con.execute("SELECT role,output FROM agent_calls WHERE key=? AND status='DONE'",
                              (key,)).fetchone()
            require(row is not None, 'missing durable adapter response')
            yield key, row['role'], _response(row['output'])


def _fingerprint(script, request, timeout):
    return digest([hashlib.sha256(script).hexdigest(), request, timeout])


def _encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True).encode('utf-8')


def _response(raw):
    require(type(raw) in (bytes, bytearray) and 0 < len(raw) <= MAX_OUTPUT, 'missing or damaged adapter output')
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_object)
        require(type(value) is dict, 'expected a JSON object')
        _encode(value)  # Reject surrogate escapes and non-finite numbers.
        return value
    except (ValueError, RecursionError, OverflowError):
        raise ValueError('invalid adapter output') from None


def _pulse(con, key):
    try:
        updated = con.execute("UPDATE agent_calls SET heartbeat=? WHERE key=? AND status='RUNNING'",
                              (time.time(), key))
        return updated.rowcount == 1
    except sqlite3.OperationalError as error:
        # Never let a queue writer delay draining stdout or enforcing the deadline.
        if error.sqlite_errorcode == sqlite3.SQLITE_BUSY:
            return True
        raise


def _execute(con, key, script, request, timeout):
    with tempfile.TemporaryDirectory(prefix='tw-adapter-') as tmp, tempfile.TemporaryFile() as data:
        Path(tmp, 'agent.py').write_bytes(script)
        data.write(_encode(request) + b'\n')
        data.seek(0)
        deadline = time.monotonic() + timeout
        pulse = time.monotonic() + PULSE
        # This detached owner is single-threaded. An extra alarm survives exec
        # so a lost owner cannot leave a trusted, sleeping adapter unbounded.
        child = subprocess.Popen([sys.executable, '-IBS', 'agent.py'], cwd=tmp, stdin=data,
                                 preexec_fn=lambda: signal.alarm(timeout + 1),
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True,
                                 env={'PATH': os.defpath, 'HOME': tmp, 'TMPDIR': tmp})
        raw = bytearray()
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(child.stdout, selectors.EVENT_READ)
                while True:
                    now = time.monotonic()
                    if now >= deadline:
                        return 'TIMEOUT', None
                    if now >= pulse:
                        if not _pulse(con, key):
                            return 'LOST', None
                        pulse = now + PULSE
                    if selector.select(min(deadline, pulse) - now):
                        chunk = os.read(child.stdout.fileno(), 65536)
                        if not chunk:
                            selector.unregister(child.stdout)
                        raw.extend(chunk)
                        if len(raw) > MAX_OUTPUT:
                            return 'OUTPUT_LIMIT', None
                    if not selector.get_map():
                        # Keep the leader unreaped until its process group is cleaned.
                        info = os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
                        if info is not None:
                            break
            if info.si_code != os.CLD_EXITED or info.si_status:
                return 'FAILED', None
            try:
                _response(raw)
            except ValueError:
                return 'INVALID_OUTPUT', None
            return 'DONE', bytes(raw)
        finally:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait()
            child.stdout.close()


def _worker():
    db, key, request, timeout = json.loads(sys.stdin.buffer.readline().decode('utf-8'))
    script = sys.stdin.buffer.read()
    with closing(_connect(db)) as con:
        now = time.time()
        claimed = con.execute("""INSERT INTO agent_calls VALUES (?,?,?,?,?,?,?,?,?,'RUNNING',NULL)
                                 ON CONFLICT(key) DO NOTHING""",
                              (key, _fingerprint(script, request, timeout), request['role'],
                               request['agent'], request['task'], os.getpid(), now, now, timeout))
        if not claimed.rowcount:
            return
        con.execute('PRAGMA busy_timeout=0')
        try:
            status, output = _execute(con, key, script, request, timeout)
        except Exception:
            status, output = 'FAILED', None
        con.execute('PRAGMA busy_timeout=3000')
        con.execute("""UPDATE agent_calls SET status=?,output=?,heartbeat=?
                       WHERE key=? AND status='RUNNING'""", (status, output, time.time(), key))


def _launch(db, key, script, request, timeout):
    # The owner receives an independent file descriptor even if its caller dies.
    with tempfile.TemporaryFile() as payload:
        payload.write(_encode([str(Path(db).resolve()), key, request, timeout]) + b'\n')
        payload.write(script)
        payload.seek(0)
        return subprocess.Popen([sys.executable, '-IBS', str(Path(__file__).resolve())],
                                stdin=payload, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                cwd='/', env={'PATH': os.defpath}, start_new_session=True)


def invoke(db, key, script, request, timeout):
    """Run once, reattach, or return a committed answer for identical inputs."""
    require(type(timeout) is int and 1 <= timeout <= 3600, 'invalid adapter timeout')
    require(type(key) is str and 0 < len(key) <= 256 and type(script) is bytes and script,
            'invalid adapter identity')
    require(type(request) is dict and set(request) == {'agent', 'task', 'role', 'packet'}
            and all(type(request[k]) is str and request[k] for k in ('agent', 'task', 'role'))
            and type(request['packet']) is dict, 'invalid adapter request')
    fingerprint = _fingerprint(script, request, timeout)
    end = time.monotonic() + timeout + STALE
    owner = None
    with closing(_connect(db)) as con:
        con.execute(_SCHEMA)
        while True:
            row = con.execute('SELECT * FROM agent_calls WHERE key=?', (key,)).fetchone()
            if row is None:
                if owner is None:
                    owner = _launch(db, key, script, request, timeout)
                elif owner.poll() is not None:
                    # An insert may have committed between SELECT and poll.
                    require(con.execute('SELECT 1 FROM agent_calls WHERE key=?', (key,)).fetchone(),
                            'worker stopped before reservation')
                    continue
            else:
                require(row['fingerprint'] == fingerprint, 'adapter inputs changed for reserved key')
                if row['status'] != 'RUNNING':
                    if owner is not None:
                        try:
                            owner.wait(timeout=2)
                        except subprocess.TimeoutExpired:
                            raise ValueError('worker did not exit after reservation closed') from None
                    require(row['status'] == 'DONE', 'adapter stopped: ' + row['status'])
                    return _response(row['output'])
                now = time.time()
                dead = owner is not None and owner.pid == row['pid'] and owner.poll() is not None
                if dead or now - row['heartbeat'] > STALE or now - row['started'] > timeout + STALE:
                    con.execute("""UPDATE agent_calls SET status='LOST' WHERE key=? AND
                                   status='RUNNING' AND heartbeat=?""", (key, row['heartbeat']))
                    continue
            require(time.monotonic() < end, 'adapter completion uncertain')
            time.sleep(.04)


if __name__ == '__main__':
    _worker()
