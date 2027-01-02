"""Read PCM period events from a JSON Lines capture."""

import json
import re


_STREAM = re.compile(r"[A-Za-z0-9_-]{1,32}")


def _unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate key")
        obj[key] = value
    return obj


def _event(line):
    row = json.loads(line, object_pairs_hook=_unique_object)
    if not isinstance(row, dict) or row.keys() != {"stream", "seq"}:
        raise ValueError("expected an object containing only stream and seq")
    stream, seq = row["stream"], row["seq"]
    if not isinstance(stream, str) or not _STREAM.fullmatch(stream):
        raise ValueError("invalid stream name")
    if type(seq) is not int or not 0 <= seq <= 65535:
        raise ValueError("expected an unsigned 16-bit integer for seq")
    return stream, seq


def parse(text):
    """Return (stream, seq) pairs in file order, or raise ValueError on a bad row."""
    if not isinstance(text, str):
        raise ValueError("expected text")
    events = []
    # Split only on LF. The CR in a CRLF pair is valid trailing JSON whitespace.
    for number, line in enumerate(text.split("\n"), start=1):
        if not line.strip(" \t\r"):
            continue
        try:
            events.append(_event(line))
        except (ValueError, RecursionError) as exc:
            raise ValueError(f"line {number}: {exc}") from exc
    return events
