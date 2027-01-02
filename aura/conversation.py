"""A lead's offline discussion. Only a separate yes to the last recap releases work."""
from pathlib import Path
import re

from . import goal_reader as reader, meter_brief
from .dialogue import exclusive, read
from .engineering import digest, require
from .manager import dump

_CONFIRM = {'yes', 'yes please', 'confirmed', 'confirm', 'go ahead', 'proceed',
            'yes, go ahead', 'yes, proceed', 'yes, please proceed'}
_PAUSE = {'no', 'stop', 'wait', 'pause', 'hold on', 'hold off', 'cancel', 'not yet', 'pause for now'}
_FIELDS = ('goal', 'when', 'preserve', 'example', 'details')


def _sentence(value):
    value = value.strip(' .,?!').replace('? ', '. ')
    return value[:1].upper() + value[1:] + '.'


def _recap(facts):
    lines = []
    for field in _FIELDS:
        value = facts.get(field)
        if not value:
            continue
        if field == 'example':
            value = re.sub(r',? for example[.!?]*$', '', value, flags=re.I)
        line = _sentence(value)
        if field == 'when' and value in facts.get('goal', ''):
            continue
        if line in lines:
            continue
        if field == 'when' and lines and ',' not in line and re.match(
                r'(?:only )?(?:when|if|once|after|before|while|during|at|on|in)\b', line, re.I):
            lines[0] = lines[0][:-1] + ' ' + line[0].lower() + line[1:]
            continue
        if field == 'example' and not re.match(r'(?:For |Say |Suppose )', line):
            line = 'For example, ' + (line if line.startswith('I ') else line[0].lower() + line[1:])
        lines.append(line)
    return ' '.join(lines)


def _initial(message):
    request = reader.clean(message)
    meter = meter_brief.parse(request)
    if meter:
        facts = {key: meter[key] for key in _FIELDS if meter.get(key)}
        return dict(request=request, facts=facts, doubts={}, meter=meter)
    facts, doubts = reader.extract(request)
    return dict(request=request, facts=facts, doubts=doubts, meter=None)


def _view(state, turn, exercise=False):
    meter = state['meter']
    if meter:
        facts = state['facts']
        missing = {'preserve': meter['question']} if meter['question'] else {}
    else:
        facts, missing = reader.complete(state['facts'], state['doubts'])
    # Do not present a disputed detail as a settled instruction.
    visible = {k: v for k, v in facts.items() if k not in missing}
    if 'when' in missing and facts.get('goal') and facts['goal'] == facts.get('when'):
        visible['goal'] = reader._condition(facts['goal'])[0]
    recap = _recap(visible)
    action = 'try one local repair' if exercise else 'prepare the engineering brief'
    if state.get('paused'):
        status, prompt = 'PAUSED', 'Work is paused. Say resume to review the request again.'
    elif state.get('revision'):
        status, prompt = 'NEEDS_REVISION', state['revision']
    elif missing:
        status, prompt = 'NEEDS_INPUT', next(iter(missing.values()))
    elif exercise and not meter:
        status = 'NEEDS_REVISION'
        prompt = 'I cannot match this request to a supported counter. Start a new discussion with a clearer description.'
    else:
        status = 'AWAITING_CONFIRMATION'
        prompt = f'Is this right? Say yes to {action}, or tell me what to change.'
    return dict(turn=turn, status=status, goal=state['request'], facts=visible, restatement=recap,
                questions={k: dict(ask=p) for k, p in missing.items()}, prompt=prompt,
                dispatched=False, source=state.get('source', dict(kind='offline_interview')))


def preview(request):
    return _view(_initial(request), 1)


