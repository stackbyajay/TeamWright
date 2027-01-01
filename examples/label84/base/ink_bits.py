def ink_bits(row, cutoff):
    return [1 if x <= cutoff else 0 for x in row]
