def pack_byte(bits):
    return sum(bit << i for i, bit in enumerate(bits))