def _revise(state, old, line):
    """Any correction withdraws the prior offer, even if it is unclear."""
    state = dict(state, facts=state['facts'].copy(), doubts=state['doubts'].copy())
    decision = line.casefold().strip(' .!')
    if state.get('replace_only'):
        return state
    if decision in _PAUSE:
        return dict(state, paused=True)
    if state.pop('paused', False) and decision == 'resume':
        return state
    state.pop('revision', None)
    if line.endswith('?'):
        return dict(state, revision='I will wait. Please clarify the rule before I start.')
    meter = state['meter']
    if meter:
        choice = meter_brief.storage_answer(line)
        terms = (rf"\b(?:{meter['raw']}s?|{meter['group']}s?|count|tally|cumulative|"
                 r"lifetime|running total|grand total|all[- ]time)\b")
        unambiguous = (re.fullmatch(r"(?:the )?(?:total|current|zero|0|start fresh|just this one|"
                                      r"new group only|keep the total|reset it)", decision) or
                       re.search(terms, line, re.I))
        ambiguous = re.search(r"\d+|\b(?:and|also|plus|except|unless|change|then|but|ask|decide|"
                              r"unsure|idea|maybe|new rate|should|guess|if|instead of)\b", line, re.I)
        if choice and unambiguous and (not ambiguous or decision == '0'):
            meter = meter_brief.parse(state['request'], storage=choice)
            if meter:
                return dict(state, meter=meter, facts={k: meter[k] for k in _FIELDS if meter.get(k)})
        return dict(state, revision='Should I keep the full count or only the count in the current group? '
                    'For other changes, replace the request.')
    facts, doubts = state['facts'], state['doubts']
    key = next(iter(old['questions']), None)
    if key is not None and re.match(r'^(?:no,|actually,? change|change it)', line, re.I):
        return dict(state, revision='Please replace the request so I can check the changed rule.',
                    replace_only=True)
    if key is not None:
        if key == 'when' and 'when' in doubts:
            # Revisit a sample tied to the old boundary. A number can also be an ID.
            trigger = facts.get('when', '')
            if (re.search(r'\d', trigger) and re.search(r'\d', facts.get('example', ''))):
                facts.pop('example', None)
        if not reader.answer(facts, doubts, key, line):
            doubts.setdefault(key, reader.ASK[key])
        return state
    # Do not silently accept an approval followed by a condition.
    message_text = line
    line = re.sub(r'^(?:yes|no|actually|instead|ok)[, ]+(?:but )?', '', line, flags=re.I)
    changes, conflicts = reader.extract(line)
    keys = changes.keys() & reader.ASK.keys()
    if not keys or conflicts or 'details' in changes:
        return dict(state, revision='What should change? Give the revised rule or replace the request.')
    if 'preserve' in keys and 'preserve' in facts:
        if re.search(r'\b(?:also|too|as well|in addition)\b', line, re.I):
            changes['preserve'] = _sentence(facts['preserve']) + ' ' + _sentence(changes['preserve'])
        elif not re.search(r'\b(?:instead|replace|change|actually|rather)\b', message_text, re.I):
            return dict(state, revision='Should this replace the earlier safeguard or be added to it?')
    if 'goal' in keys or 'when' in keys:
        # The old example may now be wrong.
        facts.pop('example', None)
        if 'goal' in keys:
            facts.pop('when', None)
    for field in reader.ASK:
        if field in keys:
            if field == 'when' and 'goal' not in keys:
                if not reader.answer(facts, doubts, field, changes[field]):
                    doubts[field] = reader.ASK[field]
            else:
                facts[field] = changes[field]
    return state


def _load(home):
    records = sorted((home/'discussion').glob('*.json'))
    require(records, 'Start a discussion first.')
    previous = None
    for number, path in enumerate(records, 1):
        item = read(path)
        seal = item.pop('seal')
        require(path.name == f'{number:06}.json' and item['previous'] == previous
                and item['view']['turn'] == number and seal == digest(item),
                'The conversation changed. Check the saved turns.')
        previous = seal
    return dict(item, seal=seal)


def _record(home, state, view, message, previous=None):
    row = dict(previous=previous, state=state, view=view, message=message)
    dump(home/'discussion'/f"{view['turn']:06}.json", dict(row, seal=digest(row)))
    return view


def _exercise(path):
    from .stream_repair import _project
    job = read(path)
    _project(**job)
    return job


