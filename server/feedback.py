"""End-of-session feedback.

The model writes the feedback; this module decides what is safe to show. A quote
is only ever returned as the student's own words, sliced out of the transcript.
"""

import re
from dataclasses import asdict

from server.models import AREAS, AreaFeedback, Feedback, Line, Signal

MIN_TURNS = 2
MIN_WORDS = 8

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


def student_lines(lines: list[Line]) -> list[Line]:
    return [line for line in lines if line.by_student]


def is_too_short(lines: list[Line]) -> bool:
    said = student_lines(lines)
    words = sum(len(_WORD.findall(line.text)) for line in said)
    return len(said) < MIN_TURNS or words < MIN_WORDS


def find_quote(quote: str | None, lines: list[Line]) -> str | None:
    """Return the student's exact words matching quote, or None if invented.

    Case, spacing and punctuation may differ. The words may not, and they must
    be consecutive within a single turn.
    """
    words = _WORD.findall(quote or "")
    if not words:
        return None
    pattern = r"\W+".join(
        re.escape(word).replace("\u2019", "'").replace("'", "['\u2019]") for word in words
    )
    exact = re.compile(rf"(?<!\w){pattern}(?!\w)[.!?]?", re.IGNORECASE)
    for line in student_lines(lines):
        if match := exact.search(line.text):
            return match[0]
    return None


def validate(draft: Feedback, lines: list[Line]) -> Feedback:
    """Drop invented quotes, including any hidden inside the prose."""
    backup = asdict(from_signals(lines))
    checked = {}
    for area in AREAS:
        given: AreaFeedback = getattr(draft, area)
        checked[area] = AreaFeedback(
            strength=_honest(given.strength, lines) or backup[area]["strength"],
            improvement=_honest(given.improvement, lines) or backup[area]["improvement"],
            quote=find_quote(given.quote, lines),
        )
    return Feedback(**checked)


def _honest(text: str, lines: list[Line]) -> str | None:
    text = " ".join(text.split())
    quotes = [double or single for double, single in _QUOTED.findall(text)]
    return text if all(find_quote(quote, lines) for quote in quotes) else None


# For each area: signals worth praising, then signals worth working on, most
# important first, each with its wording.
_PRAISE = {
    "communication": (
        (Signal.LISTENS, "You listened and responded to what Margaret told you."),
        (Signal.EXPLAINS, "You explained what you were offering in plain words."),
        (Signal.REASSURES, "You reassured Margaret when she was unsure."),
    ),
    "consent": (
        (Signal.RESPECTS_REFUSAL, "You respected Margaret's right to say no."),
        (Signal.ASKS_PERMISSION, "You asked permission before going ahead."),
        (Signal.OFFERS_CHOICE, "You gave Margaret a real choice."),
    ),
    "dignity": (
        (Signal.REASSURES, "You took Margaret's worries seriously."),
        (Signal.LISTENS, "You treated Margaret as someone worth listening to."),
        (Signal.OFFERS_CHOICE, "You left Margaret in charge of her own routine."),
    ),
}
_WORK_ON = {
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
_DEFAULTS = {
    "communication": (
        "You stayed in the conversation and kept talking with Margaret.",
        "Try reflecting back what she says so she knows you heard her.",
    ),
    "consent": (
        "You had the chance to practise a conversation where consent matters.",
        "Try offering options, such as a basin wash or coming back later.",
    ),
    "dignity": (
        "You took time to practise a sensitive, personal conversation.",
        "Try asking about her own routine and what makes her comfortable.",
    ),
}


def from_signals(lines: list[Line]) -> Feedback:
    """Feedback built only from what the classifier observed, turn by turn.

    Used in mock mode, and as a fallback so a provider outage at the end of a
    session never costs the student their feedback.
    """
    said = student_lines(lines)

    def pick(options) -> tuple[str, str] | None:
        for signal, wording in options:
            for line in reversed(said):
                if line.assessment and signal in line.assessment.signals:
                    return wording, line.text
        return None

    areas = {}
    for area in AREAS:
        praise, work_on = pick(_PRAISE[area]), pick(_WORK_ON[area])
        evidence = praise or work_on
        areas[area] = AreaFeedback(
            strength=praise[0] if praise else _DEFAULTS[area][0],
            improvement=work_on[0] if work_on else _DEFAULTS[area][1],
            quote=evidence[1] if evidence else None,
        )
    return Feedback(**areas)
