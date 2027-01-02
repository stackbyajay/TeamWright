"""Extract a small reviewable brief from everyday English, without calling a provider."""
import re

from .engineering import require
from .intake import text

ASK = {
    'goal': 'What should change, and what result do you want?',
    'when': 'When should that happen? Give the trigger or say it should always apply.',
    'preserve': 'What must keep working or stay unchanged?',
    'example': 'Give one example. What goes in, and what should happen?',
}
# A separate AM or PM requires a twelve-hour clock. Never match just the
# first digit of an invalid time. Preserve the earlier single-hour shorthand.
_CLOCK = (r"(?:(?:0?[1-9]|1[0-2])(?::[0-5][0-9])?\s*[ap]m|"
          r"(?:[01]?[0-9]|2[0-3]):[0-5][0-9](?!\s*[ap]m\b)|"
          r"[0-9](?!:|\s*[ap]m\b))\b")
_TIME_TOKEN = re.compile(r"\bat ([0-9]+(?::[0-9]+(?:\s*[ap]m)?|\s*[ap]m))\b", re.I)
_CLOCK_ASK = "What time should I use? Please give a valid 24-hour time or a time with AM or PM."


def _bad_time(line):
    return next((m for m in _TIME_TOKEN.finditer(line) if not re.fullmatch(_CLOCK, m[1], re.I)), None)


# A source sentence may carry both the action and its trigger. Show it once.
_TRIGGER = re.compile(
    r"\b(?:when(?:ever)?|once|if|until|while|after|before|during|as soon as|on (?:each|every|the (?:next|first|last))|"
    r"as (?:I|we|they|you)|each time|every time|always|at all times|every (?:\w+ )?\w+|"
    r"at " + _CLOCK + r"|on (?:startup|boot|launch|save|login|shutdown|opening)|above|below|exceeds?|"
    r"reaches?|falls? (?:to|under)|drops? (?:to|under)|in (?:[a-z-]+ ){1,3}(?:mode|view|screen|tab)|at least|at most|daily|nightly|weekly|permanently|immediately|all the time)\b", re.I)
_PRESERVE = re.compile(
    r"\b(?:keep(?:s|ing)?|retain|preserve|protect|leave|remains?|stays?|still|unchanged|intact|"
    r"untouched|as (?:it is|they are|before|usual|today)|as[- ]is|same as|continue|"
    r"without (?:losing|changing|touching|affecting|deleting)|"
    r"(?:do not|don't|mustn't|shouldn't|never|must not|should not) "
    r"(?:touch|lose|change|drop|remove|affect|alter|interrupt|break|delete|stop|reset|overwrite))\b", re.I)
_EXAMPLE = re.compile(
    r"\b(?:for (?:example|instance)|say|suppose|imagine|e\.g\.|such as|an example|as an example|"
    r"as a (?:test|check)|so if|so when|to check|this means|that means)\b|(?:->|→)", re.I)
_ACTION = re.compile(
    r"\b(?:add|adjust|allow|alert|append|ask|automatically|beep|blink|flash|block|bring|build|calculate|call|cap|change|check|"
    r"clear|close|convert|copy|count|create|delay|disable|display|drop|email|enable|export|"
    r"find|fix|flag|generate|get|give|hide|highlight|ignore|include|limit|lock|log|lower|make|merge|"
    r"mark|measure|move|mute|snap|need|notify|open|pause|play|post|prevent|print|process|put|raise|"
    r"read|record|reduce|reject|release|remind|remove|rename|report|request|reset|resume|retry|"
    r"return|round|roll|redirect|forward|run|save|send|set|show|shut|silence|skip|sort|sound|start|stop|store|switch|take|"
    r"tell|track|trigger|turn|update|use|vibrate|wait|want|warn|write|should|must|needs? to)\b", re.I)
_UNCLEAR = re.compile(
    r"\b(?:not sure|not decided|haven't decided|undecided|unclear|tbd|unsure|either|maybe|"
    r"perhaps|i guess|possibly|something like|roughly|as appropriate|somehow|whichever|no idea|i need more time|later on|hold off|can't decide|don't know|"
    r"or (?:maybe |possibly )?\d+|sooner or later|as needed)\b", re.I)
