"""Real subprocess and SQLite checks for once-only local adapter work."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from aura import adapter_runtime as runtime


class AdapterRuntime(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = self.folder/'run.db'
        with closing(sqlite3.connect(self.db)) as db:
            db.execute('CREATE TABLE mission(id INTEGER PRIMARY KEY)')
        self.request = dict(role='developer', agent='alice', task='clock', packet={'sample': 7})
        self.key = 'a' * 64
        self.marker = self.folder/'starts'
        self.script = (f"with open({str(self.marker)!r}, 'a') as f: f.write('x')\n"
                       "import json, sys\n"
                       "print(json.dumps(json.load(sys.stdin)['packet']))\n").encode()

    def call(self, *, script=None, request=None, timeout=5, key=None):
        return runtime.invoke(self.db, key or self.key, script or self.script, request or self.request, timeout)

    def wait_for_start(self, seconds=5):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            rows = runtime.records(self.db)
            if rows and self.marker.exists() and self.marker.stat().st_size:
                return rows[0]
            time.sleep(.025)
        self.fail('worker did not start')

    def test_replay_changed_inputs_and_redacted_records(self):
        self.assertEqual(runtime.records(self.db), [])
        self.assertEqual(self.call(), {'sample': 7})
        self.assertEqual(self.call(), {'sample': 7})
        for change in [dict(script=self.script+b'# changed'), dict(timeout=4),
                       dict(request=dict(self.request, packet=dict(sample=8))),
                       dict(request=dict(self.request, task='other'))]:
            with self.subTest(field=next(iter(change))), self.assertRaises(ValueError):
                self.call(**change)
        self.assertEqual(self.marker.read_text(), 'x')
        row, = runtime.records(self.db)
        self.assertEqual((row['status'], row['task'], row['role'], row['agent']),
                         ('DONE', 'clock', 'developer', 'alice'))
        self.assertNotIn('sample', json.dumps(row))
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute('SELECT * FROM mission').fetchall(), [])

    def test_missing_saved_answer_is_not_reissued(self):
        self.assertEqual(self.call(), {'sample': 7})
        with closing(sqlite3.connect(self.db, isolation_level=None)) as con:
            con.execute('UPDATE agent_calls SET output=NULL')
        with self.assertRaisesRegex(ValueError, 'damaged adapter output'):
            self.call()
        self.assertEqual(self.marker.read_text(), 'x')

    def test_competing_callers_invoke_only_one_adapter(self):
        count = 5
        gate = threading.Barrier(count)
        script = b'import time\ntime.sleep(.3)\n' + self.script

        def call(_):
            gate.wait(timeout=10)
            return self.call(script=script)

        with ThreadPoolExecutor(count) as workers:
            results = list(workers.map(call, range(count)))
        self.assertEqual(results, [{'sample': 7}]*count)
        self.assertEqual(self.marker.read_text(), 'x')
        self.assertEqual(len(runtime.records(self.db)), 1)

    def test_killed_coordinator_reattaches_to_live_owner(self):
        release = self.folder/'release'
        script = self.script + (f"import time, os\nwhile not os.path.exists({str(release)!r}):"
                                " time.sleep(.025)\n").encode()
        launch = """import sys,json
