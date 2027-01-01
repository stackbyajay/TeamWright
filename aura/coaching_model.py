"""A manager can suggest public engineering steps. Only the host can act on them."""
import json
import re
import time

from . import providers
from .dialogue import timestamp
from .engineering import require, skill
from .intake import text
from .worker import deadline


_CONTEXT = {'goal', 'manager', 'task', 'module', 'engineer', 'checks', 'handoffs',
            'outputs', 'risk', 'stage', 'allowed_actions', 'question', 'answer', 'progress'}
_ACTIONS = ('guide', 'ask', 'assess', 'correct')


def limits(config):
    """Clamp manager output and elapsed time without raising an explicit lower limit."""
    providers.validate(config)
    return dict(config, max_tokens=min(768, config.get('max_tokens', 768)),
                timeout=min(180, config.get('timeout', 180)))


def _constraints(context):
    require(isinstance(context, dict), 'expected a manager context')
    checks, actions = context.get('checks'), context.get('allowed_actions')
    require(isinstance(checks, list) and 1 <= len(checks) <= 12 and all(map(text,checks)),
            'expected 1 to 12 observable checks')
    require(isinstance(actions, list) and actions and all(a in _ACTIONS for a in actions),
            'expected a list of permitted advice actions')
    return len(checks), actions


def _prose(value, maximum):
    return text(value) and len(value) <= maximum and value.isprintable() and '```' not in value


def validate_decision(context, decision):
    """Reject new authority, unsupported actions and steps outside the given checks."""
    count, allowed = _constraints(context)
    require(isinstance(decision,dict) and decision.keys() == {'action','message','steps'},
            'manager advice needs exactly action, message and steps')
    action, message, steps = decision['action'], decision['message'], decision['steps']
    require(action in allowed and _prose(message,512) and isinstance(steps,list),
            'invalid manager advice or action for this stage')
    if action in ('guide','correct'):
        require(2 <= len(steps) <= 12, 'expected 2 to 12 engineering steps')
        require(count != 1 or len(steps) == 2, 'provide exactly two steps for a single check')
        seen, covered = set(), set()
        for step in steps:
            require(isinstance(step,dict) and step.keys() == {'do','check'}
                    and _prose(step['do'],256) and type(step['check']) is int
                    and 1 <= step['check'] <= count, 'invalid step or check number')
            words = tuple(re.findall(r'\w+', step['do'].casefold()))
            require(len(set(words)) >= 2 and words not in seen,
                    'use distinct, concrete engineering steps')
            seen.add(words)
            covered.add(step['check'])
        require(len(covered) == count, 'manager steps must cover every check')
    else:
        require(not steps, 'a question or progress assessment cannot assign steps')
        if action == 'ask':
            question = message.strip().replace('？','?')
            require(question.endswith('?') and question.count('?') == 1,
                    'ask one question ending in a question mark')
    return decision


def advise(context, config):
    """Use one explicit provider once. Scope selection and consent belong to the caller."""
    profile = limits(config)
    require(isinstance(context,dict) and context.keys() == _CONTEXT, 'unexpected manager context')
    _constraints(context)
    try:
        request = json.dumps(context, ensure_ascii=False, allow_nan=False, separators=(',',':'))
        request.encode('utf-8')
    except (TypeError, ValueError, RecursionError):
        raise ValueError('expected public JSON manager context') from None
    instructions = skill('organisation/coach')
    key = providers._key(profile)
    require(not key or key not in profile['model'], 'invalid manager profile')
    started = timestamp()
    start = time.monotonic()
    try:
        with deadline(profile['timeout']):
            result, model = providers.lead(request, instructions, profile)
    except (providers.ProviderTimeout, TimeoutError):
        raise providers.ProviderTimeout('manager request timed out') from None
    except Exception:
        raise ValueError('manager request failed or returned invalid JSON') from None
    elapsed = time.monotonic() - start
    if elapsed >= profile['timeout']:
        # An adapter can catch the alarm. A late reply must still be rejected.
        raise providers.ProviderTimeout('manager request exceeded its deadline')
    decision = validate_decision(context, result)
    require(not key or key not in json.dumps(decision,ensure_ascii=False),
            'invalid manager response')
    receipt = dict(provider=profile['kind'], requested_model=profile['model'],
                   reported_model=model, max_output=profile['max_tokens'],
                   timeout_seconds=profile['timeout'], started=started, ended=timestamp(),
                   elapsed_seconds=round(elapsed,3))
    return decision, receipt
