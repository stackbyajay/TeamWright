"""Metadata checks for a dedicated, single-model loopback Ollama service.

Discovery and process listing do not load weights or perform inference. They cannot
prove the next chat will succeed or that cancellation has drained the worker.
"""
from contextlib import contextmanager
from pathlib import Path
import time

from . import local_intake, review_store
from .engineering import require


def require_ready(identity, *, recovering=False):
    """Check before reserving a new request. A failed check leaves it unspent.

    Use recovering=True after a timeout on the same server. Only allow a cold
    start on a fresh server. The caller tracks restarts and the approved pin.
    """
    require(type(recovering) is bool and isinstance(identity, dict)
            and isinstance(identity.get('model'), str), 'Missing model or recovery state.')
    model = identity['model']
    try:
        require(local_intake.discover(model) == identity, 'Local model or server changed.')
        rows = local_intake._metadata('/api/ps')['models']
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError('Incomplete local Ollama metadata.') from exc

    require(isinstance(rows, list) and len(rows) <= 1, 'Expected a dedicated local runner.')
    if not rows:
        require(not recovering, 'No loaded model after interruption. Hold the next request.')
        return

    row = rows[0]
    require(isinstance(row, dict) and row.get('name') == model
            and row.get('model', model) == model and row.get('digest') == identity['digest']
            and not any(row.get(k) for k in ('remote', 'remote_host', 'remote_model')),
            'Loaded model differs from the approved local model.')


def state_dir():
    home = Path.home()/'.local'/'state'/'teamwright'/str(local_intake.PORT)
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    return home


def confirm_cold_restart(identity):
    """Operator acknowledgement after restarting a private server. Never resets a job."""
    home = state_dir()
    with review_store.lease(home, 'runner') as owner:
        require(owner, 'Runner in use.')
        require_ready(identity)
        require(local_intake._metadata('/api/ps').get('models') == [],
                'Expected a new idle server.')
        (home/'interrupted').unlink(missing_ok=True)


@contextmanager
def before_dispatch(identity):
    """Share a hold across discussions under one local account and port."""
    home = state_dir()
    with review_store.lease(home, 'runner') as owner:
        require(owner, 'Runner in use.')
        hold = home/'interrupted'
        if hold.exists():
            require_ready(identity, recovering=True)
            time.sleep(2)
            require_ready(identity, recovering=True)
        else:
            require_ready(identity)
            hold.touch(exist_ok=False)

        def finish(status):
            if status in ('COMPLETED', 'TRUNCATED', 'INVALID_ANSWER'):
                hold.unlink()

        yield finish
