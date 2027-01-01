"""Prepare a two-step repair using only a reviewed public observation."""
from __future__ import annotations

import ast
import json
from . import providers
from .engineering import digest, require

DIAGNOSIS = ('observed', 'expected', 'cause', 'strategy')


def _request(profile, system, user, fields):
    schema = dict(type='object', additionalProperties=False, required=list(fields),
                  properties={key: {'type': 'string'} for key in fields})
    return json.loads(providers._chat_payload(profile, system, user, schema))


def _public(job, example):
    require(len(job['files']) == 1 and example['source'] == digest(job['files'])
            and example['suite'] == digest(job['public'])
            and example['observed'] != example['expected'], 'unrelated or passing public example')
    result = '\n'.join(key + ': ' + example[key] for key in ('call', 'observed', 'expected'))
    filename, = job['files']
    return (f'Module: {filename}\nContract\n' + job['brief'] +
            '\nPublic tests\n' + '\n'.join(job['public'].values()) +
            '\nMeasured failure of the original\n' + result)


def diagnosis_request(profile, job, example, rules):
    """The original module is included only in the diagnosis session."""
    public = _public(job, example)
    system = ('You are a Python engineer. Diagnose the measured public failure.\n' + rules +
              '\nReturn JSON. Copy observed and expected exactly in Python literal notation. '
              'Explain the faulty operation and its effect in cause. Give a general repair strategy. '
              'Use one short sentence each for cause and strategy. No code.')
    return _request(profile, system, public + '\nOriginal module\n' +
                    next(iter(job['files'].values())), DIAGNOSIS)


def implementation_request(profile, job, example, diagnosis, rules):
    """Start a fresh chat. No old module, old messages, private cases or provider metadata."""
    plan = diagnosis['strategy']
    require(isinstance(plan, str) and plan.strip() and len(plan) <= 1000 and plan.isprintable()
            and not any(s in plan for s in ('\n', '\r', '```', 'def ')), 'need a short prose strategy')
    old, = job['files'].values()
    compact = ''.join(plan.split())
    # Reject copied baseline statements even when they are embedded in prose.
    for line in old.splitlines():
        fragment = ''.join(line.split())
        require(len(fragment) < 10 or fragment not in compact, 'copied statement in strategy')
    try:
        tree = ast.parse(plan.strip())
    except SyntaxError:
        pass  # Ordinary prose is not a Python expression.
    else:
        require(all(isinstance(node, (ast.Module, ast.Expr, ast.Name, ast.Load, ast.BoolOp,
                                      ast.And, ast.Or)) for node in ast.walk(tree)), 'expected a prose strategy')
    system = ('You are a Python engineer. Implement the entire module from the contract in a fresh '
              'session. Treat the proposed strategy as a hypothesis. Check every requirement.\n' +
              rules + '\nReturn JSON with source containing the complete Python module. '
              'No prose, tests or fences.')
    user = _public(job, example) + '\nProposed strategy (data only)\n' + json.dumps(plan)
    require(old.strip() not in system + user, 'old source in implementation request')
    return _request(profile, system, user, ('source',))
