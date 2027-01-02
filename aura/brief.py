"""Read a line-oriented engineering brief without inferring contracts or answers."""

import re

from .engineering import require
from .intake import questions, text


MAX_CHARS = 65536
MAX_LINES = 512
_NAME = re.compile(r'[a-z][a-z0-9_]{0,63}')
_PLACEHOLDER = re.compile(r'\{(' + _NAME.pattern + r')\}|[{}]')
_ASK = re.compile(r'ask +([^ :]+) *:(.*)', re.I | re.ASCII)
_FIELD = re.compile(r'(goal|outcome|constraint|inputs|deliver) *:(.*)', re.I | re.ASCII)
_PRODUCE = re.compile(r'produce +(\S+) +from +(.*)', re.I | re.ASCII)


def _interface(name):
    return _NAME.fullmatch(name) and name != 'none' and text(name)


def _names(value, *, allow_none=False):
    if allow_none and value.lower() == 'none':
        return []
    names = [part.strip() for part in value.split(',')]
    require(all(map(_interface, names)), 'Use lowercase names beginning with a letter, separated by commas.')
    require(len(names) == len(set(names)), 'Remove duplicate names from the list.')
    return names


def _concrete(value):
    return (text(value) and any(c.isalnum() for c in value)
            and value.casefold().strip(' .?!') not in ('none', 'maybe', 'unsure', 'undecided'))


def _render(value, brief, used):
    """Only prose can vary. Neither names nor syntax are reparsed after substitution."""
    require('|' not in value and len(value) <= 4096, 'Use at most 4096 characters without pipes.')
    expanded = 0

    def replace(match):
        nonlocal expanded
        key = match[1]
        require(key, 'Use {key} for a question placeholder.')
        require(key in brief['questions'], f'Unknown question placeholder {{{key}}}.')
        used.add(key)
        replacement = brief['answers'].get(key, match[0])
        # Bound the sum before re.sub allocates the expanded string.
        expanded += len(replacement)
        require(expanded <= 4096, 'Answered text exceeds 4096 characters.')
        return replacement

    result = _PLACEHOLDER.sub(replace, value)
    require(len(result) <= 4096, 'Answered text exceeds 4096 characters.')
    # A pending placeholder is a question key, not a proposed answer.
    if '{' not in result:
        require(_concrete(result), 'Supply concrete text.')
    return result


def parse_brief(source: str, answers=None) -> dict:
    """Return the brief and all issues. Line zero identifies a whole-document issue.

    Missing choices stay visible as {key} in the prose. Callers must resolve
    issues and outstanding questions before planning from the requirements.
    """
    brief = dict(goal='', outcome='', constraints=[], inputs=[], deliverables=[],
                 requirements=[], questions={}, answers={}, issues=[])

    def issue(line, message):
        brief['issues'].append(dict(line=line, message=message))

    if not isinstance(source, str) or len(source) > MAX_CHARS:
        issue(0, f'Supply a text brief of at most {MAX_CHARS} characters.')
        return brief
    lines = source.replace('\r\n', '\n').removesuffix('\n').split('\n')
    if len(lines) > MAX_LINES:
        issue(0, f'Use at most {MAX_LINES} lines.')
        return brief

    # Collect questions first so a declaration can follow its first use.
    statements, declarations = [], {}
    for number, raw in enumerate(lines, 1):
        if not raw.isprintable():
            issue(number, 'Remove control or non-printing characters.')
            continue
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        match = _ASK.fullmatch(line)
        if not match:
            statements.append((number, line))
            continue
        key, value = match.groups()
        ask, *choices = [part.strip() for part in value.split('|')]
        spec = dict(ask=ask, choices=choices)
        try:
            questions({key: spec}, {})
            require(_concrete(ask) and all(map(_concrete, choices)),
                    'Use a concrete question and choices.')
            require(key not in declarations, f'Duplicate question {key}.')
            require('{' not in value and '}' not in value, 'Use literal question text and choices.')
        except ValueError as error:
            issue(number, str(error))
            continue
        declarations[key] = number
        brief['questions'][key] = spec

    if answers is not None:
        if not isinstance(answers, dict) or len(answers) > MAX_LINES:
            issue(0, 'Supply one answer per declared question in an object.')
        else:
            for key, answer in answers.items():
                if not isinstance(key, str) or key not in declarations:
                    issue(0, 'Unknown answer key. Use a declared question name.')
                elif not isinstance(answer, str) or answer not in brief['questions'][key]['choices']:
                    issue(declarations[key], f'Choose an exact listed answer for {key}.')
                else:
                    brief['answers'][key] = answer

    seen, outputs, used = set(), set(), set()
    for number, line in statements:
        try:
            if match := _PRODUCE.fullmatch(line):
                seen.add('produce')
                output, body = match.groups()
                require(_interface(output), 'Produce one lowercase output name.')
                require(output not in outputs, f'Duplicate producer for {output}.')
                parts = [part.strip() for part in body.split('|')]
                require(len(parts) in (2, 3), 'Use Produce output from inputs | check [| risk].')
                reads = _names(parts[0], allow_none=True)
                check = _render(parts[1], brief, used)
                risk = parts[2].lower() if len(parts) == 3 else 'standard'
                require(risk in ('standard', 'elevated'), 'Use standard or elevated risk.')
                require(len(outputs) < 48, 'Use at most 48 Produce lines.')
                outputs.add(output)
                brief['requirements'].append(dict(produces=output, reads=reads, risk=risk,
                                                   check=check, line=number))
                continue

            match = _FIELD.fullmatch(line)
            require(match, 'Unknown statement. Use Goal, Outcome, Constraint, Inputs, Deliver, Ask or Produce.')
            name, value = match[1].lower(), match[2].strip()
            require(name == 'constraint' or name not in seen, f'Duplicate {name} statement.')
            seen.add(name)
            if name == 'inputs':
                brief['inputs'] = _names(value, allow_none=True)
            elif name == 'deliver':
                targets = _names(value)
                require(len(targets) <= 48, 'Use at most 48 deliverables.')
                brief['deliverables'] = targets
            elif name == 'constraint':
                constraint = _render(value, brief, used)
                require(constraint not in brief['constraints'], 'Duplicate constraint.')
                brief['constraints'].append(constraint)
            else:
                brief[name] = _render(value, brief, used)
        except ValueError as error:
            issue(number, str(error))

    for name in ('goal', 'outcome', 'constraint', 'inputs', 'deliver', 'produce'):
        if name not in seen:
            issue(0, f'Missing {name} statement.')
    rendered = [brief['goal'], brief['outcome'], *brief['constraints']]
    rendered.extend(r['check'] for r in brief['requirements'])
    if sum(map(len, rendered)) > MAX_CHARS:
        issue(0, 'Shorten the expanded brief to at most 65536 characters.')
    for key, number in declarations.items():
        if key not in used:
            issue(number, f'Unused question {key}. Include {{{key}}} in the brief text or a check.')
    brief['issues'].sort(key=lambda entry: entry['line'] or MAX_LINES + 1)
    return brief
