import re


def parse(text):
    frames = []
    for row in text.splitlines():
        if not row.strip():
            continue
        fields = [item.strip() for item in row.split(',')]
        if len(fields) != 3 or any(not re.fullmatch(r'[+-]?[0-9]+', item) for item in fields):
            raise ValueError('invalid packet row')
        seq, left, right = map(int, fields)
        if not (0 <= seq <= 255 and -32768 <= left <= 32767 and -32768 <= right <= 32767):
            raise ValueError('packet value out of range')
        frames.append((seq, left, right))
    return frames
