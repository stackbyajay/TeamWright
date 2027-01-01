"""Paired debugging prompts for a single frozen public reproducer."""
from .engineering import digest, require

ARMS = ('ordinary', 'traced')


def timeline(job, record):
    """Describe local changes AFTER the instruction that produced them."""
    name, = job['files']
    lines = job['files'][name].splitlines()
    steps = record['steps']
    require(record['module'] == name and record['input_digest'] == digest(job['files'])
            and steps and steps[-1]['event'] == 'return', 'trace is not for this starter')
    result = []
    for index, item in enumerate(steps):
        pos = item['line']
        require(type(pos) is int and 0 < pos <= len(lines) and lines[pos-1].strip() == item['code']
                and item['event'] in ('line', 'return'), 'unsupported line trace')
        values = ', '.join(f'{key}={value} ({kind})'
                           for key, (kind, value) in sorted(item['changed_locals'].items()))
        if index == 0:
            result.append('Entry: ' + values)
        else:
            old = steps[index-1]['line']
            result.append(f'L{old} -> L{pos}' + (': ' + values if values else ''))
    result.append('Return: ' + record['public']['observed'])
    return '\n'.join(result)


def evidence_block(job, record):
    return ('\nPublic execution, in order. Each arrow shows the executed line, '
            'next line and any local changes caused by the first line.\n' + timeline(job, record))


def numbered(source):
    return '\n'.join(f'L{i} {line}' for i, line in enumerate(source.splitlines(), 1))


def prompt_pair(build, job, record):
    """Match the entire first request including all options except the measured evidence."""
    plain, traced = [build(arm) for arm in ARMS]
    suffix = evidence_block(job, record)
    user = traced['messages'][1]
    require(user['content'].endswith(suffix), 'missing treatment')
    normalized = dict(traced, messages=[traced['messages'][0],
                                       dict(user, content=user['content'][:-len(suffix)])])
    require(digest(plain) == digest(normalized) and suffix not in str(plain['messages'][1]['content'])
            and len(traced['messages']) == 2, 'unmatched prompts')
    return {arm: digest(req) for arm, req in zip(ARMS, (plain, traced))}
