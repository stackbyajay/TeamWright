"""Trusted positive control for the local framing assignment."""


def decode(chunks, carry=b''):
    if type(carry) is not bytes or type(chunks) is not list:
        raise ValueError('expected bytes carry and a list of chunks')
    if any(type(piece) is not bytes for piece in chunks):
        raise ValueError('expected bytes chunks')

    stream = carry + b''.join(chunks)
    payloads = []
    start = 0
    while start + 2 <= len(stream):
        size = (stream[start] << 8) | stream[start + 1]
        end = start + 2 + size
        if end > len(stream):
            break
        payloads.append(stream[start + 2:end])
        start = end
    return payloads, stream[start:]
