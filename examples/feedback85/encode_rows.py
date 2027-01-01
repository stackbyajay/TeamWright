def encode_rows(rows, cutoff):
    bits = []
    for row in rows:
        bits.extend(ink_bits(row, cutoff))
    result = []
    for i in range(0, len(bits), 8):
        group = bits[i:i+8]
        if group:
            result.append(pack_byte(group))
    return result