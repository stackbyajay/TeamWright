"""Independent positive control. Select the nearest allowed epoch."""
def unwrap(readings):
    if not isinstance(readings, list) or any(type(x) is not int or not 0 <= x <= 65535 for x in readings):
        raise ValueError
    if not readings:
        return []
    accepted = readings[:1]
    for raw in readings[1:]:
        base = (accepted[-1] >> 16) << 16
        for epoch in (base, base + 65536):
            if accepted[-1] < epoch + raw < accepted[-1] + 32768:
                accepted.append(epoch + raw)
                break
    return accepted
