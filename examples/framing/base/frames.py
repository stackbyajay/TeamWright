def decode(chunks, carry=b''):
    if type(chunks) is not list or type(carry) is not bytes:
        raise ValueError
    if any(type(chunk) is not bytes for chunk in chunks):
        raise ValueError

    payloads = []
    pending = bytearray()
    for chunk in [carry, *chunks]:
        pending.extend(chunk)
        offset = 0
        while offset < len(pending):
            if offset + 2 > len(pending):
                offset = len(pending)
                break
            size = int.from_bytes(pending[offset:offset + 2], 'big')
            end = offset + 2 + size
            if end > len(pending):
                break
            payloads.append(bytes(pending[offset + 2:end]))
            offset = end
        del pending[:offset]
    return payloads, bytes(pending)
