"""Synthetic probes only. Never invoke providers or trial applications."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aura import trial_sandbox as sandbox


class TrialSandboxTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'trial'
        self.path.mkdir()

    def check_child(self, code, *, http=False):
        status, out, err = sandbox.run(self.path, ['-c', code], http=http)
        self.assertEqual(status, 0, err)
        return out

    def test_stdlib_import_and_persistent_working_directory(self):
        (self.path / 'helper.py').write_text("value = 'sample'")
        (self.path / 'write.py').write_text(
            "from helper import value\nfrom pathlib import Path\n"
            "Path('result').write_text(value)\n")
        self.assertEqual(sandbox.run(self.path, ['write.py']), (0, '', ''))
        self.assertEqual(self.check_child(
            "import sys\nassert sys.flags.no_site and sys.dont_write_bytecode\n"
            "print(open('result').read())"), 'sample\n')
        self.assertFalse((self.path / '__pycache__').exists())

    def test_private_link_for_teamwright_immutable_receipt(self):
        self.check_child("""
import os
from pathlib import Path
Path('stage').write_text('sealed')
os.link('stage', 'receipt')
Path('stage').unlink()
assert Path('receipt').read_text() == 'sealed'
""")

    def test_no_host_access_or_network(self):
        hidden = self.path.parent / 'secret'
        hidden.write_text('private')
        (self.path / 'outside').symlink_to(hidden)
        with patch.dict('os.environ', {'TRIAL_SECRET': 'private'}):
            self.check_child(f"""
import os, socket
from pathlib import Path
assert 'TRIAL_SECRET' not in os.environ
assert not Path({str(hidden)!r}).exists()
assert not Path('/proc/self').exists()
for operation in (lambda: open('outside'), lambda: open('outside', 'w'),
                  lambda: open('/elsewhere', 'w'), socket.socket, os.fork):
    try:
        operation()
    except OSError:
        continue
    raise AssertionError(operation)
""")
        self.assertEqual(hidden.read_text(), 'private')

    def test_http_loopback_in_private_namespace(self):
        # A host socket on loopback must be invisible to the child.
        import socket
        with socket.socket() as host:
            host.bind(('127.0.0.1', 0))
            host.listen()
            out = self.check_child(f"""
import socket, threading, urllib.request
from http.server import HTTPServer, BaseHTTPRequestHandler
with socket.socket() as probe:
    assert probe.connect_ex({host.getsockname()!r}) != 0
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'hello')
with HTTPServer(('127.0.0.1', 0), Handler) as server:
    thread = threading.Thread(target=server.handle_request)
    thread.start()
    print(urllib.request.urlopen('http://127.0.0.1:%d/' % server.server_port, timeout=1).read())
    thread.join()
""", http=True)
        self.assertEqual(out, "b'hello'\n")

    def test_output_and_resource_limits(self):
        out = self.check_child("""
import resource
assert resource.getrlimit(resource.RLIMIT_FSIZE)[1] == 2 << 20
print('x' * 200000)
""")
        self.assertEqual(len(out), 65536)
        with patch.object(sandbox, '_TIMEOUT', 0.3):
            result = sandbox.run(self.path, ['-c', 'import time; time.sleep(10)'])
        self.assertEqual(result[0], 124)

    def test_launcher_unavailable_fails_closed(self):
        with patch.object(sandbox.subprocess, 'run', side_effect=FileNotFoundError):
            result = sandbox.run(self.path, ['-c', "open('ran', 'w')"])
        self.assertNotEqual(result[0], 0)
        self.assertFalse((self.path / 'ran').exists())
