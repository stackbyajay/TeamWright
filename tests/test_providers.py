"""Provider contract controls. Only the in-process HTTP fixture uses a socket."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from threading import Thread
import unittest
from unittest.mock import patch

from aura import providers
from aura.providers import propose, validate


PACKET = {
    "ticket": "assignment-handle",
    "brief": "Fix total",
    "instructions": "Use only the standard library.",
    "files": {"sum.py": "total = 0"},
    "public_tests": {"test.py": "assert total == 2"},
    "private_tests": {"other.py": "private-oracle"},
    "metadata": "private-record",
}
FIX = {"sum.py": "total = 1 + 1"}
EXPECTED = {"ticket": PACKET["ticket"], "files": FIX}
ANSWER = {"role": "assistant", "content": json.dumps(FIX)}
OLLAMA = {"kind": "ollama", "model": "tiny"}
OPENAI = {"kind": "openai", "model": "alias", "key_env": "AURA_TEST_KEY"}
CLAUDE = {"kind": "anthropic", "model": "alias", "key_env": "AURA_TEST_KEY"}
CUSTOM = {"kind": "custom", "model": "tiny", "adapter": __name__ + ":local_adapter"}
LOCAL_REPLY = {"model": "tiny:latest", "done": True, "message": ANSWER}
OPENAI_REPLY = {"choices": [{"message": ANSWER, "finish_reason": "stop"}]}
CLAUDE_REPLY = {"role": "assistant", "stop_reason": "end_turn",
                "content": [{"type": "text", "text": ANSWER["content"]}]}
FAKE_KEY = "simulated-test-credential"


def local_adapter(packet, profile):
    assert packet.keys() == {"ticket", "files", "brief", "public_tests", "instructions"}
    assert profile == CUSTOM
    packet["files"].update(FIX)
    profile.clear()
    return {"ticket": packet["ticket"], "files": packet["files"]}


@contextmanager
def fixture(response, status=200):
    requests = []

    class Provider(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            requests.append((self.path, self.headers, body))
            raw = json.dumps(response).encode()
            self.send_response(status)
            if status == 307:
                self.send_header("Location", "/redirected")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    with HTTPServer(("127.0.0.1", 0), Provider) as server:
        thread = Thread(target=server.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/fixture", requests
        finally:
            server.shutdown()
            thread.join()


class ProfileTests(unittest.TestCase):
    def test_config_validation_is_local(self):
        with patch.dict(os.environ, clear=True), patch("socket.getaddrinfo") as dns, \
                patch.object(providers.importlib, "import_module") as load:
            for settings in (OLLAMA, OPENAI, CLAUDE, CUSTOM,
                             dict(OLLAMA, endpoint="http://My-Mac.local:11434/api/chat"),
                             dict(OLLAMA, endpoint="http://192.168.1.70:11434/api/chat"),
                             dict(OLLAMA, endpoint="http://[fd00::1]/api/chat"),
                             dict(OLLAMA, endpoint="https://mac.example/api/chat", key_env="TOKEN"),
                             dict(CUSTOM, adapter="company.tools:propose", endpoint="https://gateway/")):
                self.assertIsNone(validate(settings))
            dns.assert_not_called()
            load.assert_not_called()

    def test_bad_settings_fail_closed(self):
        invalid = [None, [], {}, {"model": "bad"}, {"kind": "ollama"}, dict(OLLAMA, kind=[]),
                   dict(OLLAMA, adapter=CUSTOM["adapter"]), dict(OLLAMA, key=FAKE_KEY),
                   dict(OLLAMA, model=""), dict(OLLAMA, model=" tiny"), dict(OLLAMA, model="x:cloud"),
                   dict(OLLAMA, model="x:15B-CLOUD"), dict(OPENAI, key_env="secret-value"),
                   dict(CUSTOM, adapter="path/to.py"), dict(CUSTOM, adapter="x.y:foo()"),
                   dict(OLLAMA, kind="openai"), dict(OLLAMA, kind="anthropic"),
                   dict(OLLAMA, kind="custom"), dict(OLLAMA, kind="unknown")]
        for key in ("max_tokens", "timeout"):
            for bad in (True, -1, 0, None, "1", float("inf"), float("nan")):
                invalid.append(dict(OLLAMA, **{key: bad}))
        invalid.append(dict(OLLAMA, max_tokens=1.5))
        invalid.extend(dict(OPENAI, response_models=bad)
                       for bad in ("v1", [""], [], [None], ["v1", " v2"]))
        invalid.extend(dict(profile, response_models=["v1"]) for profile in (OLLAMA, CUSTOM))
        invalid.extend(dict(OLLAMA, model=name) for name in
                       ("x-cloud:latest", "tiny:latest:latest", "tiny:v4:latest"))
        for profile in invalid:
            with self.subTest(profile=profile), self.assertRaises(ValueError):
                validate(profile)

    def test_invalid_endpoints(self):
        urls = (None, "", "file:///tmp/model", "http://localhost", "https://server:0/chat",
                "http://server:99999/chat", "http://server:foo/chat", "http://[::1/chat",
                "http://x\n/api/chat", "http://@host/chat", "http://user:password@host/chat",
                "http://localhost/api?key=value", "http://localhost/chat#credentials",
                "http://localhost\\foo/chat", "http://203.0.113.8/api/chat", "https://ollama.com/api/chat")
        for url in urls:
            with self.subTest(url=url), self.assertRaises(ValueError):
                validate(dict(OLLAMA, endpoint=url))
        for profile in (OLLAMA, OPENAI, CLAUDE, CUSTOM):
            with self.subTest(kind=profile["kind"]), self.assertRaisesRegex(ValueError, "HTTPS"):
                validate(dict(profile, key_env="KEY", endpoint="http://192.168.1.1/api"))

    def test_bad_packet_and_bad_key_fail_before_contact(self):
        with patch("aura.providers._request") as send:
            for name, value in (("ticket", None), ("brief", ""), ("files", {}),
                                ("public_tests", []), ("files", {"x": 0}), ("instructions", None)):
                with self.subTest(field=name), self.assertRaises(ValueError):
                    propose(dict(PACKET, **{name: value}), OLLAMA)
            for bad in ("", "invalid\nheader", "key with spaces"):
                with patch.dict(os.environ, AURA_TEST_KEY=bad), self.assertRaisesRegex(ValueError, "key_env"):
                    propose(PACKET, OPENAI)
            send.assert_not_called()


class WireTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, AURA_TEST_KEY=FAKE_KEY,
                                     HTTP_PROXY="http://127.0.0.1:1", NO_PROXY=""))

    def test_loopback_protocols_and_data_minimisation(self):
        for profile, reply in ((dict(OLLAMA, key_env="AURA_TEST_KEY"), LOCAL_REPLY),
                               (OPENAI, OPENAI_REPLY), (CLAUDE, CLAUDE_REPLY)):
            kind = profile["kind"]
            with self.subTest(kind=kind), fixture(reply) as (endpoint, requests):
                settings = dict(profile, endpoint=endpoint, timeout=3, max_tokens=512)
                self.assertEqual(propose(PACKET, settings), EXPECTED)
                ((path, headers, raw),) = requests
                self.assertEqual(path, "/fixture")
                self.assertEqual(headers["Content-Type"], "application/json")
                for value in (PACKET["ticket"], "private-oracle", "private-record", FAKE_KEY):
                    self.assertNotIn(value.encode(), raw)
                body = json.loads(raw)
                self.assertEqual(body["model"], profile["model"])
                self.assertIs(body["stream"], False)
                self.assertEqual(json.loads(body["messages"][-1]["content"]),
                                 {k: PACKET[k] for k in ("brief", "files", "public_tests")})
                if kind == "anthropic":
                    self.assertIn(PACKET["instructions"], body["system"])
                    self.assertEqual(len(body["messages"]), 1)
                    self.assertEqual(body["max_tokens"], 512)
                    self.assertEqual(headers["x-api-key"], FAKE_KEY)
                    self.assertEqual(headers["anthropic-version"], "2023-06-01")
                    self.assertNotIn("Authorization", headers)
                else:
                    self.assertIn(PACKET["instructions"], body["messages"][0]["content"])
                    self.assertEqual(headers["Authorization"], f"Bearer {FAKE_KEY}")
                    if kind == "ollama":
                        self.assertEqual(body["options"], {"temperature": 0, "num_predict": 512})
                        self.assertEqual(body["format"]["required"], list(FIX))
                        self.assertFalse(body["format"]["additionalProperties"])
                    else:
                        self.assertEqual(body["max_completion_tokens"], 512)

    def test_keyless_loopback_and_redirect_refusal(self):
        with fixture(OPENAI_REPLY) as (url, requests):
            self.assertEqual(propose(PACKET, dict(OLLAMA, kind="openai", endpoint=url)), EXPECTED)
            self.assertNotIn("Authorization", requests[0][1])
            self.assertNotIn("max_completion_tokens", json.loads(requests[0][2]))
        with fixture(LOCAL_REPLY, 307) as (url, requests):
            with self.assertRaisesRegex(ValueError, "HTTP 307"):
                propose(PACKET, dict(OLLAMA, endpoint=url))
            self.assertEqual(len(requests), 1)

    def test_local_mac_address_is_checked_before_post(self):
        with patch("http.client.HTTPConnection") as client:
            conn = client.return_value
            conn.sock.getpeername.return_value = ("192.168.1.2", 11434)
            response = conn.getresponse.return_value.__enter__.return_value
            response.status, response.length = 200, None
            response.read.return_value = json.dumps(LOCAL_REPLY).encode()
            profile = dict(OLLAMA, endpoint="http://Mac.local:11434/api/chat")
            self.assertEqual(propose(PACKET, profile), EXPECTED)
            client.assert_called_once_with("mac.local", 11434, timeout=60)
            conn.request.reset_mock()
            conn.sock.getpeername.return_value = ("203.0.113.8", 11434)
            with self.assertRaisesRegex(ValueError, "private"):
                propose(PACKET, profile)
            conn.request.assert_not_called()
            self.assertEqual(conn.close.call_count, 2)

    def test_https_defaults_and_failure_limits(self):
        with patch("http.client.HTTPSConnection") as client:
            conn = client.return_value
            response = conn.getresponse.return_value.__enter__.return_value
            response.status, response.length = 200, None
            response.read.return_value = json.dumps(CLAUDE_REPLY).encode()
            self.assertEqual(propose(PACKET, dict(CLAUDE, timeout=2.5)), EXPECTED)
            client.assert_called_once_with("api.anthropic.com", None, timeout=2.5)
            args = conn.request.call_args.args
            self.assertEqual(args[:2], ("POST", "/v1/messages"))
            self.assertEqual(json.loads(args[2])["max_tokens"], 4096)
            response.read.return_value = b"x" * (providers._MAX_RESPONSE + 1)
            with self.assertRaisesRegex(ValueError, "1 MiB"):
                propose(PACKET, OPENAI)
            client.assert_called_with("api.openai.com", None, timeout=60)
            self.assertEqual(conn.request.call_args.args[1], "/v1/chat/completions")
            response.length, response.read.return_value = 10, b"{}"
            with self.assertRaisesRegex(ValueError, "incomplete"):
                propose(PACKET, OPENAI)
            conn.getresponse.side_effect = TimeoutError(FAKE_KEY)
            with self.assertRaisesRegex(ValueError, "TimeoutError") as error:
                propose(PACKET, OPENAI)
            self.assertNotIn(FAKE_KEY, str(error.exception))
            self.assertEqual(conn.close.call_count, 4)

    def test_error_hints_omit_server_details(self):
        with patch("http.client.HTTPSConnection") as client:
            reply = client.return_value.getresponse.return_value.__enter__.return_value
            reply.reason = FAKE_KEY
            for status, hint in ((401, "key_env"), (404, "endpoint"), (429, "quota"), (307, "redirect")):
                reply.status = status
                with self.assertRaisesRegex(ValueError, hint) as error:
                    propose(PACKET, OPENAI)
                self.assertNotIn(FAKE_KEY, str(error.exception))
            reply.read.assert_not_called()


class ReplyTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, AURA_TEST_KEY=FAKE_KEY))
        self.send = self.enterContext(patch("aura.providers._request"))

    def test_incomplete_wrong_model_and_tool_calls(self):
        for profile, bad in (
            (OLLAMA, dict(LOCAL_REPLY, done=1)), (OLLAMA, dict(LOCAL_REPLY, model="other")),
            (OLLAMA, dict(LOCAL_REPLY, remote_host="remote")),
            (OLLAMA, dict(LOCAL_REPLY, message=dict(ANSWER, tool_calls=[{}]))),
            (OPENAI, dict(OPENAI_REPLY, error=FAKE_KEY)), (OPENAI, {"choices": []}),
            (OPENAI, {"choices": [dict(message=ANSWER, finish_reason="length")]}),
            (OPENAI, {"choices": [dict(message=dict(ANSWER, refusal="no"), finish_reason="stop")]}),
            (CLAUDE, dict(CLAUDE_REPLY, stop_reason="max_tokens")),
            (CLAUDE, dict(CLAUDE_REPLY, content=[{"type": "tool_use"}])),
        ):
            self.send.return_value = json.dumps(bad).encode()
            with self.subTest(reply=bad), self.assertRaises(ValueError) as error:
                propose(PACKET, profile)
            self.assertNotIn(FAKE_KEY, str(error.exception))

    def test_malformed_json_and_scope(self):
        for raw in (b"\xff", b"[]", b"invalid", b'{"done":false,"done":true}',
                    json.dumps(dict(LOCAL_REPLY, count=float("nan"))).encode()):
            self.send.return_value = raw
            with self.assertRaises(ValueError):
                propose(PACKET, OLLAMA)
        for bad in ("{}", '{"sum.py":"x","sum.py":"z"}', "not JSON", json.dumps(PACKET["files"]),
                    json.dumps(dict(FIX, extra="a")), '{"sum.py":42}', '{"sum.py":" "}',
                    json.dumps({"sum.py": "\ud800"}), json.dumps({"sum.py": FAKE_KEY})):
            self.send.return_value = json.dumps(dict(
                CLAUDE_REPLY, content=[dict(type="text", text=bad)])).encode()
            with self.subTest(content=bad), self.assertRaises(ValueError) as error:
                propose(PACKET, CLAUDE)
            self.assertNotIn(FAKE_KEY, str(error.exception))
        huge = dict(ANSWER, content=json.dumps({"sum.py": "é" * (providers.MAX_BYTES // 2 + 1)}))
        self.send.return_value = json.dumps(dict(LOCAL_REPLY, message=huge)).encode()
        with self.assertRaisesRegex(ValueError, "256 KiB"):
            propose(PACKET, OLLAMA)

    def test_model_reporting_and_optional_enforcement(self):
        for profile, reply in ((OPENAI, OPENAI_REPLY), (CLAUDE, CLAUDE_REPLY)):
            checked = dict(profile, response_models=["version-1", "version-2"])
            for reported in ("version-1", "alias", "other", "", None):
                self.send.return_value = json.dumps(dict(reply, model=reported)).encode()
                receipt = {"origin": "manual"}
                self.assertEqual(propose(PACKET, profile, receipt=receipt), EXPECTED)
                self.assertEqual(receipt, {"origin": "manual", "reported_model": reported or None})
                if reported == "version-1":
                    self.assertEqual(propose(PACKET, checked), EXPECTED)
                else:
                    with self.assertRaisesRegex(ValueError, "response_models"):
                        propose(PACKET, checked)
            self.send.return_value = json.dumps(reply).encode()
            with self.assertRaisesRegex(ValueError, "response_models"):
                propose(PACKET, checked)
            self.send.return_value = json.dumps(dict(reply, model=FAKE_KEY)).encode()
            receipt = {}
            with self.assertRaisesRegex(ValueError, "model ID"):
                propose(PACKET, profile, receipt=receipt)
            self.assertEqual(receipt, {})

    def test_ollama_tag_aliases(self):
        for target, reported in (("tiny", "tiny:latest"), ("tiny:latest", "tiny"),
                                 ("mac:5000/team/tiny", "mac:5000/team/tiny:latest"),
                                 ("tiny:v4", "tiny:v4")):
            self.send.return_value = json.dumps(dict(LOCAL_REPLY, model=reported)).encode()
            receipt = {}
            self.assertEqual(propose(PACKET, dict(OLLAMA, model=target), receipt=receipt), EXPECTED)
            self.assertEqual(receipt, {"reported_model": reported})
        for target in ("tiny:v4", "tiny:latest"):
            self.send.return_value = json.dumps(dict(LOCAL_REPLY, model=target + ":latest")).encode()
            with self.assertRaises(ValueError):
                propose(PACKET, dict(OLLAMA, model=target))

    def test_custom_adapter_public_copy_and_errors(self):
        receipt = {}
        self.assertEqual(propose(PACKET, CUSTOM, receipt=receipt), EXPECTED)
        self.assertEqual(receipt, {"reported_model": None})
        self.assertEqual(PACKET["files"]["sum.py"], "total = 0")
        self.assertEqual(CUSTOM["kind"], "custom")
        with patch.object(providers.importlib, "import_module") as load:
            callback = load.return_value.local_adapter
            for bad in (None, dict(EXPECTED, ticket="stale"), dict(EXPECTED, other=True),
                        dict(EXPECTED, files={}), dict(EXPECTED, files=PACKET["files"])):
                callback.return_value = bad
                with self.assertRaises(ValueError):
                    propose(PACKET, CUSTOM)
            callback.side_effect = RuntimeError(FAKE_KEY)
            with self.assertRaisesRegex(ValueError, "adapter failed") as error:
                propose(PACKET, CUSTOM)
            self.assertNotIn(FAKE_KEY, str(error.exception))
            load.side_effect = ImportError(FAKE_KEY)
            with self.assertRaisesRegex(ValueError, "cannot load"):
                propose(PACKET, CUSTOM)
        self.send.assert_not_called()
