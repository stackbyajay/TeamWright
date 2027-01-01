"""Account for every invocation in one arm of the paired engineering trial."""
from .engineering import require

# Call order is part of the protocol. Each allocation is (output tokens, seconds).
LIMITS = {'solo': {'engineer': (768, 600)},
          'guided': {'manager': (160, 180), 'engineer': (608, 420)}}
COMBINED_TOKENS = 3072
OUTPUT_TOKENS = 768
SECONDS = 600


def _plan(arm, rows, limits):
    require(isinstance(arm, str) and arm in limits, 'unknown comparison arm')
    require(isinstance(rows, list), 'expected an ordered list of call receipts')
    return tuple(limits[arm].items())


def _tokens(count):
    require(type(count) is int and count > 0, 'expected a positive integer token count')
    return count


def _check_totals(inputs, outputs, elapsed):
    require(inputs + outputs <= COMBINED_TOKENS, 'combined arm token budget exceeded')
    require(outputs <= OUTPUT_TOKENS and elapsed <= SECONDS, 'arm output or time budget exceeded')


def charge(arm, rows, *, complete=True, limits=LIMITS):
    """Validate measured costs. Partial accounting still requires a nonempty prefix."""
    plan = _plan(arm, rows, limits)
    require(type(complete) is bool and 0 < len(rows) <= len(plan)
            and (not complete or len(rows) == len(plan)), 'wrong number of calls')
    inputs = outputs = elapsed = 0
    for row, (role, (tokens, seconds)) in zip(rows, plan):
        require(isinstance(row, dict) and row.get('role') == role, 'unexpected call order')
        timeout = row.get('timeout_seconds')
        require(_tokens(row.get('max_output')) == tokens
                and type(timeout) in (float, int) and timeout == seconds,
                'recorded allocation differs from the planned call')
        used = _tokens(row.get('output_tokens'))
        duration = row.get('elapsed_seconds')
        require(used <= tokens, 'call output budget exceeded')
        require(type(duration) in (float, int) and 0 < duration <= seconds,
                'missing or out-of-budget call duration')
        inputs += _tokens(row.get('input_tokens'))
        outputs += used
        elapsed += duration
    _check_totals(inputs, outputs, elapsed)
    return dict(input_tokens=inputs, output_tokens=outputs, combined_tokens=inputs + outputs,
                elapsed_seconds=elapsed, calls=len(rows))


def preflight(arm, rows, role, prompt_bound, *, limits=LIMITS):
    """Reserve the next full allocation using a conservative bound on its input."""
    plan = _plan(arm, rows, limits)
    require(len(rows) < len(plan) and role == plan[len(rows)][0], 'unexpected next call')
    tokens, seconds = plan[len(rows)][1]
    inputs = _tokens(prompt_bound)
    outputs, elapsed = tokens, seconds
    if rows:
        prior = charge(arm, rows, complete=False, limits=limits)
        inputs += prior['input_tokens']
        outputs += prior['output_tokens']
        elapsed += prior['elapsed_seconds']
    _check_totals(inputs, outputs, elapsed)
    return tokens, seconds
