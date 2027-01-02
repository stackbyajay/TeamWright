"""Public review example. Accept exactly one integer field and triple it."""


def build(data):
    if type(data) is dict and set(data) == {'n'} and type(data['n']) is int:
        return {'result': sum([data['n']] * 3)}
    raise ValueError()
