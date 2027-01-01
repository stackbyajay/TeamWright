def pack_byte(bits):
    return sum(bit << (7 - i) for i, bit in enumerate(bits))