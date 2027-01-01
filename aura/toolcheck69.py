"""Check a generated diagnostic against independent measurements before registration.

The verifier uses residuals at three independent coordinates to recover the unique
weights. It does not import the synthesizer or its prediction function.
"""
from copy import deepcopy
from .engineering import digest, require


def _points(data):
    require(type(data) is dict and set(data)=={'width','hits','actual'}, 'bad validation input')
    w,hits,output=data['width'],data['hits'],data['actual']
    require(type(w) is int and 1<=w<=2**31 and type(hits) is type(output) is list
            and 0<len(hits)==len(output)<=4096, 'bad validation dimensions')
    points=[]
    for i,(hit,result) in enumerate(zip(hits,output)):
        require(type(hit) is type(result) is int and -1<=hit<w and abs(result)<2**63,
                'bad validation values')
        if hit<0:
            require(result==-1,'clean period changed')
        else:
            points.append((i*w,hit,result))
    return points


def _derive(points):
    require(len(points)>=3, 'insufficient variation')
    x0,y0,z0=points[0]
    # Distinct recording positions ensure the first two points are distinct.
    dx,dy,dz=[v-base for v,base in zip(points[1],points[0])]
    for x,y,z in points[2:]:
        u,v,w=x-x0,y-y0,z-z0
        det=dx*v-u*dy
        if not det:
            continue
        a,ra=divmod(dz*v-w*dy,det)
        b,rb=divmod(dx*w-u*dz,det)
        require(ra==rb==0,'non-integral weights')
        return [a,b,z0-a*x0-b*y0]
    raise ValueError('dependent measurements')


def validate(proposal, training, challenge, *, author, reviewer):
    require(all(type(v) is str and v.strip() for v in (author,reviewer))
            and author.strip().casefold()!=reviewer.strip().casefold(), 'self approval')
    require(type(proposal) is dict and type(training) is list and 1<=len(training)<=2, 'bad submission')
    points=[p for sample in training for p in _points(sample)]
    held=_points(challenge)
    require(challenge['width'] not in [s['width'] for s in training] and
            -1 in challenge['hits'] and 0 in challenge['hits'], 'weak challenge')
    weights=_derive(held)
    require(all(abs(w)<=3 for w in weights) and weights not in
            ([1,1,0],[2,1,0],[1,2,0],[0,1,0],[1,-1,0]), 'outside discovery scope')
    require(digest(proposal)==digest(dict(schema='pcm.position.v1', weights=weights, clean=-1)),
            'proposal disagrees with independent measurements')
    a,b,c=weights
    require(all(z-c==x*a+y*b for x,y,z in points+held),'failed verification')
    require(any(x+y!=z for x,y,z in points) and any(x+y!=z for x,y,z in held), 'no failure')
    return dict(tool=deepcopy(proposal),training=deepcopy(training),challenge=deepcopy(challenge),
                author=author,reviewer=reviewer)


class ToolLibrary:
    """Use an external allowlist of reviewed receipt digests. Recheck bytes at lookup."""
    def __init__(self, approved):
        self._approved=frozenset(approved)
        self._entries={}

    def register(self, receipt):
        key=digest(receipt)
        require(key in self._approved, 'unapproved receipt')
        require(set(receipt)=={'tool','training','challenge','author','reviewer'}, 'bad receipt')
        checked=validate(receipt['tool'],receipt['training'],receipt['challenge'],
                         author=receipt['author'],reviewer=receipt['reviewer'])
        name='pcm-'+digest(checked['tool'])
        require(name not in self._entries, 'duplicate diagnostic')
        self._entries[name]=checked
        return name

    def programs(self):
        require(all(digest(r) in self._approved and n=='pcm-'+digest(r['tool'])
                    for n,r in self._entries.items()),'changed catalog')
        return {n:deepcopy(r['tool']) for n,r in self._entries.items()}
