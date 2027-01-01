"""Crash recovery for previously authorized, loopback-only TeamWright reviews."""
import argparse
import json
import os
from pathlib import Path
import queue
import socket
import subprocess
import sys
import threading
import time

from .engineering import require
from .providers import _decode
from .review_store import OPEN, Store, create, encode, event, lease

TICK = .1
MAX_STARTS = 3


def launch(role, home, *extra):
    root = Path(__file__).resolve().parents[1]
    entry = ('import sys; sys.path.insert(0,sys.argv.pop(1)); '
             'from aura.durable import main; main()')
    cmd = [sys.executable, '-IBS', '-c', entry, str(root), role, str(Path(home).resolve()), *extra]
    with (Path(home)/'service.log').open('ab') as log:
        return subprocess.Popen(cmd, start_new_session=True, stdin=subprocess.DEVNULL,
                                stdout=log, stderr=log, close_fds=True)


def transmit(store, key):
    """A single owner of a non-resumable HTTP connection. Never retry a POST."""
    from .ollama_stream import frames
    if not store.spend(key):
        return
    messages = queue.Queue(maxsize=16)

    def read_stream():
        try:
            for frame in frames(store.port, store.requests[key]):
                messages.put(frame)
                if frame['done']:
                    return
            messages.put('INCOMPLETE_STREAM')
        except Exception as exc:
            messages.put(type(exc).__name__)

    # A blocked socket cannot prevent the watchdog from closing this process.
    threading.Thread(target=read_stream, daemon=True).start()
    while True:
        try:
            item = messages.get(timeout=TICK)
        except queue.Empty:
            item = None
        with store.edit(key) as (job, now):
            if job['status'] != 'RUNNING':
                return
            if item is None:
                continue
            if isinstance(item, str):
                job.update(status='TRANSPORT_ERROR',error=item)
                return
            job['count'] += 1
            job['last_frame'] = now
            if item['content'].strip() and job['first_answer'] is None:
                job['first_answer'] = now
                event(store.db,key,'FIRST_ANSWER')
            store.db.execute('INSERT INTO frames VALUES(?,?,?,?)',
                             (key,job['count'],now,encode(item)))
            if item['done']:
                job.update(status='BUFFERED', usage=item['usage'], reason=item['reason'])
                event(store.db,key,'BUFFERED',frames=job['count'])
                return


def consume(store, key):
    """Checkpoint answer assembly so a replacement starts at the next frame."""
    from .ollama_stream import validate_answer
    with store.edit(key) as (job, now):
        if job['status'] not in OPEN or store.next_job()[0] != key:
            return
        if job['launches'] >= MAX_STARTS:
            job.update(status='WORKER_FAILED')
            return
        if job['status']=='PENDING':
            job.update(status='RUNNING', start=now, boot=store.boot, draft='')
        job.update(worker_pid=os.getpid(), launches=job['launches']+1, heartbeat=now)
        event(store.db,key,'WORKER_START' if job['launches']==1 else 'WORKER_RECOVERED',
              cursor=job['cursor'],launch=job['launches'])
    while True:
        with store.edit(key) as (job, now):
            if job['status'] not in ('RUNNING','BUFFERED'):
                return
            if now-job['heartbeat'] >= store.limits.heartbeat:
                job['heartbeat']=now
                event(store.db,key,'HEARTBEAT',cursor=job['cursor'])
            rows=store.db.execute('SELECT seq,data FROM frames WHERE id=? AND seq>? ORDER BY seq',
                                  (key,job['cursor']))
            for seq, raw in rows:
                require(seq == job['cursor']+1, 'missing checkpoint')
                frame = _decode(raw)
                require(frame['done']==(job['status']=='BUFFERED' and seq==job['count']),
                        'wrong stream termination')
                job['draft'] += frame['content']
                job['cursor'] = seq
            require(job['cursor']==job['count'], 'incomplete journal')
            if job['status']=='BUFFERED':
                if job['reason']!='stop':
                    job.update(status='TRUNCATED')
                    return
                try:
                    answer=validate_answer(store.requests[key], job['draft'])
                except (ValueError, TypeError, KeyError):
                    job.update(status='INVALID_ANSWER')
                    return
                job.update(status='COMPLETED',answer=answer)
                return
        time.sleep(min(TICK,store.limits.heartbeat/3))


