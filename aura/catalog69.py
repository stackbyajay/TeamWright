"""Load a reviewed catalog with a separately supplied trust anchor, never a path to code."""
import hashlib
from pathlib import Path

from .engineering import digest, require
from .providers import _decode
from .toolcheck69 import ToolLibrary
from .diagnostics69 import select

# Independent review B of the bundled six recipes. Changes require new review.
BUNDLED_SHA256 = '85583f03c3140940f11c9eb189b618698ed5ae1e79ee742941fd2990112cfd10'


def load(path, trusted_sha256):
    """trusted_sha256 must come from the approving verifier outside the incoming JSON."""
    data=Path(path).read_bytes()
    require(hashlib.sha256(data).hexdigest()==trusted_sha256, 'catalog has no matching approval')
    record=_decode(data)
    require(set(record)=={'receipts','digests','reuse'}, 'unexpected catalog fields')
    require(all(type(x) is list for x in record.values()), 'bad catalog rows')
    keys=record['digests']
    require(0<len(keys)<=64 and len(keys)==len(set(keys)) and len(record['reuse'])==len(keys)
            and keys==[digest(r) for r in record['receipts']], 'receipt inventory mismatch')
    catalog=ToolLibrary(keys)
    for receipt in record['receipts']:
        require(receipt.get('author')=='synthesizer' and receipt.get('reviewer')=='independent-B',
                'incorrect review roles')
        training=receipt['training']
        more=(lambda:training[1]) if len(training)==2 else None
        replay=select(training[0],followup=more)
        require(replay['status']=='PROPOSED' and replay['proposal']==receipt['tool']
                and replay['evidence']==list(map(digest,training)), 'proposal not reproducible')
        catalog.register(receipt)
    return catalog
