"""Route measured PCM failures to available diagnostics. Generated tools are data only."""
from itertools import product

from .cause68 import discriminate
from .engineering import digest, require


def observations(width, hits, actual):
    """Project only measured values. Each item is a separate recording."""
    require(type(width) is int and 0 < width <= 2**31, 'invalid period width')
    require(type(hits) is list and type(actual) is list and len(hits)==len(actual)<=4096,
            'invalid measurement count')
    require(all(type(n) is int and -1 <= n < width for n in hits)
            and all(type(n) is int and abs(n)<2**63 for n in actual), 'invalid measurements')
    return dict(width=width, hits=hits.copy(), actual=actual.copy())


def clean(trace):
    require(type(trace) is dict and set(trace)=={'width','hits','actual'}, 'unexpected fields')
    return observations(**trace)


def program(a, b, c):
    require(all(type(n) is int and -3 <= n <= 3 for n in (a,b,c)), 'unbounded coefficient')
    return dict(schema='pcm.position.v1', weights=[a,b,c], clean=-1)


def predict(tool, trace):
    data=clean(trace)
    require(type(tool) is dict and type(tool.get('weights')) is list and len(tool['weights'])==3,
            'bad program')
    a,b,c=tool['weights']
    require(digest(tool)==digest(program(a,b,c)), 'unsupported program')
    return [-1 if hit<0 else a*i*data['width']+b*hit+c for i,hit in enumerate(data['hits'])]


def _consistent(tool, recordings):
    return all(predict(tool,rec)==rec['actual'] for rec in recordings)


def _fit(recordings):
    # Early stop once two candidates show the observation cannot identify a program.
    fits=[]
    for a,b,c in product(range(-3,4),repeat=3):
        tool=program(a,b,c)
        if _consistent(tool,recordings):
            fits.append(tool)
            if len(fits)==2:
                break
    return fits


def _known(rec):
    return discriminate(rec['width'],rec['hits'],rec['actual'])


def _lookup(records, tools):
    known=set.intersection(*(set(_known(r)['matches']) for r in records))
    extra={name for name,tool in tools.items() if _consistent(tool,records)}
    return sorted(known | extra)


def select(trace, *, catalog=None, followup=None, budget=4):
    """Take the cheapest justified next step. A proposed program is never an approval.

    A follow-up is a callable supplying one separately measured recording, invoked
    only on unresolved observations. A catalog must be a verified ToolLibrary.
    """
    from .toolcheck69 import ToolLibrary
    require(type(budget) is int and 0 <= budget <= 4, 'bad work limit')
    require(catalog is None or type(catalog) is ToolLibrary, 'unverified catalog')
    records=[clean(trace)]
    steps=[]
    tools={} if catalog is None else catalog.programs()

    def result(status, **details):
        return dict(status=status, steps=steps.copy(), evidence=[digest(r) for r in records], **details)

    while True:
        if len(steps)>=budget:
            return result('LIMIT')
        steps.append('compare')
        if all(_known(r)['status']=='NO_FAILURE' for r in records):
            return result('NO_FAILURE')
        matches=_lookup(records,tools)
        # One known label may still coincide with a different, previously unseen
        # affine behavior. A sparse trace is not a unique diagnosis.
        if len(matches)==1 and len(_fit(records))==1:
            return result('MATCH', tool=matches[0],
                          origin='registry' if matches[0] in tools else 'built-in')
        if followup is not None and len(records)==1:
            if len(steps)>=budget:
                return result('LIMIT')
            steps.append('measure')
            more=clean(followup())
            require(digest(more)!=digest(records[0]), 'duplicate measurement')
            records.append(more)
            continue
        if matches:
            return result('AMBIGUOUS')
        if len(steps)>=budget:
            return result('LIMIT')
        steps.append('synthesize')
        fits=_fit(records)
        if not fits:
            return result('UNKNOWN')
        if len(fits)>1:
            return result('AMBIGUOUS')
        return result('PROPOSED', proposal=fits[0])
