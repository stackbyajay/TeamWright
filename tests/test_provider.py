"""Ollama protocol contract tests. No model or daemon needed."""
import json
import unittest
from unittest.mock import patch

from aura.provider import _MAX_RESPONSE, propose


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.packet = {
            "ticket": "ticket-1",
            "brief": "Repair the sum",
            "instructions": "Do the smallest correct fix",
            "files": {"a.py": "total = 0", "b.py": "keep = True"},
            "public_tests": {"test.py": "assert total == 2"},
            "private_tests": {"secret.py": "never forward this"},
        }
        self.fixed = dict(self.packet["files"], **{"a.py": "total = 1 + 1"})
        self.reply = dict(model="local:latest", done=True, done_reason="stop",
                          message={"role": "assistant", "content": json.dumps(self.fixed)})
        self.make_http = self.enterContext(patch("aura.providers.http.client.HTTPConnection"))
        self.conn = self.make_http.return_value
        self.conn.sock.getpeername.return_value = ("127.0.0.1", 11434)
        self.response = self.conn.getresponse.return_value.__enter__.return_value
        self.response.status = 200
        self.response.length = None

    def ask(self, reply):
        self.response.read.return_value = reply if isinstance(reply, bytes) else json.dumps(reply).encode()
        return propose(self.packet, model="local", timeout=7.5)

    def test_complete_candidate_bound_by_host(self):
        self.assertEqual(self.ask(self.reply), {"ticket": "ticket-1", "files": self.fixed})
        self.make_http.assert_called_once_with("127.0.0.1", 11434, timeout=7.5)
        method, path, body, headers = self.conn.request.call_args.args
        self.assertEqual((method, path), ("POST", "/api/chat"))
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertNotIn(b"never forward", body)
        self.assertNotIn(b"ticket-1", body)
        request = json.loads(body)
        self.assertEqual(request["model"], "local")
        self.assertIs(request["stream"], False)
        self.assertFalse(request["format"]["additionalProperties"])
        self.assertCountEqual(request["format"]["required"], self.packet["files"])
        self.assertIn(self.packet["instructions"], request["messages"][0]["content"])
        self.assertEqual(json.loads(request["messages"][1]["content"])["public_tests"],
                         self.packet["public_tests"])
        self.response.read.assert_called_once_with(_MAX_RESPONSE + 1)
        self.conn.close.assert_called_once()

    def test_invalid_packet_does_not_connect(self):
        for key, bad in [("ticket", None), ("brief", ""), ("instructions", []),
                         ("files", {}), ("files", {"a.py": None}), ("public_tests", [])]:
            with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                propose({**self.packet, key: bad}, model="local")
        self.make_http.assert_not_called()

    def test_invalid_settings_do_not_connect(self):
        for model in ("", " local", "x:cloud", "x:15b-CLOUD", None):
            with self.subTest(model=model), self.assertRaises(ValueError):
                propose(self.packet, model=model)
        for timeout in (-1, 0, float("nan"), float("inf"), True, "5"):
            with self.subTest(timeout=timeout), self.assertRaises(ValueError):
                propose(self.packet, model="local", timeout=timeout)
        self.make_http.assert_not_called()

    def test_no_redirect_or_retry(self):
        self.response.status = 307
        with self.assertRaisesRegex(ValueError, "HTTP 307"):
            self.ask(self.reply)
        self.conn.request.assert_called_once()
        self.response.read.assert_not_called()
        self.conn.close.assert_called_once()

    def test_timeout_closes_connection(self):
        self.conn.getresponse.side_effect = TimeoutError()
        with self.assertRaisesRegex(ValueError, "TimeoutError"):
            self.ask(self.reply)
        self.conn.close.assert_called_once()

    def test_too_large_or_incomplete(self):
        with self.assertRaisesRegex(ValueError, "1 MiB"):
            self.ask(b"x" * (_MAX_RESPONSE + 1))
        self.response.length = len(json.dumps(self.reply).encode()) + 1
        with self.assertRaisesRegex(ValueError, "incomplete"):
            self.ask(self.reply)

    def test_malformed_or_unfinished(self):
        for bad in [b"\xff", b"not JSON", None, [], dict(self.reply, error="unavailable"),
                    dict(self.reply, model="wrong"), dict(self.reply, done=1),
                    dict(self.reply, done_reason="length"), dict(self.reply, message={}),
                    dict(self.reply, message=dict(self.reply["message"], tool_calls=[{}]))]:
            with self.subTest(reply=bad), self.assertRaises(ValueError):
                self.ask(bad)

    def test_reject_wrong_scope_bad_content_and_duplicate_keys(self):
        for data in [None, [], self.packet["files"], {"a.py": "incomplete"},
                     {**self.fixed, "test.py": "unauthorized"}, {**self.fixed, "b.py": " "},
                     {**self.fixed, "b.py": 1}, {**self.fixed, "b.py": "\ud800"}]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.ask(dict(self.reply, message={"role": "assistant", "content": json.dumps(data)}))
        for content in ["broken", '{"a.py":"x","a.py":"y","b.py":"z"}']:
            with self.subTest(content=content), self.assertRaises(ValueError):
                self.ask(dict(self.reply, message={"role": "assistant", "content": content}))


class ProviderWireTest(unittest.TestCase):
    def test_socket_pair_http_reply_to_engineering_packet(self):
        """Exercise real http.client parsing with an in-memory peer, no daemon."""
        import socket
        from aura.engineering import inspect_proposal, packet

        job = {"files": {"pcm.py": "size=0"}, "public": {"test.py": "assert size > 0"},
               "brief": "Fix size", "instructions": "Follow the brief."}
        message = {"role": "assistant", "content": json.dumps({"pcm.py": "size=1"})}
        raw = json.dumps({"model": "local", "done": True, "message": message}).encode()
        client, peer = socket.socketpair()
        with client, peer, patch.object(socket.socket, "getpeername", return_value=("127.0.0.1", 11434)), \
                patch("http.client.HTTPConnection.connect",
                                 lambda conn: setattr(conn, "sock", client)):
            client.settimeout(2)
            peer.settimeout(2)
            peer.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(raw) + raw)
            proposal = propose(packet(job, "wire-test"), model="local")
            self.assertTrue(peer.recv(1024).startswith(b"POST /api/chat HTTP/1.1"))
            self.assertTrue(inspect_proposal(job, "wire-test", proposal))
