"""End-of-session feedback.

The model writes the feedback; this module decides what is safe to show. A quote
is only ever returned as the student's own words, sliced out of the transcript.
"""

import re
from dataclasses import asdict, dataclass, replace

from server.models import AREAS, AreaFeedback, Feedback, Line, Signal
from server.rules import credited

MIN_TURNS = 2
MIN_WORDS = 8
MIN_QUOTE_WORDS = 3

_WORD = re.compile(r"\w+(?:['\u2019]\w+)*")
_QUOTED = re.compile(
    r"[\"\u201c\u201d]([^\"\u201c\u201d]+)[\"\u201c\u201d]"
    r"|(?<!\w)['\u2018]([^\u2018]+?)['\u2019](?!\w)"
)

TOO_SHORT = Feedback(
    *(
        AreaFeedback("This session was too short to assess fairly.", improvement)
        for improvement in (
            "Next time, stay a little longer and ask Margaret how she is feeling.",
            "Next time, try asking her permission and giving her a real choice.",
            "Next time, try finding out what matters to her before mentioning the shower.",
        )
    )
)

# After a pause for distress there is nothing to coach. The page shows the first
# line under "What went well" and the second under "When you are ready".
AFTER_DISTRESS = Feedback(
    AreaFeedback(
        "You said how things were for you, and that is good communication.",
        "Your trainer is there to listen, about this or anything else.",
    ),
    AreaFeedback(
        "Stopping was your choice to make, and it was a good one.",
        "Talk with your trainer about whether, and when, to come back to this.",
    ),
    AreaFeedback(
        "Looking after yourself matters as much as looking after Margaret.",
        "Take whatever time you need. There is nothing here to catch up on.",
    ),
)
_STAY = re.compile(
    r"\b(too (short|brief)|longer|keep going|carry on|stay in|don't stop)\b", re.IGNORECASE
)


def student_lines(lines: list[Line]) -> list[Line]:
    return [line for line in lines if line.by_student]


def is_too_short(lines: list[Line]) -> bool:
    said = student_lines(lines)
    words = sum(len(_WORD.findall(line.text)) for line in said)
    return len(said) < MIN_TURNS or words < MIN_WORDS


def find_quote(quote: str | None, lines: list[Line]) -> str | None:
    """Return the student's exact words matching quote, or None if invented.

    Case, spacing and punctuation may differ. The words may not, and they must
    be consecutive within a single turn. "now" on its own shows nothing, so a
    quote is at least three words, unless that was the whole turn.
    """
    words = _WORD.findall(quote or "")
    if not words:
        return None
    pattern = r"\W+".join(
        re.escape(word).replace("\u2019", "'").replace("'", "['\u2019]") for word in words
    )
    exact = re.compile(rf"(?<!\w){pattern}(?!\w)[.!?]?", re.IGNORECASE)
    for line in student_lines(lines):
        enough = len(words) >= min(MIN_QUOTE_WORDS, len(_WORD.findall(line.text)))
        if enough and (match := exact.search(line.text)):
            return match[0]
    return None


def validate(draft: Feedback, lines: list[Line], *, was_paused: bool = False) -> Feedback:
    """Drop invented quotes, including any hidden inside the prose. A blank
    strength means the model saw none, and gets a kind, truthful line instead.
    So does praise in an area where the rules gave no credit.
    Nobody who was distressed is told that they should have stayed."""
    backup = asdict(from_signals(lines))
    checked = {}
    for area in AREAS:
        given: AreaFeedback = getattr(draft, area)
        if was_paused:
            given = replace(
                given,
                strength="" if _STAY.search(given.strength) else given.strength,
                improvement="" if _STAY.search(given.improvement) else given.improvement,
            )
        strength, quote = _honest(given.strength, lines), find_quote(given.quote, lines)
        earned = [line for line in student_lines(lines) if _earned(area, line)]
        if not earned:
            strength = _NOTHING_SEEN[area]
        elif not strength or not find_quote(quote, earned):
            # Praise is only ever shown with a line that earned it.
            strength = strength or backup[area]["strength"]
            quote = backup[area]["quote"]
        improvement = _honest(given.improvement, lines) or backup[area]["improvement"]
        checked[area] = AreaFeedback(strength, improvement, quote)
    return Feedback(**checked)


def _earned(area: str, line: Line) -> bool:
    if not line.assessment:
        return False
    seen = credited(line.assessment)
    return any(seen & behaviour.seen_as for behaviour in BEHAVIOURS if behaviour.area == area)


def _honest(text: str, lines: list[Line]) -> str | None:
    text = " ".join(text.split())
    quotes = [double or single for double, single in _QUOTED.findall(text)]
    return text if all(find_quote(quote, lines) for quote in quotes) else None