_NO_ANSWER = re.compile(r"(?:yes|no|ok(?:ay)?|fine|correct|sure|confirmed?|proceed|go ahead|"
                        r"sounds good|looks good|that's right|i agree|you decide|whatever|idk|"
                        r"i (?:don't|do not) know|not sure|same|it|that|maybe|soon)[.! ]*", re.I)


def clean(message):
    require(text(message) and all(c.isprintable() or c in '\n\t\r' for c in message),
            'Please give a clear request or answer.')
    return ' '.join(message.split()).replace('’', "'")


def _clauses(message):
    parts = re.split(r'(?<=[.!?;])\s+|(?<!\bto),?\s+(?=(?:but |and )?(?:please )?'
                     r"(?:keep |retain |leave |preserve |don't (?:change|touch|remove|lose) |"
                     r"do not (?:change|touch|remove|lose) |for example[, ]|for instance[, ]))",
                     message, flags=re.I)
    for part in parts:
        line = re.sub(r"^(?:(?:hey|hi|okay|ok|well|so|also|actually|basically|and|but|please|"
                      r"i'd like to|we'd like to|can (?:you|we)|could (?:you|we)|would you|i'd like you to|i want you to)[, ]+)+", '',
                      part, flags=re.I).strip(' ,;')
        if line and line.lower() not in ('and', 'but', 'also', 'please', 'so') and not _NO_ANSWER.fullmatch(line):
            yield line


def _testable(line):
    return bool(len(line.split()) >= 4 and re.search(
        r"\b(?:is|are|must|would|should|will|get[s]?|gives?|becomes?|shows?|displays?|returns?|"
        r"expect\w*|stays?|leave|see|remains?|produces?|then|want|need|means|triggers?|"
        r"prints?|sends?|goes|comes|turns?|receives?|still|results?|makes?)\b|->|→|\d.*,.*\w",
        line, re.I))


def _conflict(line):
    return bool(_UNCLEAR.search(line) or re.search(
        r"\b(?:versus|vs\.?|or (?:at|after|before|when|only|every|instead)|can't decide)\b",
        line, re.I))


def _generated_check(facts):
    """Offer a concrete input only for a clear, integer percentage threshold."""
    action = facts.get('goal', '')
    condition = facts.get('when', '')
    match = re.search(r'\b(below|above|under|at least|at most) (\d{1,3})%', condition, re.I)
    if (not match or len(re.findall(r'\d+', condition)) != 1
            or re.search(r"\b(?:and|or|unless|except|not|don't)\b", condition, re.I)):
        return None
    threshold = int(match[2])
    if threshold > 100:
        return None
    value = threshold + {'below': -1, 'under': -1, 'above': 1}.get(match[1].lower(), 0)
    result = re.split(r'\s+(?:when|if|once|whenever)\s+', action, flags=re.I)[0]
    if 0 <= value <= 100 and re.match(r'(?:show|send|display|raise|sound|turn|warn|stop|start)\b',
                                      result, re.I) and not re.search(r'\d', result):
        return f'At {value}%, {result[0].lower() + result[1:]}'


def _condition(line):
    # Keep 'only' with its condition when a customer changes the trigger.
    found = re.search(r'\b(?:only )?(?:as soon as|when|whenever|if|once|after|before|during|while|until|'
                      r'in (?=(?:[a-z-]+ ){1,3}(?:mode|view|screen|tab)\b))\b', line, re.I)
    if not found:
        return '', line
    if found.start() == 0 and ',' in line:
        condition, action = line.split(',', 1)
        return action.strip(), condition
    return line[:found.start()].strip(), line[found.start():].strip(' ?!.')


