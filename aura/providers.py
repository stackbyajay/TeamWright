"""One explicitly selected proposal source. Never submit or execute the reply.

Built-in clients make one direct, non-streaming POST. Timeouts apply per I/O.
Configuration is trusted. A custom adapter executes as the current OS user and
is responsible for its own network, credential and timeout handling.
"""

import http.client
import importlib
import ipaddress
import json
import os
import re
from threading import TIMEOUT_MAX
from urllib.parse import urlsplit

from .engineering import MAX_BYTES, require, unique_object
from .envelopes import decode_object


ENDPOINTS = {
    "ollama": "http://127.0.0.1:11434/api/chat",
    "openai": "https://api.openai.com/v1/chat/completions",
    "anthropic": "https://api.anthropic.com/v1/messages",
}
_MAX_RESPONSE = 1_048_576
_FIELDS = {"kind", "model", "endpoint", "key_env", "timeout", "adapter", "max_tokens", "token_field",
           "response_models", "num_thread"}
_NAME = r"[A-Za-z_][A-Za-z_0-9]*"
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_LAN = tuple(map(ipaddress.ip_network, (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7",
)))


def _local(address):
    return address.is_loopback or any(address in network for network in _LAN)


def _endpoint(value, kind, keyed):
    require(isinstance(value, str) and value.isascii() and value.isprintable()
            and not any(c in value for c in " ?#\\@"),
            "use a full endpoint URL without credentials, queries or fragments")
    try:
        url = urlsplit(value)
        host, port = url.hostname, url.port
    except ValueError:
        raise ValueError("invalid endpoint host or port") from None
    require(url.scheme in ("http", "https") and host and url.path.startswith("/")
            and not url.netloc.endswith(":") and port != 0 and "%" not in host,
            "use a full HTTP(S) endpoint including the API path")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is None:
        require(len(host) <= 253 and all(re.fullmatch(_LABEL, x) for x in host.split("."))
                and not re.fullmatch(r"[0-9.]+", host), "invalid endpoint hostname")
    authority = f"[{host}]" if ":" in host else host
    if port:
        authority += f":{port}"
    require(url.netloc.lower() == authority, "invalid endpoint authority")
    loopback = host == "localhost" or (address is not None and address.is_loopback)
    if kind == "ollama":
        require(host != "ollama.com" and not host.endswith(".ollama.com"),
                "select a trusted local Ollama daemon")
        if url.scheme == "http" and address is not None:
            require(_local(address), "use a private Ollama address or HTTPS")
    if kind == "anthropic" or (kind == "openai" and not loopback):
        require(keyed, "configure key_env for this provider")
    if keyed and not loopback:
        require(url.scheme == "https", "API keys require HTTPS outside loopback")
    return url


def _model_name(value):
    return isinstance(value, str) and value and value == value.strip() and value.isprintable()


def _ollama_name(model):
    # A registry prefix may include a port. Only the last path component has a tag.
    leaf = model.rsplit("/", 1)[-1]
    require(leaf and leaf.count(":") <= 1 and not leaf.startswith(":") and not leaf.endswith(":")
            and not leaf.lower().removesuffix(":latest").endswith(("-cloud", ":cloud")),
            "select an installed local Ollama model with at most one tag")
    return model.removesuffix(":latest")


