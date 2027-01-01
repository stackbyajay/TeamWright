"""Synthetic control replies. No network. The live experiment never imports this module."""
from aura import label84 as h

CORRECT={'ink_bits.py':'''def ink_bits(row, cutoff):
    return [int(x < cutoff) for x in row]
''','pack_byte.py':'''def pack_byte(bits):
    return sum(bit << (7-i) for i, bit in enumerate(bits))
''','encode_rows.py':'''def encode_rows(rows, cutoff):
    result = []
    for row in rows:
        bits = ink_bits(row, cutoff)
        result.extend(pack_byte(bits[i:i+8]) for i in range(0,len(bits),8))
    return result
'''}
def reply(arm,role,turn):
    if role=='diagnosis':
        if turn==1:return h.explain(h.EXPECTED)
        return h.explain(('inclusive','lsb','continuous'))
    source=h.START if role in ('a','whole') and turn==1 else CORRECT
    return {k:source[k] for k in h.files(role)}