def _choose_trigger(old, new):
    _, a = _condition(old)
    _, b = _condition(new)
    if a.casefold() == b.casefold():
        return None
    if (a.lower().startswith('only ') or b.lower().startswith('only ')
            or (a.lower().startswith('in ') and b.lower().startswith('in '))):
        a, b = re.sub('^only ', '', a, flags=re.I), re.sub('^only ', '', b, flags=re.I)
        return f'Should this happen {a} or {b}?'
    # A second instruction can narrow the first one even without numbers.
    # Ask for the combined rule instead of treating the last clause as a decision.
    return f'I found two timing rules. Should I use “{a}”, “{b}” or both?'


def _retention_choice(line):
    # Show both instructions. The lead cannot decide which data to discard.
    keep = r'(?:keep|preserve|retain|save)'
    drop = r'(?:delete|remove|discard|erase|drop)'
    parts = re.split(r',?\s+(?:but|whereas|yet|or)\s+', line, flags=re.I)
    if len(parts) != 2:
        return None
    for left, right in ((keep, drop), (drop, keep)):
        a = re.search(r'\b' + left + r'\b.*', parts[0], re.I)
        b = re.search(r'\b' + right + r'\b.*', parts[1], re.I)
        if a and b:
            if re.search(r"\b(?:never|not|don't|without|mustn't)\b", line, re.I):
                return ASK['preserve']
            return f'Should I {a[0].strip(" .,?!")} or {b[0].strip(" .,?!")}?'
    return None


def _overwrite_rule(line):
    """Read only a direct instruction about a named item, without guessing aliases."""
    text = re.sub(r"^(?:we|i) (?:also )?need ", "", line.strip(" .!"), flags=re.I)
    kept = re.fullmatch(r"(?:(?:keep|retain|preserve|leave|don't overwrite|do not overwrite) (.+?)"
                        r"(?: (?:unchanged|untouched|intact))?|(.+?) left untouched)", text, re.I)
    if kept:
        return "keep", kept[1] or kept[2], ""
    changed = re.fullmatch(r"(?:overwrite (.+?)|(.+?) overwritten)( with .+)?", text, re.I)
    if changed:
        return "overwrite", changed[1] or changed[2], changed[3] or ""


def _overwrite_choice(parts):
    """Withhold the two contested clauses from all fields until a choice is made."""
    pieces = [piece for line in parts for piece in
              re.split(r",? (?:and|but|or) (?=overwrite )", line, flags=re.I)]
    groups = {}
    for index, line in enumerate(pieces):
        rule = _overwrite_rule(line)
        if rule:
            action, target, suffix = rule
            groups.setdefault(target.casefold(), []).append((index, action, target, suffix))
    pending, hidden = [], set()
    for rules in groups.values():
        if len({rule[1] for rule in rules}) < 2:
            continue
        hidden.update(rule[0] for rule in rules)
        target = rules[0][2]
        suffixes = {rule[3] for rule in rules if rule[1] == 'overwrite'}
        if len(suffixes) > 1:
            return parts, [{'ask': 'Please replace the request with one overwrite rule for each item.'}]
        suffix = suffixes.pop()
        pending.append(dict(target=target, suffix=suffix,
                            ask=f'Should I keep {target} unchanged or overwrite it{suffix}?'))
    return ([s for i,s in enumerate(pieces) if i not in hidden] if pending else parts), pending


def _choose_overwrite(choice, line):
    """A short selection may refer to the named item. Reject a different instruction."""
    target, suffix = choice["target"], choice["suffix"]
    answer = re.sub(r"^please ", "", line.strip(" .!"), flags=re.I)
    if answer.casefold() in ("keep", "overwrite"):
        answer += " it"
    rule = _overwrite_rule(answer)
    if not rule:
        return None
    action, name, replacement = rule
    if name.casefold() not in ("it", target.casefold()) or (
            replacement and replacement.casefold() != suffix.casefold()):
        return None
    return f"Keep {target} unchanged." if action == "keep" else f"Overwrite {target}{suffix}."


