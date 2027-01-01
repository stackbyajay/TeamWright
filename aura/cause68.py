"""Test each known arithmetic fault against measured positions, without the answer column."""
from .engineering import require

NAMES = ('double_start', 'double_local', 'omit_start', 'subtract_local')


def discriminate(width, local_hits, observed):
    """Return a unique explanation only when measurements exclude all alternatives."""
    require(type(width) is int and width > 0, 'invalid period width')
    require(type(local_hits) is list and type(observed) is list and len(local_hits) == len(observed),
            'incomplete measurements')
    require(all(type(n) is int and -1 <= n < width for n in local_hits)
            and all(type(n) is int for n in observed), 'invalid measurement')
    predictions = {name:[] for name in NAMES}
    nominal = []
    for i,hit in enumerate(local_hits):
        start = width * i
        nominal.append(-1 if hit == -1 else start + hit)
        values = (start * 2 + hit, start + hit * 2, hit, start - hit)
        for name, position in zip(NAMES, values, strict=True):
            predictions[name].append(-1 if hit == -1 else position)
    matches = [name for name,values in predictions.items() if values == observed]
    if observed == nominal:
        status = 'NO_FAILURE'
    elif not matches:
        status = 'UNKNOWN'
    elif len(matches) > 1:
        status = 'AMBIGUOUS'
    else:
        status = 'UNIQUE'
    return dict(status=status, cause=matches[0] if status == 'UNIQUE' else None,
                matches=matches, predictions=predictions,
                first_conflict={name:next((i for i,value in enumerate(values)
                                          if observed[i] != value), None)
                                for name,values in predictions.items()})


def explain(case, claim):
    """A retrospective counterexample cannot replace an incorrect live diagnosis."""
    require(claim in NAMES, 'unrecognized claim')
    rows = case['trace']
    assessment = discriminate(case['main'][1], [r['local'] for r in rows], [r['observed'] for r in rows])
    wrong = assessment['first_conflict'][claim]
    example = None if wrong is None else dict(period=wrong, observed=rows[wrong]['observed'],
                      predicted=assessment['predictions'][claim][wrong], local=rows[wrong]['local'])
    return dict(assessment, claim=claim, counterexample=example, model_credit=False)
