"""Process-level tests. All POSTs terminate at a controlled loopback fixture."""
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import signal
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from aura.durable import _notify, launch
from aura.review_store import create, Store, encode
from aura.watchdog import Limits

ANSWER=dict(line=3,cause='Fixture only',actual=[0,1],expected=[0,0],distinguishes='B')


def body(n):
    return encode(dict(model='fixture:1',stream=True,options=dict(num_predict=128),
                       messages=[dict(role='user',content=str(n))])).encode()


def short(**changes):
    return Limits(**dict(dict(heartbeat=.1,stale=2,startup=3,silence=1.5,first_answer=4,total=6),
                         **changes))


def wait_for(condition,seconds=9):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        answer=condition()
        if answer:
            return answer
        time.sleep(.025)
    raise AssertionError('condition did not arrive')


class Durable(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home=Path(temp.name)/'jobs'
        self.posts=[]
        self.pulse=threading.Event()
        self.stream='normal'
        outer=self
        class Endpoint(BaseHTTPRequestHandler):
            def log_message(self,*args):
                pass
            def do_POST(self):
                data=self.rfile.read(int(self.headers['Content-Length']))
                outer.posts.append(data)
                self.send_response(200)
                self.end_headers()
                def frame(text='',thought=False,final=False):
                    msg=dict(role='assistant',content=text)
                    if thought:
                        msg['thinking']='excluded private fixture'
                    chunk=dict(message=msg,done=final,model='fixture:1')
                    if final:
                        chunk.update(done_reason='stop',prompt_eval_count=12,eval_count=29)
                    self.wfile.write((encode(chunk)+'\n').encode())
                    self.wfile.flush()
                try:
                    mode=outer.stream
                    if mode=='startup':
                        outer.pulse.wait(6)
                        return
                    if mode=='think':
                        for _ in range(125):
                            frame(thought=True)
                            time.sleep(.06)
                        return
                    frame('{"line":')
                    if mode=='pause':
                        outer.pulse.wait(6)
                    if mode=='late':
                        for _ in range(125):
                            frame(thought=True)
                            time.sleep(.06)
                        return
                    frame(json.dumps(ANSWER).split(':',1)[1],final=True)
                except OSError:
                    pass
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Endpoint)
        self.port=self.server.server_port
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever,args=(.05,),daemon=True).start()
        self.addCleanup(self.pulse.set)

    def begin(self,n=1,previous=None,**changes):
        create(self.home,{str(i):body(i) for i in range(n)},self.port,
               limits=short(**changes),previous=previous)
        self.store=Store(self.home)
        self.addCleanup(self.store.db.close)
        self.service=launch('run',self.home)
        return self.service

    def finish(self):
        self.assertEqual(self.service.wait(timeout=10),0)
        return self.store.snapshot()

    def ready(self):
        job=self.store.read('0')
        return job if job['cursor']>0 and job['status']=='RUNNING' else None

    def test_dispatcher_notification_format_mock_socket(self):
        with patch('aura.durable.socket.socket') as create_socket:
            sock = create_socket.return_value.__enter__.return_value
            with patch.dict(os.environ, NOTIFY_SOCKET=''):
                _notify()
            create_socket.assert_not_called()
            with patch.dict(os.environ, NOTIFY_SOCKET='@tw-test'):
                _notify()
            create_socket.assert_called_once_with(socket.AF_UNIX, socket.SOCK_DGRAM)
            sock.sendto.assert_called_once_with(b'WATCHDOG=1', '\0tw-test')

    def test_competing_services_one_post(self):
        self.begin()
        peers=[launch('run',self.home) for _ in range(4)]
        self.assertTrue(all(p.wait(timeout=7)==0 for p in peers))
        result=self.finish()
        self.assertEqual(self.posts,[body(0)])
        self.assertEqual(result['jobs']['0']['answer'],ANSWER)
        self.assertEqual(result['attempts'],{'0':'current'})

    def test_supervisor_replacement_attaches_to_live_transfer(self):
        self.stream='pause'
        self.begin()
        prior=wait_for(self.ready)
        self.service.kill()
        self.service.wait(timeout=2)
        self.service=launch('run',self.home)
        wait_for(lambda:sum(e['kind']=='SERVICE_START' for e in self.store.snapshot()['events'])==2)
        self.pulse.set()
        job=self.finish()['jobs']['0']
        self.assertEqual(job['answer'],ANSWER)
        self.assertEqual(job['transport_pid'],prior['transport_pid'])
        self.assertEqual(self.posts,[body(0)])

    def test_worker_crash_mid_response(self):
        self.stream='pause'
        self.begin()
        old=wait_for(self.ready)
        os.kill(old['worker_pid'],signal.SIGKILL)
        wait_for(lambda:self.store.read('0')['launches']==2)
        self.pulse.set()
        result=self.finish()
        job=result['jobs']['0']
        self.assertEqual(job['status'],'COMPLETED')
        self.assertEqual(job['answer'],ANSWER)
        self.assertNotEqual(job['worker_pid'],old['worker_pid'])
        self.assertEqual(job['start'],old['start'])
        self.assertEqual(job['transport_pid'],old['transport_pid'])
        self.assertEqual(self.posts,[body(0)])
        self.assertEqual([e['cursor'] for e in result['events'] if e['kind']=='WORKER_RECOVERED'],[1])

    def test_connection_loss_is_not_retried(self):
        self.stream='pause'
        self.begin()
        old=wait_for(self.ready)
        os.kill(old['transport_pid'],signal.SIGKILL)
        self.assertEqual(self.finish()['jobs']['0']['status'],'INTERRUPTED')
        self.service=launch('run',self.home)
        self.assertEqual(self.finish()['jobs']['0']['status'],'INTERRUPTED')
        self.assertEqual(self.posts,[body(0)])

    def test_stopped_worker_with_complete_buffer_recovers(self):
        self.stream = 'pause'
        self.begin(stale=1.5, silence=4)
        job = wait_for(self.ready)
        with self.store.db:
            self.store.db.execute('BEGIN IMMEDIATE')
            os.kill(job['worker_pid'], signal.SIGSTOP)
        self.pulse.set()
        wait_for(lambda: self.store.read('0')['status'] == 'BUFFERED')
        outcome = self.finish()['jobs']['0']
        self.assertEqual(outcome['answer'], ANSWER)
        self.assertEqual(outcome['launches'], 2)
        self.assertEqual(outcome['transport_pid'], job['transport_pid'])
        self.assertEqual(self.posts, [body(0)])

    def test_spent_before_network_is_never_replayed(self):
        create(self.home, {'0':body(0)}, self.port)
        self.store = Store(self.home)
        self.addCleanup(self.store.db.close)
        with self.store.edit('0') as (job, now):
            job.update(status='RUNNING', boot=self.store.boot, start=now,
                       heartbeat=now, draft='', launches=1)
        self.assertTrue(self.store.spend('0'))
        self.assertFalse(self.store.spend('0'))
        self.service = launch('run', self.home)
        snapshot = self.finish()
        self.assertEqual(snapshot['jobs']['0']['status'], 'INTERRUPTED')
        self.assertEqual(snapshot['attempts'], {'0':'current'})
        self.assertFalse(self.posts)

    def test_previous_boot_stops_without_a_new_request(self):
        create(self.home, {'0':body(0)}, self.port)
        self.store = Store(self.home)
        self.addCleanup(self.store.db.close)
        with self.store.edit('0') as (job, now):
            job.update(status='RUNNING', boot='previous', start=now, heartbeat=now)
        self.service = launch('run', self.home)
        self.assertEqual(self.finish()['jobs']['0']['status'], 'INTERRUPTED')
        self.assertFalse(self.posts)

    def test_dead_heartbeat_stops_stream(self):
        self.stream='pause'
        self.begin(stale=.8)
        job=wait_for(self.ready)
        # Stop between writes. A suspended database writer is a separate test.
        with self.store.db:
            self.store.db.execute('BEGIN IMMEDIATE')
            os.kill(job['worker_pid'],signal.SIGSTOP)
        self.assertEqual(self.finish()['jobs']['0']['status'],'HEARTBEAT_MISSING')

    def test_heartbeat_does_not_mask_stall(self):
        self.stream='pause'
        self.begin(silence=.45)
        outcome=self.finish()
        self.assertEqual(outcome['jobs']['0']['status'],'STREAM_STALLED')
        self.assertTrue(any(e['kind']=='HEARTBEAT' for e in outcome['events']))

    def test_missing_first_frame(self):
        self.stream='startup'
        self.begin(startup=.7)
        self.assertEqual(self.finish()['jobs']['0']['status'],'STARTUP_TIMEOUT')

    def test_partial_json_cannot_extend_wall_deadline(self):
        self.stream='late'
        self.begin(total=1)
        self.assertEqual(self.finish()['jobs']['0']['status'],'TOTAL_DEADLINE')

    def test_reasoning_only_stops_and_pauses_next_job(self):
        self.stream='think'
        self.begin(n=3,first_answer=.85)
        result=self.finish()
        self.assertEqual(result['status'],'CIRCUIT_OPEN')
        self.assertEqual([j['status'] for j in result['jobs'].values()],
                         ['NO_ANSWER_TEXT','NO_ANSWER_TEXT','PENDING'])
        self.assertNotIn(b'excluded private fixture',(self.home/'reviews.db').read_bytes())
        self.service=launch('run',self.home)
        self.assertEqual(self.finish()['status'],'CIRCUIT_OPEN')
        self.assertEqual(self.posts,[body(0),body(1)])

    def test_previous_incomplete_calls_stay_spent(self):
        self.begin(3,previous={'0':'TOTAL_DEADLINE','1':'INTERRUPTED'})
        result=self.finish()
        self.assertEqual(self.posts,[body(2)])
        self.assertEqual(result['attempts'],{'0':'prior','1':'prior','2':'current'})

    def test_alias_or_reinitialization(self):
        with self.assertRaisesRegex(ValueError,'duplicate assignment'):
            create(self.home,{'a':body(0),'b':body(0)+b' '},self.port)
        with self.assertRaisesRegex(ValueError, 'duplicate assignment'):
            create(self.home, {'a':body(0).replace(b'fixture:1', b'fixture'),
                               'b':body(0).replace(b'fixture:1', b'fixture:latest')}, self.port)
        create(self.home,{'first':body(0)},self.port)
        with self.assertRaises(FileExistsError):
            create(self.home,{'renamed':body(0)},self.port)
        self.assertFalse(self.posts)

    def test_modified_assignment(self):
        create(self.home,{'first':body(0)},self.port)
        with closing(Store(self.home).db) as db,db:
            db.execute('UPDATE jobs SET request=?',(body(1),))
        with self.assertRaisesRegex(ValueError,'request changed'):
            Store(self.home)
        self.assertFalse(self.posts)