def _settings(profile):
    require(isinstance(profile, dict) and profile.keys() <= _FIELDS,
            "invalid provider profile or unknown field, use key_env for credentials")
    kind = profile.get("kind")
    require(kind in (*ENDPOINTS, "custom"), "choose ollama, openai, anthropic or custom")
    model = profile.get("model")
    require(_model_name(model), "specify a model name")
    if kind == "ollama":
        _ollama_name(model)
    if "num_thread" in profile:
        require(kind == "ollama" and type(profile["num_thread"]) is int and profile["num_thread"] > 0,
                "num_thread requires a positive Ollama thread count")
    if "response_models" in profile:
        allowed = profile["response_models"]
        require(kind in ("openai", "anthropic") and isinstance(allowed, list) and allowed
                and all(_model_name(name) for name in allowed),
                "response_models requires a nonempty list of OpenAI or Anthropic model IDs")
    timeout = profile.get("timeout", 60)
    require(type(timeout) in (int, float) and 0 < timeout <= TIMEOUT_MAX,
            "timeout must be positive, finite seconds within the socket limit")
    if "max_tokens" in profile:
        require(type(profile["max_tokens"]) is int and profile["max_tokens"] > 0,
                "max_tokens must be a positive integer")
    if "token_field" in profile:
        require(kind == "openai" and "max_tokens" in profile and
                profile["token_field"] in ("max_tokens", "max_completion_tokens"),
                "choose a supported Chat Completions token field with an explicit limit")
    if "key_env" in profile:
        require(isinstance(profile["key_env"], str) and re.fullmatch(_NAME, profile["key_env"]),
                "key_env must name an environment variable")
    if kind == "custom":
        adapter = profile.get("adapter")
        require(isinstance(adapter, str) and re.fullmatch(rf"{_NAME}(?:\.{_NAME})*:{_NAME}", adapter),
                "set adapter to a trusted module:function")
        if "endpoint" not in profile:
            return None
    else:
        require("adapter" not in profile, "only a custom profile accepts adapter")
    return _endpoint(profile.get("endpoint", ENDPOINTS.get(kind)), kind, "key_env" in profile)


def validate(profile: dict) -> None:
    """Check settings only. No imports of adapters, env lookup, DNS or network."""
    _settings(profile)


def _packet(packet):
    fields = ("ticket", "brief", "instructions")
    require(isinstance(packet, dict) and all(isinstance(packet.get(k), str)
            and packet[k].strip() for k in fields), "invalid engineering packet")
    public = {k: packet[k] for k in fields}
    for key in ("files", "public_tests"):
        items = packet.get(key)
        require(isinstance(items, dict) and all(
            isinstance(p, str) and p and isinstance(v, str) for p, v in items.items()
        ), f"invalid packet {key}")
        public[key] = items.copy()
    require(public["files"], "no candidate files")
    return public


def _payload(packet, profile):
    system = (packet["instructions"] + "\nFor this adapter the host supplies the ticket. "
              "Return only a JSON object mapping each original source path directly to "
              "complete replacement text. No tests, ticket, code fences or commentary.")
    user = json.dumps({k: packet[k] for k in ("brief", "files", "public_tests")})
    files = packet["files"]
    schema = dict(type="object", required=list(files), additionalProperties=False,
                  properties={p: {"type": "string"} for p in files})
    return _chat_payload(profile, system, user, schema)


def _chat_payload(profile, system, user, output_format):
    body = dict(model=profile["model"], stream=False, messages=[dict(role="user", content=user)])
    if profile["kind"] == "anthropic":
        body.update(system=system, max_tokens=profile.get("max_tokens", 4096))
    else:
        body["messages"].insert(0, dict(role="system", content=system))
        if profile["kind"] == "ollama":
            body["format"] = output_format
            body["options"] = {"temperature": 0}
            if "num_thread" in profile:
                body["options"]["num_thread"] = profile["num_thread"]
            if "max_tokens" in profile:
                body["options"]["num_predict"] = profile["max_tokens"]
        elif "max_tokens" in profile:
            body[profile.get("token_field", "max_completion_tokens")] = profile["max_tokens"]
    return json.dumps(body).encode()


class ProviderTimeout(ValueError):
    """Distinguish a transport timeout without disclosing the original error."""


