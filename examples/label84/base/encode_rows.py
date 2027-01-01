def encode_rows(rows, cutoff):
    bits = []
    for row in rows:
        bits.extend(ink_bits(row, cutoff))
    return [pack_byte(bits[i:i+8]) for i in range(0, len(bits), 8)]