def free(store, role):
    with lease(store.home,role) as acquired:
        return acquired


def _notify():
    """Let an optional host supervisor detect a wedged dispatcher or database."""
    address = os.getenv('NOTIFY_SOCKET')
    if address:
        if address.startswith('@'):
            address = '\0' + address[1:]
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.settimeout(1)
            sock.sendto(b'WATCHDOG=1', address)


def supervise(store):
    """Single local dispatcher. Existing children retain their own role locks."""
    with lease(store.home,'service') as leader:
        if not leader:
            return
        children = {}
        marker = store.home / 'service-failure.json'
        try:
            _monitor(store, children)
            marker.unlink(missing_ok=True)
        except Exception as exc:
            # Keep failure visible even when the journal writer is blocked.
            tmp = marker.with_suffix('.tmp')
            with tmp.open('w') as output:
                output.write(encode(dict(error=type(exc).__name__, utc=time.time())))
                output.flush()
                os.fsync(output.fileno())
            tmp.replace(marker)
            raise
        finally:
            for child in children.values():
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=3)


def _monitor(store, children):
    next_ping = 0
    with store.db:
        event(store.db,None,'SERVICE_START')
    while True:
        key,status=store.next_job()
        if key is None:
            with store.db:
                event(store.db,None,status)
            return
        children.clear()
        phase = None
        launches = {'worker':0, 'transport':0}
        while True:
            with store.edit(key) as (job, now):
                status=job['status']
                if status not in OPEN:
                    break
                # A restarted supervisor may inherit a role lock held by a frozen
                # process. RUNNING already has deadlines in Store.edit().
                if status != phase:
                    phase, entered = status, now
                bound = store.limits.startup if phase == 'PENDING' else store.limits.stale
                if phase != 'RUNNING' and now - entered >= bound:
                    # Recycling a direct child is safe even if it froze before the
                    # first heartbeat. Never signal an inherited PID on disk.
                    stalled = children.get('worker')
                    if stalled is None or stalled.poll() is not None:
                        raise TimeoutError('worker unavailable in ' + phase)
                    stalled.kill()
                    stalled.wait(timeout=3)
                    entered = now
                for role in ('worker', 'transport'):
                    if role == 'transport' and status != 'RUNNING':
                        continue
                    child = children.get(role)
                    if child is not None and child.poll() is None:
                        continue
                    if not free(store,role):
                        continue
                    if role=='transport' and job['dispatched']:
                        # A lost socket cannot be recovered by a second POST.
                        job.update(status='INTERRUPTED')
                        break
                    if launches[role] >= MAX_STARTS or (role=='worker' and job['launches']>=MAX_STARTS):
                        job.update(status='WORKER_FAILED')
                        break
                    children[role]=launch(role,store.home,key)
                    launches[role]+=1
            if now >= next_ping:
                _notify()
                next_ping = now + 5
            time.sleep(min(TICK,store.limits.heartbeat/3))
        # Only signal direct children we created. A process ID on disk is not authority.
        for child in children.values():
            try:
                child.wait(timeout=.6)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=('init','start','run','status','worker','transport'))
    parser.add_argument('home',type=Path)
    parser.add_argument('key',nargs='?')
    parser.add_argument('--port',type=int,default=11434)
    args=parser.parse_args()
    if args.command=='init':
        if not args.key:
            parser.error('init requires an approved request directory')
        source = Path(args.key)
        items = {p.stem:p.read_bytes() for p in sorted(source.glob('*.json'))}
        create(args.home,items,args.port)
        return
    store=Store(args.home)
    try:
        if args.command=='start':
            process=launch('run',store.home)
            print(encode(dict(pid=process.pid)))
        elif args.command=='status':
            snapshot = store.snapshot()
            try:
                snapshot['service_failure'] = json.loads((store.home / 'service-failure.json').read_text())
            except FileNotFoundError:
                pass
            print(json.dumps(snapshot,indent=2,sort_keys=True))
        elif args.command=='run':
            supervise(store)
        else:
            with lease(store.home,args.command) as acquired:
                if acquired:
                    (consume if args.command=='worker' else transmit)(store,args.key)
    finally:
        store.db.close()


if __name__ == '__main__':
    main()
