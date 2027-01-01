"""One correction from an archived public rejection, with no proposed edit."""
from hashlib import sha256
from math import isfinite

from . import label84, providers, row87, row88
from .engineering import digest, require

ARMS = row87.ARMS
profile = row88.profile
SOURCE = 'ece3735e4fbd4ababde56cb9719c7e2c7013b1dbc9ce68eb61c843c11ebfc113'


def feedback(source, expected, public):
    """Allow only the exact previous function and measured public observations."""
    require(type(source) is str and sha256(source.encode()).hexdigest() == SOURCE, 'wrong prior source')
    row88.check_trace(expected)
    actual = public['observed']
    require(public['worker_sha256'] == SOURCE and public['matched'] is False
            and public['errors'] == [] and actual['unchanged'] is True
            and digest(actual['ink_calls']) == digest([[r,row87.CUTOFF] for r in row87.PUBLIC])
            and digest(actual['output']) == digest(expected['returns'])
            and digest(actual['calls']) != digest(expected['calls']), 'wrong public rejection')
    return dict(source=source, required=expected['calls'], observed=actual['calls'],
                output=actual['output'])


def request(record):
    """Send observations and the existing assignment only. No reference solution."""
    system='Correct your submitted Python function. Return JSON only with key "encode_row.py" and the complete function as a string. No imports.'
    user=f"""Contract: ink_bits(row, cutoff) and pack_byte(bits) are supplied. Call ink_bits once per row, even if empty. Each nonempty group of up to 8 consecutive bits must go to pack_byte in order, without padding. Return its byte results as a list. Keep the input unchanged.
Your submission:
{record['source']}
Public verifier: rows {label84.compact(row87.PUBLIC)}, cutoff {row87.CUTOFF}.
Output {label84.compact(record['output'])} correct.
Required pack_byte arguments: {label84.compact(record['required'])}
Observed pack_byte arguments: {label84.compact(record['observed'])}
Verdict: rejected."""
    schema=providers._decode(row88.request())['format']
    return providers._chat_payload(profile(),system,user,schema)


def reserve(rows, elapsed, body, record):
    require(type(rows) is list and not rows, 'only one correction allowed')
    require(type(elapsed) in (float,int) and isfinite(elapsed) and 0<=elapsed<420, 'attempt deadline')
    require(type(body) is bytes and body==request(record)
            and sha256(body).hexdigest()==REQUEST, 'unapproved correction')
    require(row87.token_bound(body)+profile()['max_tokens']<=4096, 'combined ceiling')
    return min(300,420-elapsed)


REQUEST = '8ec6ab7acc991930b8d088c1acc54a1298c2a76d98317d0affe7bccb562f81e7'
