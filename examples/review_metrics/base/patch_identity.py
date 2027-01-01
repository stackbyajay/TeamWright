"""Compare a provider record with the request."""


def same_patch(requested, reported):
    return requested[:2] == reported[:2]