def _exclusive_rules(line):
    """Find competing exclusive triggers in one sentence, even with different speakers."""
    marker = r'\bonly (?=(?:when|if|once|while|after|before|during|in|on|at)\b)'
    parts = re.split(r',?\s+(?:but|whereas|yet|or|and)\s+', line, flags=re.I)
    choices = [piece[m.end():].strip(' .,?!') for piece in parts
               if (m := re.search(marker, piece, re.I))]
    if len(choices) < 2:
        # Named offsets can disagree without the word "only".
        offsets = re.findall(r'\b\d+(?:\.\d+)?\s+(?:seconds?|minutes?|hours?|days?|weeks?)'
                             r'\s+(?:before|after)\s+[^,.;!?]+?(?=,|\s+(?:or|but|and|whereas)\b|[.;!?]|$)',
                             line, re.I)
        if len({item.casefold() for item in offsets}) < 2:
            return None
        if len(offsets) > 2:
            return 'I found several times. Which schedule should I use?'
        return f'Should this happen {offsets[0]} or {offsets[1]}?'
    if len(choices) == 2 and choices[0].casefold() != choices[1].casefold():
        return f'Should this happen {choices[0]} or {choices[1]}?'
    return 'I found more than one condition. Which rule should I use?'


def _illustration(line):
    """A separate input and its expected result. A request alone is not an example."""
    return bool(not line.endswith('?') and _testable(line) and
                re.search(r'\b(?:should|would|must|(?:want|expect) to see|becomes?|gives?|yields?|results? in|returns?)\b|->|→',
                          line, re.I))


def extract(request, *, quotes=None):
    """Keep the user's words for details that cannot safely be paraphrased."""
    quotes = quotes or {}
    parts, overwrite = _overwrite_choice(list(_clauses(clean(request))))
    facts, doubts, notes = {}, {}, []
    for line in parts:
        line = re.sub(r"(^|, )(?:could|can|would) ((?:the|my|our) [^,?]+?) "
                      r"(beep|blink|flash|show|play|sound|turn|stop|start|display|round)\b",
                      r"\1\2 should \3", line, flags=re.I)
        preserve = _PRESERVE.search(line)
        trigger = _TRIGGER.search(line)
        clause = line.rstrip(' .!?')
        retention = _retention_choice(line)
        if retention:
            doubts['preserve'] = retention
            continue
        choice = _exclusive_rules(line)
        if choice:
            doubts['when'] = choice
            action, _ = _condition(line)
            action = re.sub(r'\s+(?:exactly |just )?\d+(?:\.\d+)?\s+(?:seconds?|minutes?|hours?|days?|weeks?)$',
                            '', action, flags=re.I)
            if 'goal' not in facts and action and _ACTION.search(action):
                facts['goal'] = action
            continue
        # Only let a quoted example classify a distinct, complete source clause.
        quoted_case = (clause == quotes.get('example') and
                       (not trigger or re.match(r'^(?:if|when) .+, ', line, re.I)))
        illustrated = ('goal' in facts and 'example' not in facts and not preserve
                       and (quoted_case or re.match(r'^For .+, ', line, re.I))
                       and not re.search(r'\b(?:only (?:if|when)|instead|except|unless)\b', line, re.I)
                       and _illustration(line))
        sample = illustrated or _EXAMPLE.search(line) or (
            'goal' in facts and re.search(r'\d', line) and _testable(line)
            and not preserve and not trigger and not _conflict(line) and 'when' in facts
            and not re.match(r'(?:after|before|at least|at most|only)\b', line, re.I))
        if sample:
            if _testable(line) and not _conflict(line):
                facts['example'] = (facts.get('example', '') + ' ' + line).strip()
            else:
                doubts['example'] = ASK['example']
            continue
        if not preserve and (bad_time := _bad_time(line)):
            doubts['when'] = _CLOCK_ASK
            # Keep the recipient and any other details on either side of the rejected time.
            action = (line[:bad_time.start()].rstrip() + ' ' + line[bad_time.end():].lstrip()).strip(' ,.')
            if action and _ACTION.search(action):
                facts['goal'] = (facts.get('goal', '') + ' ' + action).strip()
            elif action:
                notes.append(action)
            continue
        if trigger and 'when' in facts and not preserve:
            previous = facts['when']
            question = _choose_trigger(previous, line)
            if question:
                doubts['when'] = question
                continue
        if preserve:
            facts['preserve'] = (facts.get('preserve', '') + ' ' + line).strip()
        elif (_ACTION.search(line) or clause == quotes.get('goal')) and len(line.split()) >= 3:
            facts['goal'] = (facts.get('goal', '') + ' ' + line).strip()
        elif not trigger:
            notes.append(line)
        if trigger and not preserve:
            facts['when'] = line
        if _conflict(line):
            key = 'preserve' if preserve else 'when' if trigger or 'when' in facts else 'goal'
            doubts[key] = 'I found more than one possibility. ' + ASK[key]
    goal = facts.get('goal', '')
    if re.fullmatch(r"(?:make|fix|improve|change|do|handle) (?:it|this|that|things)"
                    r"(?: (?:better|faster|right|work|properly))?[?.!]*", goal, re.I):
        facts.pop('goal')
    if notes:
        facts['details'] = ' '.join(notes)
    if overwrite:
        if 'preserve' in doubts:
            overwrite = [{'ask': 'Please replace the request with one clear rule for each disputed item.'}]
        doubts['preserve'] = overwrite
    return facts, doubts


