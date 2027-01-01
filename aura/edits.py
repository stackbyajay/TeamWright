"""Static single-module line edits for a reviewed draft. No submitted code runs here."""
from io import StringIO

from .engineering import MAX_BYTES, check_sources, require
from .patch_policy import eligibility


def numbered(text: str) -> str:
    """Label physical Python lines for display. Keep indentation after the bar."""
    require(isinstance(text, str), 'expected source text')
    # splitlines() also splits form feeds and Unicode separators within strings.
    lines = StringIO(text, newline=None)
    return '\n'.join(f'{i}|' + line.removesuffix('\n') for i, line in enumerate(lines, 1))


def schema() -> dict:
    """The caller validates the top-level response and retains the separate cause."""
    line = dict(type='integer', minimum=1)
    item = dict(type='object', additionalProperties=False, required=['start', 'end', 'text'],
                properties=dict(start=line, end=line, text=dict(type='string')))
    return dict(type='object', additionalProperties=False, required=['cause', 'edits'],
                properties=dict(cause=dict(type='string'),
                                edits=dict(type='array', minItems=1, items=item)))


def apply(files: dict[str, str], edits: list[dict]) -> dict[str, str]:
    """Return an inspection candidate. All inclusive ranges refer to the original.

    Empty text deletes the range. Replacement lines use the last replaced line's
    terminator, or LF internally when the last line has no terminator. A single
    trailing newline is optional. Unedited lines retain their original bytes.
    Leave at least one nonblank, noncomment line outside all edit ranges.
    """
    check_sources(files)
    require(len(files) == 1, 'expected a single module')
    (name, source), = files.items()
    lines = StringIO(source, newline='').readlines()
    require(isinstance(edits, list) and 0 < len(edits) <= len(lines), 'invalid edit count')
    for edit in edits:
        require(isinstance(edit, dict) and set(edit) == {'start', 'end', 'text'},
                'return only start, end and text per edit')
        start, end = edit['start'], edit['end']
        require(type(start) is int and type(end) is int and 1 <= start <= end <= len(lines),
                'expected inclusive line numbers in the original module')
        require(isinstance(edit['text'], str), 'replacement must be text')

    untouched, parts = [], []
    cursor = size = 0
    for edit in sorted(edits, key=lambda e: e['start']):
        start, end = edit['start'] - 1, edit['end']
        require(start >= cursor, 'overlapping edits')
        unchanged = lines[cursor:start]
        untouched.extend(unchanged)
        parts.extend(unchanged)
        cursor = end
        if edit['text']:
            last = lines[end - 1]
            ending = last[len(last.rstrip('\r\n')):]
            text = edit['text'].replace('\r\n', '\n').replace('\r', '\n').removesuffix('\n')
            replacement = text.replace('\n', ending or '\n') + ending
            size += len(replacement.encode())
            require(size <= MAX_BYTES, 'oversized edits')
            parts.append(replacement)

    untouched.extend(lines[cursor:])
    require(any(line.strip() and not line.lstrip().startswith('#') for line in untouched),
            'keep at least one original code line outside edit ranges')
    parts.extend(lines[cursor:])
    candidate = {name: ''.join(parts)}
    require(eligibility(files, candidate) == 'REVIEW', 'expected a valid functional edit')
    return candidate