def _request(url, profile, key, body):
    headers = {"Content-Type": "application/json"}
    kind = profile["kind"]
    if kind == "anthropic":
        headers.update({"anthropic-version": "2023-06-01", "x-api-key": key})
    elif key:
        headers["Authorization"] = f"Bearer {key}"
    plain = url.scheme == "http"
    client = http.client.HTTPConnection if plain else http.client.HTTPSConnection
    conn = client(url.hostname, url.port, timeout=profile.get("timeout", 60))
    try:
        conn.set_debuglevel(0)
        # Check the actual peer before sending bytes, including for Mac .local names.
        if plain:
            conn.connect()
            peer = ipaddress.ip_address(conn.sock.getpeername()[0])
            require(peer.is_loopback or (kind == "ollama" and not key
                    and url.hostname != "localhost" and _local(peer)),
                    "HTTP requires loopback or unkeyed private Ollama, otherwise use HTTPS")
        conn.request("POST", url.path, body, headers)
        with conn.getresponse() as response:
            if response.status != 200:
                hint = "check the endpoint, model and request options"
                if response.status in (401, 403):
                    hint = "check key_env and model permissions"
                elif response.status == 429:
                    hint = "check quota and rate limits"
                elif 300 <= response.status < 400:
                    hint = "set the final endpoint URL, redirects are disabled"
                raise ValueError(f"{kind} returned HTTP {response.status}, {hint}")
            expected = response.length
            raw = response.read(_MAX_RESPONSE + 1)
            require(len(raw) <= _MAX_RESPONSE, "provider response exceeds 1 MiB")
            require(expected is None or len(raw) == expected, "incomplete provider response")
            return raw
    except TimeoutError:
        raise ProviderTimeout(f"{kind} request failed (TimeoutError), check endpoint and timeout") from None
    except (OSError, OverflowError, http.client.HTTPException) as exc:
        raise ValueError(f"{kind} request failed ({type(exc).__name__}), check endpoint and timeout") from None
    finally:
        conn.close()


def _invalid_constant(value):
    raise ValueError("non-finite JSON number")


def _decode(text):
    try:
        if isinstance(text, bytes):
            text = text.decode("utf-8")
        data = json.loads(text, object_pairs_hook=unique_object, parse_constant=_invalid_constant)
    except (TypeError, ValueError, RecursionError):
        raise ValueError("expected valid UTF-8 JSON without duplicate fields") from None
    require(isinstance(data, dict), "expected a JSON object")
    return data


def _reported_model(reply, profile, key):
    require("error" not in reply, "provider returned an error, check model and options")
    model = reply.get("model")
    if model == "":
        model = None
    if model is not None:
        require(_model_name(model) and (not key or key not in model), "invalid reported model ID")
    if profile["kind"] == "ollama":
        require(model and _ollama_name(model) == _ollama_name(profile["model"])
                and not (reply.get("remote_model") or reply.get("remote_host")),
                "unexpected Ollama model, check the local daemon")
    if "response_models" in profile:
        require(model in profile["response_models"],
                "missing or unexpected reported model, check response_models")
    return model


def _content(reply, kind):
    if kind == "anthropic":
        blocks = reply.get("content")
        require(reply.get("role") == "assistant" and reply.get("stop_reason") == "end_turn"
                and isinstance(blocks, list), "incomplete Anthropic assistant message")
        texts = []
        for block in blocks:
            require(isinstance(block, dict), "invalid Anthropic content")
            if block.get("type") in ("thinking", "redacted_thinking"):
                continue
            require(block.get("type") == "text" and isinstance(block.get("text"), str),
                    "expected Anthropic text output")
            texts.append(block["text"])
        return "".join(texts)
    if kind == "ollama":
        require(reply.get("done") is True and reply.get("done_reason", "stop") == "stop",
                "incomplete Ollama reply")
        message = reply.get("message")
    else:
        choices = reply.get("choices")
        require(isinstance(choices, list) and len(choices) == 1 and isinstance(choices[0], dict)
                and choices[0].get("finish_reason") == "stop", "expected one complete OpenAI choice")
        message = choices[0].get("message")
    require(isinstance(message, dict) and message.get("role") == "assistant"
            and isinstance(message.get("content"), str) and not message.get("tool_calls")
            and not message.get("function_call") and not message.get("refusal"),
            f"expected {kind} assistant text without tool calls or refusal")
    return message["content"]