def answer(facts, doubts, key, reply):
    """Only a substantive answer can complete a question. Never treat it as approval."""
    line = clean(reply)
    if key == 'preserve' and isinstance(doubts.get(key), list):
        choice, *rest = doubts[key]
        if 'target' not in choice:
            return False
        selected = _choose_overwrite(choice, line)
        if not selected:
            return False
        facts[key] = (facts.get(key, '').rstrip(' .') + '. ' + selected
                      if key in facts else selected)
        if rest:
            doubts[key] = rest
        else:
            del doubts[key]
        return True
    if (_NO_ANSWER.fullmatch(line) or _conflict(line) or line.endswith('?')
            or re.match(r'^(?:yes|ok|proceed|confirmed?|go ahead)\b', line, re.I)
            or re.match(r"^(?:no,|wait(?! until)|i need to|hold on|stop|later|actually,? change|i'll|let me)\b", line, re.I)
            or (key == 'preserve' and not _PRESERVE.search(line)
                and (_ACTION.search(line) or _TRIGGER.search(line) or len(line.split()) > 8))
            or (key == 'example' and not _testable(line))
            or (key == 'when' and not _TRIGGER.search(line) and not re.search(r'\d', line)
                and not re.match(r'^(?:on |at |every |each |immediately|all the time|from |as )', line, re.I))
            or (key == 'goal' and len(line.split()) < 3)):
        return False
    if key == 'when':
        if doubts.get('when') == _CLOCK_ASK:
            if not re.fullmatch(r'(?:at )?' + _CLOCK, line.strip(' .!'), re.I):
                return False
            if not line.lower().startswith('at '):
                line = 'at ' + line
        if _bad_time(line):
            return False
        old = facts.get('when')
        if old and old == facts.get('goal'):
            action, _ = _condition(old)
            if action and _ACTION.search(action):
                facts['goal'] = action
                subject = re.search(r'\bwhen (the [a-z ]+?) (?:drops|falls|goes|is|reaches)\b', old, re.I)
                if subject:
                    line = re.sub(r'\bit\b', subject[1], line, count=1, flags=re.I)
            else:
                facts.pop('goal')
        # An answer may repeat the action, e.g. 'Send the report when I sign in'.
        _, condition = _condition(line)
        if condition and facts.get('goal') and condition.lower().startswith('only '):
            line = condition
    facts[key] = line
    doubts.pop(key, None)
    return True


def complete(facts, doubts):
    checks = dict(facts)
    if not doubts and 'example' not in checks:
        sample = _generated_check(checks)
        if sample:
            checks['example'] = sample
    missing = {k: doubts.get(k, prompt) for k, prompt in ASK.items()
               if not checks.get(k) or k in doubts}
    if isinstance(missing.get('preserve'), list):
        missing['preserve'] = missing['preserve'][0]['ask']
    return checks, missing
