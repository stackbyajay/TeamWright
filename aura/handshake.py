"""A local receipt exchange for a private Muse connection test. No transport or execution."""
import argparse
import json
from pathlib import Path
import re
from secrets import token_hex
import sqlite3
import sys
import tempfile

from .engineering import digest, require, unique_object

PROTOCOL = 'teamwright-dry-1'
ACTIONS = {'open': 0, 'answer': 1, 'recover': 1, 'review': 2, 'confirm': 1, 'finish': 1}


def _token(value):
    require(isinstance(value, str) and re.fullmatch('[0-9a-f]{32}', value), 'invalid exchange id')
    return value


def _request(channel, job, nonce):
    scope = dict(protocol=PROTOCOL, channel=channel, job=job, revision=1, nonce=_token(nonce),
                 sender='reviewer', recipient='muse', action='echo', value=41,
                 provider_calls=0, spend=0, publish=False, deploy=False)
    return dict(scope, scope_id=digest(scope))


def _messages(request, receipt, review=None):
    context = dict(protocol=PROTOCOL, job=request['job'], channel=request['channel'],
                   scope_id=request['scope_id'], receipt=_token(receipt))
    first = dict(context, event='ECHO', value=41, executions=1, provider_calls=0, spend=0)
    duplicate = dict(first, event='DUPLICATE')
    if review is None:
        return first, duplicate
    reviewed = dict(context, event='REVIEWED', evidence=digest([first, duplicate]),
                    review=_token(review))
    confirmed = dict(context, event='CONFIRMED', acknowledgement=digest(reviewed))
    return reviewed, confirmed


def _same(actual, expected):
    # Strict types matter for JSON booleans versus integers.
    require(digest(actual) == digest(expected), 'unexpected message, revision or scope')


def exchange(store, action, channel, job, *items):
    """Consume structured input only. Local runner and reviewer use distinct ledgers."""
    require(action in ACTIONS and len(items) == ACTIONS[action] and
            all(isinstance(item, dict) for item in items), 'wrong message count or type')
    require(isinstance(job, str) and re.fullmatch('tw-dry-[a-z0-9-]{1,40}', job), 'use tw-dry-<id>')
    require(channel == 'local' or (isinstance(channel, str)
            and re.fullmatch('[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9][A-Za-z0-9_.-]{0,99}#[1-9][0-9]{0,12}', channel)
            and channel.split('#')[0].casefold() != 'stackbyajay/teamwright'),
            'use local or a separately authorised private owner/repo#issue')
    role = 'muse' if action in ('answer', 'recover', 'confirm') else 'reviewer'
    db = sqlite3.connect(store, timeout=10)
    try:
        with db:
            db.execute('BEGIN IMMEDIATE')
            tables = {name for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            require(not tables or tables == {'tw_echo'}, 'use a dedicated handshake database')
            db.execute('CREATE TABLE IF NOT EXISTS tw_echo (job TEXT PRIMARY KEY, role TEXT, '
                       'channel TEXT, nonce TEXT, receipt TEXT, review TEXT, stage TEXT)')
            require(not db.execute('SELECT 1 FROM tw_echo WHERE role IS NOT ? LIMIT 1',
                                   (role,)).fetchone(), 'use one role per ledger')
            row = db.execute('SELECT role,channel,nonce,receipt,review,stage FROM tw_echo '
                             'WHERE job=?', (job,)).fetchone()
            if row is None:
                require(action in ('open', 'answer'), 'unknown job')
                nonce = token_hex(16) if action == 'open' else items[0].get('nonce')
                request = _request(channel, job, nonce)
                receipt = None
                if action == 'answer':
                    _same(items[0], request)
                    receipt = token_hex(16)
                db.execute('INSERT INTO tw_echo VALUES(?,?,?,?,?,?,?)',
                           (job, role, channel, nonce, receipt, None, action))
                return request if action == 'open' else _messages(request, receipt)[0]

            require(row[:2] == (role, channel), 'wrong role or channel for this job')
            nonce, receipt, review, stage = row[2:]
            request = _request(channel, job, nonce)
            if action == 'open':
                return request
            if action in ('answer', 'recover'):
                _same(items[0], request)
                if action == 'recover':
                    return _messages(request, receipt)[0]
                if stage == 'answer':
                    db.execute("UPDATE tw_echo SET stage='duplicate' WHERE job=?", (job,))
                return _messages(request, receipt)[1]
            if action == 'review':
                receipt = receipt or items[0].get('receipt')
                _same(items, _messages(request, receipt))
                if stage == 'open':
                    review = token_hex(16)
                    db.execute("UPDATE tw_echo SET stage='review',receipt=?,review=? WHERE job=?",
                               (receipt, review, job))
                return _messages(request, receipt, review)[0]
            if action == 'confirm':
                require(stage in ('duplicate', 'confirm'), 'repeat the same request first')
                review = review or items[0].get('review')
                expected, confirmed = _messages(request, receipt, review)
                _same(items[0], expected)
                db.execute("UPDATE tw_echo SET stage='confirm',review=? WHERE job=?", (review, job))
                return confirmed
            require(stage in ('review', 'finish'), 'no matching review')
            _same(items[0], _messages(request, receipt, review)[1])
            db.execute("UPDATE tw_echo SET stage='finish' WHERE job=?", (job,))
            return dict(protocol=PROTOCOL, job=job, scope_id=request['scope_id'], channel=channel,
                        status='TRANSCRIPT_MATCH', value=41, recorded_executions=1, duplicate=True,
                        provider_calls=0, spend=0, transport_verified=False, authority_granted=False)
    finally:
        db.close()


def probe():
    """Use two independent temporary ledgers. An offline success cannot prove delivery."""
    with tempfile.TemporaryDirectory() as d:
        reviewer = Path(d)/'reviewer.sqlite'
        runner = Path(d)/'runner.sqlite'
        args = ('local', 'tw-dry-selftest')
        request = exchange(reviewer, 'open', *args)
        first = exchange(runner, 'answer', *args, request)
        duplicate = exchange(runner, 'answer', *args, request)
        receipt = exchange(reviewer, 'review', *args, first, duplicate)
        ack = exchange(runner, 'confirm', *args, receipt)
        return exchange(reviewer, 'finish', *args, ack)


def _read(path):
    with path.open('rb') as f:
        body = f.read(4097)
    require(len(body) <= 4096, 'message too long')
    return json.loads(body.decode('utf-8'), object_pairs_hook=unique_object)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('probe', help='run the offline two-ledger self-test')
    for name, count in ACTIONS.items():
        cmd = sub.add_parser(name)
        cmd.add_argument('store', type=Path)
        cmd.add_argument('channel', help='local or an approved private owner/repo#issue')
        cmd.add_argument('job', help='unique tw-dry-<id>')
        if count:
            cmd.add_argument('messages', nargs=count, type=Path)
    args = parser.parse_args(argv)
    try:
        result = probe() if args.action == 'probe' else exchange(
            args.store, args.action, args.channel, args.job, *map(_read, getattr(args, 'messages', ())))
    except (OSError, ValueError, sqlite3.Error, RecursionError) as exc:
        print(f'Handshake stopped. {exc}', file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
