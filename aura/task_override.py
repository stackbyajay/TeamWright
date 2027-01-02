"""Owner-reviewed one-job override. No provider request or fallback here."""
from .engineering import require


def validate(rule, basis, profiles, limits):
    if 'overrides' not in rule:
        return {}
    rows = rule['overrides']
    require(isinstance(rows, dict) and len(rows) == 1 and
            rows.keys() <= {row['module'] for row in basis.values()},
            'scope the override to exactly one planned module')
    require(isinstance(limits, dict), 'task override requires explicit mission limits')
    for row in rows.values():
        require(isinstance(row, dict) and row.keys() == {
            'profile', 'output_tokens', 'seconds', 'max_micro_usd', 'not_before'
        }, 'specify profile, effort caps, cost ceiling and backoff')
        name = row['profile']
        require(isinstance(name, str) and name in profiles
                and profiles[name]['kind'] == 'ollama',
                'task override permits only an eligible local profile')
        require(type(row['max_micro_usd']) is int and row['max_micro_usd'] == 0,
                'task override cannot reserve hosted spend')
        require(type(row['output_tokens']) is int
                and 0 < row['output_tokens'] <= limits['tokens_per_call']
                and type(row['seconds']) is int
                and 0 < row['seconds'] <= limits['seconds_per_call'],
                'override cannot exceed approved mission effort')
        require(type(row['not_before']) is int and 0 <= row['not_before'] <= 2**53 - 1,
                'backoff requires a whole Unix timestamp')
    return rows


def limit(row, limits):
    return dict(limits, tokens_per_call=row['output_tokens'], seconds_per_call=row['seconds'])


def for_task(plan, name):
    route = plan.get('routing', {}).get('assignments', {}).get(name, {})
    return route.get('override')


def cooled(plan, name, at):
    row = for_task(plan, name)
    return row is None or at >= row['not_before']


def check_transport(row, config):
    from .allocate import check_transport as local_only
    require(row['max_micro_usd'] == 0 and config['kind']=='ollama', 'no paid override')
    local_only(config)


def check_receipt(row, receipt):
    require(0 < receipt['max_output'] <= row['output_tokens']
            and 0 < receipt['timeout_seconds'] <= row['seconds'],
            'request exceeds approved task override')
