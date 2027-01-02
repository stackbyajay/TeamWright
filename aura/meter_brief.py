"""Read conversational requests about additive counts in nested groups.

Quantities must form one consistent chain. Display wording alone is never
authority to reset a saved count. The caller still needs user confirmation.
"""
import re

from .requirement_reader import _noun, read


_WORD = r"[a-z]+(?:-[a-z]+)*"
_DONE = r"(?:full|complete|completed|finished|filled|whole|fully [a-z]+)"
_ARTICLE = r"(?:(?:a|an|each|every|one|1|the) )?"
_COUNT = re.compile(rf"\b(\d+) (?:{_DONE} )?({_WORD})\b")
# e.g. "12 sheets make a pad", "3 credits per finished pad"
_AFTER = re.compile(
    rf"^ (?:makes?|forms?|wins?|finishes|finish|fills?|completes?|becomes?|go(?:es)? (?:in|into)|"
    rf"fit in|onto each|on each|in each|per|for each|for every|count as|"
    rf"to (?:make|fill|finish|complete)|to|are needed for|are in|in a|in one|in 1)"
    rf" {_ARTICLE}(?:{_DONE} )?({_WORD})\b"
)
# e.g. "a pad holds 12 sheets", "a box closes when all 8 pads are full"
_BEFORE = re.compile(
    rf"\b({_WORD}) (?:holds?|takes?|contains?|lasts?|needs?|fits?|is|has|uses?|earns?|gets?|gives?|"
    rf"requires?|consists of|is made (?:up )?of|(?:is )?worth|means?|counts as|contains exactly|"
    rf"(?:closes|fills|is full|is complete) (?:when|once|after|as soon as)"
    rf"(?: it (?:contains|has|holds))?(?: all)?) $"
)
_ADD = re.compile(r"\b(?:adds?|added|additional|brings?|incoming|extra|drops? another|sends? (?:a |one )?(?:batch|burst|packet) of|increments?|more|"
                  r"arrive[sd]?|received|increases?|contributes?|since the (?:last|previous))\b")
_SAVE = re.compile(r"\b(?:sav(?:e[sd]?|ing)|stor(?:e[sd]?|ing)|retain\w*|keep\w*|remember\w*|"
                   r"state|counter|record\w*|register|preserve\w*|track\w*|reset\w*|carry|maintain\w*)\b")
_TOTAL = re.compile(r"\b(?:total|cumulative|overall|all[ -]time|lifetime|entire|running (?:sum|count)|"
                    r"since|across (?:all|every|multiple)|including (?:earlier|previous|past))\b")
_CURRENT = re.compile(r"\b(?:current|open|active|in progress|resets?|left over|"
                      r"start(?:s|ing)? (?:over|at zero)|back to zero|zero it|remainder)\b")
_OUT = re.compile(r"\b(?:show\w*|display\w*|report\w*|output\w*|return\w*|send\w*|"
                  r"sent|tell me|want to see|integer|give[sn]?|light(?:s)? up|print\w*|emit\w*|award\w*|readout|screen|indicate\w*)\b")
_NUMBERS = ("zero one two three four five six seven eight nine ten eleven twelve thirteen "
            "fourteen fifteen sixteen seventeen eighteen nineteen twenty").split()
_NUM = re.compile(r"\b(?:" + "|".join(_NUMBERS) + r")\b")


def storage_answer(text: str):
    """Accept a single explicit choice. Do not guess from a yes or a negation."""
    if not isinstance(text, str) or len(text) > 4096:
        return None
    value = text.casefold().strip(" .!")
    if re.search(r"\b(?:or|maybe|not|never|unsure|either|without)\b|n['’]t|\?", value):
        return None
    if value in ("zero", "0", "just this one", "start fresh", "the new group only"):
        return "current"
    total = bool(_TOTAL.search(value))
    current = bool(_CURRENT.search(value))
    if total != current:
        return "total" if total else "current"
    return None


def _relations(sentence):
    """Yield (container, quantity, contents) from each explicit rate."""
    for match in _COUNT.finditer(sentence):
        number, unit = match.groups()
        left, right = sentence[:match.start()], sentence[match.end():]
        # The container can precede the amount, as in “fill a tray with 8 boxes”.
        parent_first = re.search(
            rf"\b(?:make|form|fill|pack|build) {_ARTICLE}({_WORD}) (?:with|from|using) $", left)
        if parent_first:
            yield _noun(parent_first[1]), int(number), _noun(unit)
            continue
        # A rate may refer back to either noun in the same sentence.
        if unit == 'per':
            prior = re.search(rf"\b({_WORD}s) for (?:these|those) {_WORD},? $", left)
            if not prior:
                continue
            unit, right = prior[1], ' per' + right
        after = _AFTER.match(right)
        before = _BEFORE.search(left) or re.search(
            rf"\b(?:per|for each|for every) (?:{_DONE} )?({_WORD}),? (?:give|show|count|send|allow|award) $",
            left)
        if right.startswith(' each'):
            before = re.search(rf"\b({_WORD}) at $", left)
        parent = after or before
        if parent and parent[1] not in ('a', 'an', 'the', 'it', 'they', 'this', 'that'):
            yield _noun(parent[1]), int(number), _noun(unit)


