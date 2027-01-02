"""Trusted public-practice fixtures. Keep all controls out of worker packets.

Each tuple holds two conforming programs and one plausible faulty program.
The latter models a semantic error or an unjustified implementation limit.
"""
from textwrap import dedent, indent


def _variants(parameters, first, second, faulty):
    header = f'def solve({parameters}):\n'
    return tuple(header + indent(dedent(body).strip(), '    ') + '\n'
                 for body in (first, second, faulty))


CONTROLS = {
    'audio-01': _variants('samples, factor',
        'return [v * factor for v in samples]',
        '''out = []
for sample in samples:
    out.append(factor * sample)
return out''',
        'return [max(-32768, min(32767, v * factor)) for v in samples]'),

    'audio-02': _variants('samples, cap',
        'return [min(cap, v) for v in samples]',
        'return [v if v <= cap else cap for v in samples]',
        'return [min(v, cap & 255) for v in samples]'),

    'audio-03': _variants('samples',
        'return [x if i % 2 == 0 else -x for i, x in enumerate(samples)]',
        '''out = samples.copy()
for i in range(1, len(out), 2):
    out[i] = -out[i]
return out''',
        'return [min(32767, -v) if i % 2 else v for i, v in enumerate(samples)]'),

    'audio-04': _variants('stereo',
        'return [(stereo[i] + stereo[i+1]) // 2 for i in range(0, len(stereo), 2)]',
        'return [a + (b - a) // 2 for a, b in zip(stereo[::2], stereo[1::2])]',
        '''out = []
for left, right in zip(stereo[::2], stereo[1::2]):
    total = ((left + right + 32768) & 65535) - 32768
    out.append(total // 2)
return out'''),

    'state-01': _variants('events',
        '''active = set()
counts = []
for event in events:
    if event > 0:
        active.add(event)
    elif event < 0:
        active.discard(-event)
    counts.append(len(active))
return counts''',
        '''subscriptions = {}
counts = []
for event in events:
    if event > 0:
        subscriptions[event] = True
    elif event < 0:
        subscriptions.pop(-event, None)
    counts.append(len(subscriptions))
return counts''',
        '''active = set()
out = []
for event in events:
    slot = abs(event) & 255
    if event > 0:
        active.add(slot)
    elif event < 0:
        active.discard(slot)
    out.append(len(active))
return out'''),

    'state-02': _variants('commands',
        'return sum(v == 1 and (i == 0 or commands[i-1] != 1) for i, v in enumerate(commands))',
        '''runs = 0
inside = False
for v in commands:
    if v == 1 and not inside:
        runs += 1
    inside = v == 1
return runs''',
        '''count = previous = 0
for v in commands:
    if v == 1 and previous != 1:
        count = (count + 1) & 255
    previous = v
return count'''),

    'state-03': _variants('stream',
        'return stream.count(1) % 2',
        '''lamp = 0
for symbol in stream:
    if symbol == 1:
        lamp ^= 1
return lamp''',
        'return stream[:8].count(1) & 1'),

    'state-04': _variants('events',
        '''length = 0
for event in events:
    if event == 1:
        length += 1
    elif event == 2 and length:
        length -= 1
return length''',
        '''balance = minimum = 0
for event in events:
    balance += (event == 1) - (event == 2)
    minimum = min(minimum, balance)
return balance - minimum''',
        '''queued = 0
for event in events:
    if event == 1:
        queued = min(16, queued + 1)
    elif event == 2:
        queued = max(0, queued - 1)
return queued'''),

    'bitmasks-01': _variants('value, index',
        'return value | (1 << index)',
        'return value if (value >> index) & 1 else value + 2 ** index',
        'return (value + (1 << index)) & 255'),

    'bitmasks-02': _variants('value, mask',
        'return int((value & mask) == mask)',
        'return int((mask & ~value) == 0)',
        'return int(mask != 0 and value & mask == mask)'),

    'bitmasks-03': _variants('value, width',
        'return (value & ((1 << width) - 1)).bit_count()',
        'return sum((value >> i) & 1 for i in range(width))',
        'return (value >> (8 - width)).bit_count()'),

    'bitmasks-04': _variants('value',
        'return ((value & 15) << 4) | (value >> 4)',
        'return (value % 16) * 16 + value // 16',
        'return (value << 4) | (value >> 4)'),

    'timing-01': _variants('duration, period',
        'return (duration + period - 1) // period',
        'return -(-duration // period)',
        'return int((duration + period - 1) / period)'),

    'timing-02': _variants('durations',
        '''out = []
elapsed = 0
for duration in durations:
    elapsed += duration
    out.append(elapsed)
return out''',
        '''out = durations.copy()
for i in range(1, len(out)):
    out[i] += out[i - 1]
return out''',
        '''out = []
elapsed = 0
for duration in durations:
    elapsed = (elapsed + duration) & 65535
    out.append(elapsed)
return out'''),

    'timing-03': _variants('times, epoch',
        'return [stamp - epoch for stamp in times]',
        '''out = times.copy()
for i in range(len(out)):
    out[i] -= epoch
return out''',
        'return [((t - epoch + 2**31) % 2**32) - 2**31 for t in times]'),

    'timing-04': _variants('hour, minute',
        'return hour * 60 + minute',
        'return (hour * 3600 + minute * 60) // 60',
        'return hour % 12 * 60 + minute'),

    'boundaries-01': _variants('size, offset',
        'return offset % size',
        'return offset - (offset // size) * size',
        'return offset - int(offset / size) * size'),

    'boundaries-02': _variants('values, key',
        'return values.count(key)',
        'return sum(v == key for v in values)',
        'return sum((v & 255) == (key & 255) for v in values)'),

    'boundaries-03': _variants('a, b',
        'return abs(a - b)',
        'return max(a, b) - min(a, b)',
        'return abs(((a - b + 32768) & 65535) - 32768)'),

    'boundaries-04': _variants('count, step',
        'return [i * step for i in range(1, count + 1)]',
        'return list(range(step, step * (count + 1), step))',
        'return [(i * step) & 0xffffffff for i in range(1, count + 1)]'),
}