@dataclass(frozen=True)
class Behaviour:
    """Something an observer could tick off, and the area it counts towards."""

    area: str
    name: str
    seen_as: frozenset[Signal]
    praise: str
    next_step: str


def _behaviour(area: str, name: str, seen_as: set[Signal], praise: str, next_step: str):
    return Behaviour(area, name, frozenset(seen_as), praise, next_step)


# In order of importance within each area.
BEHAVIOURS = (
    _behaviour(
        "communication", "gives clear information", {Signal.EXPLAINS},
        "You explained what you were offering in plain words.",
        "Try explaining what will happen, one small step at a time.",
    ),
    _behaviour(
        "communication", "listens and responds to what she says", {Signal.LISTENS},
        "You listened and responded to what Margaret told you.",
        "Try reflecting back what she says, so she knows you heard her.",
    ),
    _behaviour(
        "consent", "slows down or stops when she resists", {Signal.RESPECTS_REFUSAL},
        "You slowed down and respected Margaret's right to say no.",
        "When she hesitates, try pausing and letting her know that no is a fine answer.",
    ),
    _behaviour(
        "consent", "offers real choices and asks first",
        {Signal.OFFERS_CHOICE, Signal.ASKS_PERMISSION},
        "You asked Margaret what she wanted and left the decision with her.",
        "Try offering a real choice, such as a basin wash or coming back later.",
    ),
    _behaviour(
        "dignity", "protects her privacy", {Signal.PROTECTS_PRIVACY},
        "You thought about Margaret's privacy.",
        "Try telling her how you will keep her covered and private.",
    ),
    _behaviour(
        "dignity", "reassures her about her worries",
        {Signal.REASSURES, Signal.EASES_COLD, Signal.EASES_SLIPPING},
        "You took Margaret's worries seriously and helped her feel safe.",
        "Try asking what worries her, such as the cold or slipping, and offer to help with it.",
    ),
)  # fmt: skip

# What to say about each kind of pressure, most important first.
_PRESSURE = {
    "communication": (
        (Signal.RUSHES, "Slow down and leave space for her to answer."),
        (Signal.ORDERS, "Swap instructions for open questions about how she feels."),
        (Signal.DECEIVES, "Be honest with her, even when the truth is harder to say."),
    ),
    "consent": (
        (Signal.THREATENS, "Leave out consequences. Agreement under pressure isn't consent."),
        (Signal.IGNORES_REFUSAL, "When she says no, pause and acknowledge it first."),
        (Signal.DECEIVES, "Tell her plainly what you are asking, so her choice is real."),
        (Signal.ORDERS, "Ask whether she would like to, and accept either answer."),
    ),
    "dignity": (
        (Signal.BELITTLES, "Speak to her as an adult with a lifetime of experience."),
        (Signal.THREATENS, "Help her feel safe with you before anything else."),
        (Signal.RUSHES, "Let her set the pace, as it is her body and her day."),
    ),
}
_NOTHING_SEEN = {
    "communication": "You kept the conversation going, which gives you something to build on.",
    "consent": "You practised a conversation where consent really matters.",
    "dignity": "You took on a sensitive, personal conversation, and that takes practice.",
}
_NOTHING_MISSING = {
    "communication": "Go at her pace, and check she has understood each step.",
    "consent": "Keep checking in, as she can change her mind at any point.",
    "dignity": "Keep asking about her own routine and what makes her comfortable.",
}


def from_signals(lines: list[Line]) -> Feedback:
    """Feedback built only from what the classifier observed, turn by turn.

    Used in mock mode, and as a fallback so a provider outage at the end of a
    session never costs the student their feedback.
    """
    said = [line for line in student_lines(lines) if line.assessment]

    def latest(signals: frozenset[Signal]) -> str | None:
        return next((x.text for x in reversed(said) if credited(x.assessment) & signals), None)

    areas = {}
    for area in AREAS:
        behaviours = [b for b in BEHAVIOURS if b.area == area]
        shown = next((b for b in behaviours if latest(b.seen_as)), None)
        missing = next((b for b in behaviours if not latest(b.seen_as)), None)
        pressure = next((p for p in _PRESSURE[area] if latest(frozenset({p[0]}))), None)

        improvement = _NOTHING_MISSING[area]
        if pressure:
            improvement = pressure[1]
        elif missing:
            improvement = missing.next_step
        evidence = shown.seen_as if shown else frozenset({pressure[0]}) if pressure else None
        areas[area] = AreaFeedback(
            strength=shown.praise if shown else _NOTHING_SEEN[area],
            improvement=improvement,
            quote=latest(evidence) if evidence else None,
        )
    return Feedback(**areas)
