"""One loopback Ollama chat. The caller owns model preflight and wall deadlines."""
import http.client

from . import providers
from .engineering import require

SOURCE_FORMAT = dict(type='object', properties={'source': {'type': 'string'}},
                     required=['source'], additionalProperties=False)

_MAX_LINE = 65_536
_MAX_STREAM = 4_194_304
_METER = {'prompt_eval_count', 'prompt_eval_cached_count', 'eval_count'}
_FIELDS = {'model', 'created_at', 'message', 'done', 'done_reason', 'total_duration',
           'load_duration', 'prompt_eval_duration', 'eval_duration'} | _METER


def _request(body):
    require(type(body) is bytes, 'expected immutable chat request')
    request = providers._decode(body)
    model, options = request.get('model'), request.get('options')
    require(request.get('stream') is True and providers._model_name(model)
            and type(options) is dict and not {'remote_host', 'remote_model', 'tools'} & request.keys(),
            'expected local streaming chat')
    providers._ollama_name(model)
    limit, context = options.get('num_predict'), options.get('num_ctx', 4096)
    require(type(limit) is type(context) is int and 0 < limit < context, 'invalid token limits')
    return model, limit, context


def _frame(raw, model, limit, context):
    """Discard the private field here, before the generator can suspend."""
    item = providers._decode(raw)
    done, message = item.get('done'), item.get('message')
    require(item.keys() <= _FIELDS and item.get('model') == model and type(done) is bool,
            'unexpected Ollama frame')
    require(type(message) is dict and message.keys() <= {'role', 'content', 'thinking'}
            and message.get('role') == 'assistant', 'expected assistant text')
    text, thinking = message.get('content', ''), message.get('thinking', '')
    require(type(text) is type(thinking) is str, 'invalid assistant text')
    usage = reason = None
    if done:
        reason = item.get('done_reason')
        require(reason in ('stop', 'length'), 'invalid end of chat')
        prompt, cached = item.get('prompt_eval_count'), item.get('prompt_eval_cached_count', 0)
        generated = item.get('eval_count')
        require(type(prompt) is type(cached) is type(generated) is int and
                0 <= cached <= prompt and prompt > 0 and 0 < generated <= limit and
                prompt + generated <= context, 'invalid chat usage')
        usage = dict(prompt=prompt, cached=cached, generated=generated)
    else:
        require(not (_METER | {'done_reason'}) & item.keys(), 'premature chat summary')
    return dict(content=text, thought=bool(thinking.strip()), done=done, usage=usage, reason=reason)


def frames(port, body):
    """Yield public text and progress. Admit a single final receipt only after EOF."""
    require(type(port) is int and 1 <= port <= 65535, 'invalid loopback port')
    settings = _request(body)
    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=430)
    final, total, visible, spaces = None, 0, False, []
    try:
        connection.set_debuglevel(0)
        connection.request('POST', '/api/chat', body, {'Content-Type': 'application/json'})
        with connection.getresponse() as response:
            require(response.status == 200, 'local chat request failed')
            while raw := response.readline(_MAX_LINE + 1):
                total += len(raw)
                require(len(raw) <= _MAX_LINE and total <= _MAX_STREAM, 'chat stream too large')
                if not raw.strip():
                    continue
                require(final is None, 'data after terminal frame')
                frame = _frame(raw, *settings)
                del raw
                # Preserve spaces in split JSON strings without refreshing the watchdog.
                if frame['content'].strip():
                    visible = True
                elif not frame['done']:
                    if frame['content']:
                        spaces.append(frame['content'])
                        frame['content'] = ''
                    if not frame['thought']:
                        continue
                if spaces and (frame['content'] or frame['done']):
                    frame['content'] = ''.join(spaces) + frame['content']
                    spaces.clear()
                if frame['done']:
                    final = frame
                else:
                    yield frame
    except (OSError, http.client.HTTPException):
        raise ValueError('local chat transport interrupted') from None
    finally:
        connection.close()
    require(final is not None and (visible or final['reason'] == 'length'), 'incomplete chat')
    yield final


def validate_answer(body, content):
    """Validate a diagnostic review, source document or intake proposal. Never execute it."""
    _request(body)
    require(type(content) is str, 'expected answer text')
    answer = providers._decode(content)
    from .local_intake import FORMAT, check
    schema = providers._decode(body).get('format')
    if schema == FORMAT:
        return check(answer)
    from . import engineering_trial
    if schema in (engineering_trial.PLAN, engineering_trial.CODE, engineering_trial.CODE_TEXT):
        return engineering_trial.validate(schema, answer)
    if schema == SOURCE_FORMAT:
        require(set(answer) == {'source'} and type(answer['source']) is str
                and answer['source'].strip() and len(answer['source'].encode()) <= 16384,
                'invalid source response')
        return answer
    require(set(answer) == {'line', 'cause', 'actual', 'expected', 'distinguishes'}
            and type(answer['line']) is int and type(answer['cause']) is str
            and answer['cause'].strip() and answer['distinguishes'] in ('A', 'B')
            and all(type(answer[k]) is list and len(answer[k]) == 2
                    and all(type(n) is int for n in answer[k]) for k in ('actual', 'expected')),
            'invalid reviewer fields')
    return answer