def _storage(sentences):
    decisions = set()
    for sentence in sentences:
        for clause in re.split(r", |\b(?:but|and|while)\b", sentence):
            if _SAVE.search(clause) and not _OUT.search(clause):
                choice = storage_answer(clause)
                if choice:
                    decisions.add(choice)
                elif _TOTAL.search(clause) or _CURRENT.search(clause):
                    return None
    if len(decisions) == 1:
        return decisions.pop()
    return None


def _plural(word):
    if word.endswith(('s', 'x', 'ch', 'sh')):
        return word + 'es'
    if re.search('[^aeiou]y$', word):
        return word[:-1] + 'ies'
    return word + 's'


def _additive(sentences, unit):
    names = rf"\b(?:{unit}|{_plural(unit)})\b"
    for line in sentences:
        for clause in re.split(r", |\b(?:but|and|while)\b", line):
            if re.search(names, clause) and (_ADD.search(clause) or re.search(
                    rf"\b(?:new|newly {_WORD}) {names}", clause)):
                return True
    return False


def parse(text: str, storage: str | None = None):
    """Return supported facts with source sentences or leave the job to the general interview."""
    if not isinstance(text, str) or len(text) > 4096 or storage not in (None, 'current', 'total'):
        return None
    evidence = [s.strip() for s in re.findall(r"[^.!?;\n]+[.!?;]?", text) if s.strip()]
    lower = ' '.join(text.lower().split())
    if re.search(r"\d[.,]\d|[-−]\s*\d|\d{11}|[+*/]|\b(?:unless|maybe|subtract\w*|negative|"
                 r"more than|less than|at least|up to|double|triple|half|deduct\w*|average|"
                 r"stop|pause|limit|disable|restart|cap|skip|except|ignore|instead|approximately|about|round(?:ed|ing| (?:up|down|off|to))|percent|scale|plus|minus)\b", lower):
        return None
    sentences = [_NUM.sub(lambda m: str(_NUMBERS.index(m[0])), ' '.join(s.lower().split()))
                 for s in evidence]
    for sentence in sentences:
        if re.search(r"\b\d+[ -]\d+\b|\b(?:thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand)\b", sentence):
            return None
        if re.search(r"\b(?:or|not|never|without)\b|n['’]t", sentence):
            if not _SAVE.search(sentence) or _COUNT.search(sentence) or _OUT.search(sentence):
                return None
    edges = {entry for s in sentences for entry in _relations(s)}
    # Three facts, two nested groups and an output rate for each small group.
    if len(edges) != 3 or any(n <= 0 for _, n, _ in edges):
        return None
    chains = []
    for group, size, small in edges:
        children = [(n, unit) for parent, n, unit in edges if parent == small]
        if len(children) != 2:
            continue
        for width, raw in children:
            factor, output = next(pair for pair in children if pair != (width, raw))
            if len({raw, small, group, output}) != 4:
                continue
            if _additive(sentences, raw):
                chains.append((group, size, small, width, raw, factor, output))
    if len(chains) != 1:
        return None
    group, size, small, width, raw, factor, output = chains[0]
    span = width * size
    if span > 10**10 or factor > 10**10 or not _OUT.search(lower):
        return None
    units, parts, outputs = map(_plural, (raw, small, output))
    # "That group" can refer back to a single already named current group.
    demonstrative = '|that' if f'current {group}' in lower else ''
    scope = (rf"(?:(?:open|current|active|present|this|current open{demonstrative}) {group}|"
             rf"{group} (?:now open|currently forming|in progress|we(?:'re| are) filling))")
    if not any(re.search(rf"\b{scope}\b", s) and re.search(rf"\b(?:{small}|{parts})\b", s)
               and re.search(rf"\b{_DONE}\b", s) for s in sentences):
        return None
    storage = storage or _storage(sentences)
    goal = f"Report {factor} {output if factor == 1 else outputs} per completed {small} in the current {group}."
    when = f"After each addition, count {width} {units} per {small} and {size} {parts} per {group}."
    result = dict(goal=goal, when=when, storage=storage, evidence=evidence, width=width, size=size,
                  factor=factor, raw=raw, small=small, group=group, output=output,
                  requirement=None, preserve=None, example=None, question=None)
    if storage is None:
        result['question'] = (f"When the {group} fills, should I keep the total {units} so far "
                              f"or only the {units} in the new {group}?")
        return result
    keep = (f"the total {units} since startup" if storage == 'total'
            else f"only the {units} within the current {group}")
    saved = span if storage == 'total' else 0
    example = (f"starting at zero, adding {width} {units} should show {factor} {output if factor == 1 else outputs}. "
               f"At {span} {units} the {group} fills. "
               f"Show 0 {outputs} and keep {saved} {units}.")
    description = (f"Each event adds new {units}. Store {keep}. Each {small} contains {width} {units}. "
                   f"Each {group} contains {size} {parts}. Find the whole {parts} within the current {group}. "
                   f"Report {factor} {outputs} per {small}.")
    rule = read(description, initial_supplied=True)
    if not rule or (rule['span'], rule['units'], rule['state'], rule['middle']) != (
            span, size, 'total' if storage == 'total' else 'cyclic', 'cyclic'):
        return None
    return dict(result, preserve=f"Keep {keep}.", example=example, requirement=description)
