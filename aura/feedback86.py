"""Re-implement a failed integration without exposing previous implementation bodies."""
from hashlib import sha256
import json

from . import feedback85 as previous, label84, providers
from .engineering import require

ARMS = ('fresh',)
CONTROL = 'f78ff63404b7f46014c4fd940e4aa270474c448bc438008d3d6dd10e671bda56'
REQUEST = '531fbcc26fe48e817c22298896dd0b05782113cdd04f7fd5cf5a84601e9c94b2'


def omit_sources(control):
    """Remove only the original files and rejected answer from the pinned trace."""
    require(type(control) is bytes and sha256(control).hexdigest() == CONTROL,
            'wrong historical trace')
    message = providers._decode(control)
    user = message['messages'][1]
    old = previous.baseline()['encode_rows.py']
    snippets = (
        'Original files:\n' + '\n'.join(label84.START.values()) + '\n',
        'Your rejected submission: ' + label84.compact({'encode_rows.py': old}) + '\n',
    )
    for snippet in snippets:
        require(user['content'].count(snippet) == 1, 'ambiguous source block')
        user['content'] = user['content'].replace(snippet, '', 1)
    body = json.dumps(message).encode()
    require(sha256(body).hexdigest() == REQUEST, 'unexpected prompt change')
    return body


def request(arm):
    require(arm in ARMS, 'one fresh attempt only')
    return omit_sources(previous.request('trace'))


def reserve(arm, rows, elapsed, body):
    return previous._reserve(rows, elapsed, body, request(arm))