from aura.adapter_runtime import invoke
db, key, script, request = json.load(sys.stdin)
invoke(db, key, script.encode(), request, 10)
"""
        with tempfile.TemporaryFile() as data:
            data.write(json.dumps([str(self.db), self.key, script.decode(), self.request]).encode())
            data.seek(0)
            caller = subprocess.Popen([sys.executable, '-BS', '-c', launch], stdin=data,
                                      cwd=Path(__file__).resolve().parents[1])
        try:
            before = self.wait_for_start()
            self.assertEqual(before['status'], 'RUNNING')
            caller.kill()
            self.assertEqual(caller.wait(timeout=3), -signal.SIGKILL)
            with ThreadPoolExecutor(1) as executor:
                result = executor.submit(self.call, script=script, timeout=10)
                try:
                    end = time.monotonic()+4
                    while time.monotonic()<end:
                        row, = runtime.records(self.db)
                        if row['heartbeat'] > before['heartbeat']:
                            break
                        time.sleep(.025)
                    self.assertGreater(row['heartbeat'], before['heartbeat'])
                    self.assertEqual(row['pid'], before['pid'])
                    self.assertFalse(result.done())
                finally:
                    release.touch()
                self.assertEqual(result.result(timeout=8), {'sample': 7})
        finally:
            release.touch()
            if caller.poll() is None:
                caller.kill()
                caller.wait(timeout=2)
        self.assertEqual(self.marker.read_text(), 'x')
        final, = runtime.records(self.db)
        self.assertEqual((final['status'], final['pid']), ('DONE', before['pid']))

    def test_lost_reservation_stops_without_spending_again(self):
        self.call()
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE agent_calls SET status='RUNNING', heartbeat=0, output=NULL WHERE key=?",
                       (self.key,))
        with patch.object(runtime, '_launch') as launch:
            for _ in range(2):
                with self.assertRaisesRegex(ValueError, 'LOST'):
                    self.call()
            launch.assert_not_called()
        self.assertEqual(self.marker.read_text(), 'x')

    def test_invalid_output_and_nonzero_exit_are_terminal(self):
        cases = [("print('[]')", 'INVALID_OUTPUT'),
                 ("print('{\"p\":{\"x\":1,\"x\":2}}')", 'INVALID_OUTPUT'),
                 ("print('{\"value\":NaN}')", 'INVALID_OUTPUT'),
                 ("import sys; sys.stdout.buffer.write(bytes([255]))", 'INVALID_OUTPUT'),
                 ("import sys; print('secret', file=sys.stderr); raise SystemExit(4)", 'FAILED'),
                 ("print('x' * (2*1024*1024))", 'OUTPUT_LIMIT')]
        for n, (source, expected) in enumerate(cases):
            with self.subTest(index=n):
                for _ in range(2):
                    with self.assertRaisesRegex(ValueError, expected):
                        self.call(script=source.encode(), key=f'{n:064x}')
        self.assertEqual([r['status'] for r in runtime.records(self.db)], [v for _, v in cases])

    def test_timeout_stops_and_is_not_replayed(self):
        script = self.script + b'import time\ntime.sleep(20)\n'
        start = time.monotonic()
        for _ in range(2):
            with self.assertRaisesRegex(ValueError, 'TIMEOUT'):
                self.call(script=script, timeout=1)
        self.assertLess(time.monotonic()-start, 8)
        self.assertEqual(self.marker.read_text(), 'x')
        self.assertEqual(runtime.records(self.db)[0]['status'], 'TIMEOUT')

    def test_adapter_only_sees_its_stdin_and_clean_environment(self):
        script = b"""import json,os,sys
assert sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
assert 'ADAPTER_RUNTIME_TEST_TOKEN' not in os.environ
assert sys.argv == ['agent.py']
assert os.path.samefile(os.getcwd(), os.environ['HOME'])
assert set(os.listdir('.')) == {'agent.py'}
print(json.dumps(json.load(sys.stdin)))
"""
        with patch.dict(os.environ, ADAPTER_RUNTIME_TEST_TOKEN='must not leak'):
            self.assertEqual(self.call(script=script), self.request)

    def test_timeout_also_stops_helper_after_its_parent_exits(self):
        wrote = self.folder/'unexpected'
        helper = f"import time; time.sleep(1.75); open({str(wrote)!r}, 'w').close()"
        script = f"import subprocess,sys\nsubprocess.Popen([sys.executable,'-IBS','-c',{helper!r}])\n"
        with self.assertRaisesRegex(ValueError, 'TIMEOUT'):
            self.call(script=script.encode(), timeout=1)
        time.sleep(1.25)
        self.assertFalse(wrote.exists())
