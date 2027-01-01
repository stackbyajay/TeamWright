"""Independent trusted test control for the fixed DMA battery only."""


def plan(spans, limit, slots, head):
    def nonnegative(x):
        if type(x) is not int or x < 0:
            raise ValueError
    for x in (limit, slots, head):
        nonnegative(x)
    if not limit or head >= slots:
        raise ValueError
    runs = []
    for address, length in spans:
        nonnegative(address)
        nonnegative(length)
        if not length:
            continue
        if runs and runs[-1][1] == address:
            runs[-1][1] += length
        else:
            runs.append([address, address + length])
    # Traverse half-open intersections with pages, then partition each
    # intersection by its own limit-spaced grid.
    result = []
    cursor = head
    page_size = 4096
    for start, end in runs:
        first_page = start // page_size
        final_page = (end - 1) // page_size
        for page in range(first_page, final_page + 1):
            low = max(page * page_size, start)
            high = min((page + 1) * page_size, end)
            for piece in range(low, high, limit):
                if len(result) == slots:
                    raise OverflowError
                result.append((cursor, piece, min(high - piece, limit), False))
                cursor = (cursor + 1) % slots
    if result:
        result[-1] = (*result[-1][:3], True)
    return result, cursor
