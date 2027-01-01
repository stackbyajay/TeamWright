"""Accept plain text or one complete Markdown code block, without repairs.

This recognises a transfer format only. The original decoder or verifier
remains responsible for validity and content checks.
"""
import re

_MAX_BYTES = 1 << 20
_REFUSED = ('REFUSED', None)
_OPEN = re.compile(r'```(python|json)?\r?\n')
_CLOSE = re.compile(r'(?m)^```(?:\r?\n)?\Z')


def split(raw: str, language: str) -> tuple[str, str | None]:
    """Preserve all original text for plain input and all interior bytes for a block."""
    if (language not in ('python', 'json') or type(raw) is not str
            or not 0 < len(raw) <= _MAX_BYTES or raw.isspace()):
        return _REFUSED
    try:
        if len(raw.encode('utf-8')) > _MAX_BYTES:
            return _REFUSED
    except UnicodeError:
        return _REFUSED
    if '```' not in raw and '~~~' not in raw:
        return 'PLAIN', raw
    opening = _OPEN.match(raw)
    if not opening or opening.group(1) not in (None, language):
        return _REFUSED
    closing = _CLOSE.search(raw, opening.end())
    if not closing or closing.start() <= opening.end():
        return _REFUSED
    payload = raw[opening.end():closing.start()]
    if payload.isspace() or '```' in payload or '~~~' in payload:
        return _REFUSED
    return 'FENCED', payload


def decode_object(text, decoder):
    """Use the same strict JSON object decoder on the complete input or one block."""
    try:
        value = decoder(text)
    except ValueError:
        kind, payload = split(text, 'json')
        if kind != 'FENCED':
            raise
        value = decoder(payload)
    if not isinstance(value, dict):
        raise ValueError('expected a JSON object')
    return value
