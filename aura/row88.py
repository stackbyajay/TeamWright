"""One local row implementation using a measured public helper trace."""
from math import isfinite

from . import providers, row87
from .engineering import digest, require

ARMS = row87.ARMS
MAX_TOKENS = row87.LIMITS['code']


def measure():
    """Execute the verified helpers. No worker or historical answer is consulted."""
    return row87.expected()


def profile():
    return row87.profile('code')


def request():
    """Preserve the approved coding task, describing the source of the trace accurately."""
    template = providers._decode(row87.request('code', measure()))
    system, user = [m['content'] for m in template['messages']]
    prefix = 'Your verified prediction for rows '
    require(user.count(prefix) == 1, 'unexpected row prompt')
    user = user.replace(prefix, 'Measured helper trace for rows ')
    return providers._chat_payload(profile(), system, user, template['format'])


def reserve(rows, elapsed, body):
    require(type(rows) is list and not rows, 'only one coding request allowed')
    require(type(elapsed) in (float, int) and isfinite(elapsed) and 0 <= elapsed < 420,
            'attempt deadline')
    require(type(body) is bytes and body == request(), 'unexpected coding request')
    require(row87.token_bound(body) + MAX_TOKENS <= 4096, 'combined ceiling')
    return min(300, 420 - elapsed)


def check_trace(value):
    require(digest(value) == digest(measure()), 'public trace changed')
