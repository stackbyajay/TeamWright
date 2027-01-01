def limits(max_clips, max_missing):
    pair = (max_clips, max_missing)
    if any(type(value) is not int or value < 0 for value in pair):
        raise ValueError('need non-negative integers')
    return pair