def _consistent(meter, cases):
    # Test the interpretation against supplied observations, without running code.
    span = meter['width'] * meter['size']
    for total, events, expected in cases:
        if total < 0 or (meter['storage'] == 'current' and total >= span):
            return False
        for amount, shown in zip(events, expected, strict=True):
            total += amount
            _, within = divmod(total, span)
            if amount < 0 or (within // meter['width']) * meter['factor'] != shown:
                return False
    return True


def _assisted(request, receipts, key):
    """Use source excerpts for gaps in the rule reader. Neither may override a doubt."""
    from .local_intake import reading, SLOTS
    source, answer = reading(receipts, key, request)
    state = _initial(request)
    state.update(source=source)
    if state['meter']:
        # Calculations and ambiguous storage rules belong to the counter reader.
        return state
    quotes, uncertain = {}, set(answer['unclear'])
    for slot in SLOTS:
        value = answer[slot].strip()
        if not value or slot in uncertain:
            continue
        try:
            quote = reader.clean(value).rstrip(' .!?')
        except ValueError:
            uncertain.add(slot)
            continue
        match = re.search(re.escape(quote), state['request'], re.I)
        if match and quote and not reader._conflict(quote) and not reader._NO_ANSWER.fullmatch(quote):
            quotes[slot] = match[0]
        elif slot not in state['facts']:
            # Never replace a source fact with a model paraphrase.
            uncertain.add(slot)
    # Extract fields from whole source clauses. Quoting a rule in another field
    # cannot turn it into an example, trigger or preservation requirement.
    facts, doubts = reader.extract(state['request'], quotes=quotes)
    for slot in uncertain:
        doubts.setdefault(slot, reader.ASK[slot])
    state.update(facts=facts, doubts=doubts)
    return state


def begin_recorded(home, request, receipts, key):
    """Offline replay of a saved reading through the same question and consent path."""
    home = Path(home)
    state = _assisted(request, receipts, key)
    with exclusive(home):
        require(not any(p.name != 'intake.lock' for p in home.iterdir()), 'Choose an empty discussion folder.')
        return _record(home, state, _view(state, 1), request)


def begin(home, request=None, *, exercise=None, ollama=None):
    require((request is None) != (exercise is None), 'Give one request or one trusted exercise.')
    home = Path(home)
    if ollama is not None:
        from .local_intake import collect
        require(exercise is None, 'Use local intake only for a new customer request.')
        reader.clean(request)
        with exclusive(home):
            require(all(p.name in ('intake.lock','ollama') for p in home.iterdir()),
                    'Choose an empty discussion folder.')
            receipts = collect(home/'ollama', ollama, {'request':request})
            state = _assisted(request, receipts, 'request')
            return _record(home, state, _view(state, 1), request)
    if exercise is not None:
        path = Path(exercise).resolve(strict=True)
        job = _exercise(path)
        request = job['requirement']
    state = _initial(request)
    if exercise is not None:
        state.update(exercise=str(path), identity=digest(job))
        if state['meter'] and not _consistent(state['meter'], job['cases']):
            state.update(revision='The examples conflict with the request. Which result is correct? '
                         'Start a new discussion with the corrected exercise.', replace_only=True)
    with exclusive(home):
        require(not any(p.name != 'intake.lock' for p in home.iterdir()), 'Choose an empty discussion folder.')
        return _record(home, state, _view(state, 1, exercise is not None), request)


def current(home):
    home = Path(home)
    with exclusive(home):
        return _load(home)['view']


def _work(old, seal):
    facts = old['facts']
    return dict(goal=_sentence(facts['goal']), outcome=old['restatement'], acceptance=[facts['example']],
                 constraints=[facts['preserve']], when=facts['when'], approved_turn=old['turn'],
                 approval=seal)


def confirmed(home):
    """Return only the same planning terms approved in this discussion."""
    row = _load(home)
    require(row['view']['status'] == 'BRIEF_READY', 'Finish the discussion before planning.')
    number = row['view']['turn'] - 2
    offer = read(home/'discussion'/f'{number:06}.json')
    approved = read(home/'discussion'/f'{number+1:06}.json')
    require(approved['message'].casefold().strip(' .!') in _CONFIRM
            and offer['view']['status'] == 'AWAITING_CONFIRMATION'
            and not offer['view']['questions'], 'Missing confirmation.')
    work = _work(offer['view'], offer['seal'])
    require(read(home/'work.json') == work, 'The confirmed brief has changed.')
    return work


def _release(home, row, message):
    """Reserve the confirmed turn before any work. Never rerun an interrupted release."""
    state, old = row['state'], row['view']
    exercise = state.get('exercise')
    require(old['status'] == 'AWAITING_CONFIRMATION' and not old['questions']
            and _view(state, old['turn'], bool(exercise)) == old, 'Review the latest recap first.')
    if exercise:
        job = _exercise(Path(exercise))
        require(digest(job) == state['identity'], 'The exercise changed. Start a new discussion.')
        require(_consistent(state['meter'], job['cases']), 'The chosen rule conflicts with the examples.')
        job['requirement'] = state['meter']['requirement']
    brief = _work(old, row['seal'])
    pending = dict(old, turn=old['turn'] + 1, status='RESERVED',
                   prompt='The approved work was reserved. Check the files before taking further action.')
    _record(home, state, pending, message, row['seal'])
    dump(home/'work.json', brief)
    result = dict(pending, turn=pending['turn'] + 1, status='BRIEF_READY',
                  prompt='I saved the agreed requirements and example in work.json.')
    if exercise:
        from .requirement_repair import run
        dump(home/'exercise.json', job)
        attempt = run(home/'repair', **job)
        dump(home/'result.json', attempt)
        prompt = ('One repair passed the first checks. It needs independent review.'
                  if attempt['status'] == 'AWAITING_REVIEW'
                  else 'The repair did not pass to review. The original files are unchanged.')
        result.update(status=attempt['status'], attempts=attempt['attempts'], prompt=prompt)
    return _record(home, state, result, '', _load(home)['seal'])


def reply(home, message, *, turn, replace=False):
    home = Path(home)
    require(isinstance(message, str) and len(message) <= 4096, 'Give a short reply.')
    waiting = re.fullmatch(r"(?:not sure|i don['’]t know|no idea|i need more time|i am not sure|"
                            r"let me think|i need more time to decide|unknown|maybe)[.! ]*",
                            message.strip(), re.I)
    line = 'pause' if waiting and not replace else reader.clean(message)
    with exclusive(home):
        row = _load(home)
        state, old = row['state'], row['view']
        require(type(turn) is int and old['turn'] == turn, 'This reply is for an older turn. Read the latest message.')
        require(old['status'] in {'NEEDS_INPUT','NEEDS_REVISION','PAUSED','AWAITING_CONFIRMATION'}
                and not (home/'work.json').exists(), 'This discussion has already released work.')
        if replace:
            require('exercise' not in state, 'Use a fresh discussion for changed exercise files.')
            state = _initial(line)
        elif line.casefold().strip(' .!') in _CONFIRM:
            return _release(home, row, line)
        else:
            state = _revise(state, old, line)
        return _record(home, state, _view(state, turn+1, 'exercise' in state), message, row['seal'])


def command(args):
    require(args.ollama is None or args.request is not None,
            'Use --ollama only with a new --request.')
    responding = args.reply is not None or args.replace is not None
    require(responding == (args.turn is not None), 'Include --turn with a reply or a replacement.')
    if responding:
        view = reply(args.home, args.reply if args.reply is not None else args.replace,
                     turn=args.turn, replace=args.replace is not None)
    elif args.exercise is not None or args.request is not None:
        view = begin(args.home, args.request, exercise=args.exercise, ollama=args.ollama)
    else:
        view = current(args.home)
    if args.json:
        return view
    while True:
        print(f"Turn {view['turn']}")
        if args.exercise is not None and view['turn'] == 1:
            print(view['goal'])
        if view['status'] in ('AWAITING_CONFIRMATION', 'NEEDS_INPUT'):
            if view['restatement']:
                print(view['restatement'])
        print(view['prompt'], flush=True)
        if not args.chat or view['status'] not in ('NEEDS_INPUT', 'NEEDS_REVISION', 'AWAITING_CONFIRMATION'):
            return view
        try:
            response = input('> ')
        except EOFError:
            return view
        if response.strip().lower() in ('exit', 'quit'):
            return view
        if not response.strip():
            continue
        if response.strip().casefold().strip(' .!') in _CONFIRM and view['status'] != 'AWAITING_CONFIRMATION':
            print('Please answer the question first.')
            continue
        replace = response.lower().startswith('replace ')
        view = reply(args.home, response[8:] if replace else response,
                     turn=view['turn'], replace=replace)