def _custom(packet, profile):
    module, function = profile["adapter"].split(":")
    try:
        callback = getattr(importlib.import_module(module), function)
    except (TimeoutError, ProviderTimeout):
        raise ProviderTimeout("custom adapter timed out during loading") from None
    except Exception:
        raise ValueError("cannot load custom adapter, check installation and module:function") from None
    require(callable(callback), "custom adapter must be callable")
    try:
        return callback(packet, profile.copy())
    except (TimeoutError, ProviderTimeout):
        raise ProviderTimeout("custom adapter timed out") from None
    except Exception:
        raise ValueError("custom adapter failed, check its configuration") from None


def _key(profile):
    key = None
    if "key_env" in profile:
        key = os.environ.get(profile["key_env"])
        require(key and re.fullmatch(r"[!-~]+", key), "set the environment variable named by key_env")
    return key


def lead(request, instructions, profile):
    """Request a JSON draft. No project sources, tests or execution ticket."""
    url = _settings(profile)
    if profile['kind']=='custom':
        packet = dict(ticket='planning-only', files={'plan.json':'{}'}, brief=request,
                      public_tests={}, instructions=instructions)
        data = propose(packet, profile)
        return _decode(data['files']['plan.json']), None
    key = _key(profile)
    body = _chat_payload(profile, instructions, request, 'json')
    reply = _decode(_request(url, profile, key, body))
    model = _reported_model(reply, profile, key)
    if profile['kind']=='ollama' and 'max_tokens' in profile and 'eval_count' in reply:
        count = reply['eval_count']
        require(type(count) is int and 0<count<=profile['max_tokens'],
                'reported generation outside the approved budget')
    data = decode_object(_content(reply, profile['kind']),_decode)
    require(not key or key not in json.dumps(data,ensure_ascii=False), 'credential echoed in draft')
    return data, model


def propose(packet: dict, profile: dict, *, receipt=None, usage=None) -> dict:
    """Return ticket and files. Optionally record the provider's model ID separately."""
    require(receipt is None or isinstance(receipt, dict), "receipt must be a dictionary")
    url = _settings(profile)
    public = _packet(packet)
    model = None
    key = _key(profile)
    if profile["kind"] == "custom":
        result = _custom(public, profile)
        require(isinstance(result, dict) and result.keys() == {"files", "ticket"}
                and result["ticket"] == packet["ticket"], "invalid custom proposal or stale ticket")
        files = result["files"]
    else:
        reply = _decode(_request(url, profile, key, _payload(public, profile)))
        model = _reported_model(reply, profile, key)
        if usage is not None and profile['kind']=='ollama':
            for metric, field in [('prompt_eval_count','input_tokens'),('eval_count','output_tokens')]:
                value = reply.get(metric)
                if type(value) is int and value >= 0:
                    usage[field] = value
            # Optional local telemetry, stored on the same bound request receipt.
            for metric, field in [('load_duration','load_ns'), ('prompt_eval_duration','prompt_eval_ns'),
                                  ('eval_duration','generation_ns')]:
                value = reply.get(metric)
                if type(value) is int and 0 <= value < 10**15:
                    usage[field] = value
        files = decode_object(_content(reply, profile["kind"]),_decode)
    require(isinstance(files, dict) and files.keys() == packet["files"].keys(),
            "proposal must replace exactly the assigned files")
    require(files != packet["files"], "provider proposed no change")
    for source in files.values():
        require(isinstance(source, str) and source.strip(), "expected nonempty replacement text")
        require(not key or key not in source, "provider echoed credential in proposal")
        try:
            require(len(source.encode("utf-8")) <= MAX_BYTES, "replacement file exceeds 256 KiB")
        except UnicodeError:
            raise ValueError("replacement text must be UTF-8") from None
    if receipt is not None:
        receipt["reported_model"] = model
    return {"ticket": packet["ticket"], "files": files.copy()}
