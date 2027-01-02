"""Read explicit additive counters from short English service descriptions."""

import re

_NAME = r"[a-z]+(?:-[a-z]+)*"
_COUNT = rf"([1-9][0-9]*)\s+({_NAME})\b"
# A group can name two equivalent sizes, or a separate sentence can size one unit.
_SIZE = re.compile(
    rf"\b({_NAME})\s+(?:of|has|holds|contains|comprises|consists of|is|equals|=)\s+{_COUNT}"
    rf"(?:\s*,?\s*(?:or(?: equivalently)?|equivalent to|equal to|=|\()\s*{_COUNT})?"
)
_PER = re.compile(rf"\b([1-9][0-9]*)\s+(?:{_NAME} )?({_NAME})\s+(?:per|in each|in one|to a)\s+({_NAME})\b")
_NESTED = re.compile(rf"\b{_COUNT}\s+(?:of|with)\s+{_COUNT}\s+(?:each|apiece)\b")
_WHOLE = re.compile(rf"\b(?:whole|complete|completed)\s+({_NAME})\b")
_INITIAL = re.compile(
    r"\b(?:initial|starting|given|supplied|provided)\s+(?:[a-z]+\s+){0,3}"
    r"(?:reading|count|value|state|total|position|counter)\b"
)
_EVENT = re.compile(
    r"\b(?:each|every|an?)\s+(?:[a-z]+\s+)?(?:event|input|update|reading|batch|delivery|shipment|addition)\s+"
    r"(?:adds|advances|increments|contributes|"
    r"(?:is|counts|specifies|supplies|gives|reports|delivers|represents|brings|provides|carries)\b"
    r".*?\b(?:new|additional|more|extra|increment|delta|incoming|arrived|received))\b"
)
_STORED = re.compile(r"\b(?:stores?|stored|state|retains?|keeps?|preserve|maintains?|accumulate|counter|register|records?)\b")
_TOTAL = re.compile(
    r"\b(?:full|entire|total|overall|cumulative|lifetime|across all|"
    r"since (?:the )?(?:start|startup|power[- ]on|beginning|reset))\b"
)
_WRAP = re.compile(r"\b(?:wraps?|wrapping|modulo|resets?|rolls? over|remainder)\b")
_OUTPUT = re.compile(r"\b(?:emits?|outputs?|reports?|returns?|displays?|encodes?|sends?|publishes|publish|selects?|indicator)\b")
_RESCALED = re.compile(r"\b(?:twice|times|double|triple|half|multipl\w+|divid\w+|scaled|squared)\b|[*/]")
_EXCLUDE = re.compile(
    r"\b(?:no|not|never|without|except|unless|instead|ignor\w+|discard\w*|override|if|may|maybe|"
    r"optional|either|alternatively|negative|subtracts?|decrements?|average|mean|"
    r"clamp|saturate|distance|offset|alignment)\b|n't\b|[-−]\s*\d|\d[.,]\d|[\x00`{}]"
)


def _noun(word):
    if word.endswith(("xes", "ches", "shes", "sses")):
        return word[:-2]
    if word.endswith("ies"):
        return word[:-3] + "y"
    return word.removesuffix("s") if not word.endswith("ss") else word


def _sizes(text):
    """Collect directed size facts without choosing between conflicting numbers."""
    sizes = {}

    def add(group, count, unit):
        sizes.setdefault(_noun(group), {}).setdefault(_noun(unit), set()).add(int(count))

    for group, count, unit, other, name in _SIZE.findall(text):
        add(group, count, unit)
        if other:
            add(group, other, name)
    for count, unit, group in _PER.findall(text):
        add(group, count, unit)
    for _, part, count, raw in _NESTED.findall(text):
        add(part, count, raw)
    for rate in re.findall(r"\b(\d+)\s*hz\b", text):
        add("second", rate, "tick")
    return sizes


def _scales(sizes, whole, event_words):
    for group, parts in sizes.items():
        if whole not in parts or group == whole:
            continue
        rates = sizes.get(whole, {})
        for raw in ((parts.keys() | rates.keys()) & event_words) - {whole, group}:
            if parts.keys() - {raw, whole} or len(parts[whole]) != 1:
                continue
            units, = parts[whole]
            spans = parts.get(raw, set()) | {units * k for k in rates.get(raw, ())}
            if len(spans) == 1:
                span, = spans
                if span and span % units == 0:
                    yield group, raw, span, units


def read(requirement: str, *, initial_supplied=False):
    """Return one supported interpretation and its source clauses, or None."""
    if not isinstance(requirement, str) or len(requirement) > 8192:
        return None
    text = requirement.lower()
    if _EXCLUDE.search(text) or re.search(r"\d{19}", text) or not _OUTPUT.search(text):
        return None
    if re.search(r"\bor\b", _SIZE.sub("", text)):
        return None
    clauses = [s.strip() for s in re.findall(r"[^.!?;\n]+[.!?;]?", requirement) if s.strip()]
    lines = [s.lower() for s in clauses]
    events = [s for s in lines if _EVENT.search(s)]
    targets = [_noun(word) for word in _WHOLE.findall(text)]
    if (len(events) != 1 or len(targets) != 1 or _RESCALED.search(events[0])
            or not (initial_supplied or _INITIAL.search(text))):
        return None
    words = {_noun(w) for w in re.findall(_NAME, events[0].partition(",")[0])}
    scales = list(_scales(_sizes(text), targets[0], words))
    if len(scales) != 1:
        return None
    group, raw, span, units = scales[0]
    local = re.compile(
        rf"\b(?:in|within|on|during|for|of) (?:the |a )?(?:current |this |each |present )?{group}\b"
        rf"|\b(?:in|on) the current pass (?:alone|through (?:the )?{group})\b"
    )
    states, middle, evidence = set(), None, []
    raw_stored = False
    for original, line in zip(clauses, lines):
        names = {_noun(w) for w in re.findall(_NAME, line)}
        target, wrap = _WHOLE.search(line), _WRAP.search(line)
        if wrap and group not in names and not re.search(rf"\b{span}\b", line):
            return None
        cyclic = bool(local.search(line) or wrap)
        total = bool(_TOTAL.search(line))
        if target:
            if total and cyclic:
                return None
            if cyclic or total:
                middle = "cyclic" if cyclic else "total"
            elif re.search(r"\b(?:from|in|of) (?:the )?(?:stored|current) (?:count|state|value|reading)\b", line):
                middle = "stored"
        elif wrap or (_STORED.search(line) and (raw in names or "count" in names)):
            if total and cyclic:
                return None
            if total or cyclic:
                states.add("cyclic" if cyclic else "total")
                raw_stored |= raw in names
        elif not (_EVENT.search(line) or _INITIAL.search(line) or _SIZE.search(line) or _PER.search(line)):
            # Permit a service introduction and a separate encoding instruction.
            if (_OUTPUT.search(line) or (line == lines[0] and re.match(r"(?:a|an|the|this)\b", line))
                    or (middle and re.search(r"\b(?:index|address|spacing|position|order|wired)\b", line)
                        and not (_STORED.search(line) or _TOTAL.search(line) or wrap))):
                continue
            return None
        evidence.append(original)
    if not raw_stored or len(states) != 1 or not middle:
        return None
    state, = states
    if middle == "stored":
        middle = state
    if state == "cyclic" and middle == "total":
        return None
    return dict(state=state, middle=middle, span=span, units=units, evidence=evidence)
