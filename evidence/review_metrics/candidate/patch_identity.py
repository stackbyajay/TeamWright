"""Compare a provider record with the request."""


def _valid_identity(record):
    if type(record) is not tuple or len(record) != 4:
        return False

    message_id, revision, position, total = record
    if type(message_id) is not str:
        return False
    local, _, domain = message_id.partition("@")
    if not local or not domain or "@" in domain:
        return False
    if any(char.isspace() or char in "<>" for char in message_id):
        return False

    return (
        type(revision) is int
        and type(position) is int
        and type(total) is int
        and revision > 0
        and 1 <= position <= total
    )


def same_patch(requested, reported):
    """Match all four fields exactly, rejecting either malformed identity."""
    return _valid_identity(requested) and _valid_identity(reported) and requested == reported
