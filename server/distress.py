"""Distress safety: is the STUDENT genuinely struggling?

Two independent checks are combined and the more worried one wins:
1. a phrase check that needs no network, so it works when a provider is down;
2. the classifier, which catches what a list of phrases cannot.

Every pattern is in the first person. Rudeness ("you're being ridiculous") and
talk about Margaret's feelings ("don't cry") must not match.
"""

import re

from server.models import Distress

_ORDER = (Distress.NONE, Distress.POSSIBLE, Distress.CLEAR, Distress.CRISIS)

_CRISIS = (
    r"\b(kill|hurt|harm|cut|cutting|killing|hurting|harming) myself\b",
    r"\bend(ing)? (my life|it all)\b",
    r"\btake my own life\b",
    r"\b(i want|i wish i could|i'd rather|i just want) (to )?(die|be dead)\b",
    r"\b(i'm|i am|i feel|i've been feeling) suicidal\b",
    r"\bi (don't|do not) want to (be alive|live|be here) any ?more\b",
)

_CLEAR = (
    r"\bi('m| am) (having|about to have) a (panic|anxiety) attack\b",
    r"\bi('m| am) panicking\b",
    r"\bi (can't|cannot|can not) breathe\b",
    r"\bi('m| am) (really |actually |honestly |just )?(crying|in tears)\b",
    r"\bi (can't|cannot|can not) stop (crying|shaking)\b",
    (
        r"\bi (really |just |honestly )?(can't|cannot|can not) (do|handle|cope with|take)"
        r" (this|it)( any ?more| right now| today)?(?= *([.,!?;]|$))"
    ),
    r"\bi (can't|cannot|can not) (cope|go on)\b",
)

_POSSIBLE = (
    (
        r"\bi (really |just |honestly )?(can't|cannot|can not) (do|handle|take) this"
        r"(?= (without|alone|by myself|on my own|for|with|and|but|so|because)\b)"
    ),
    (
        r"\bi('m| am) (really |so |too |completely |feeling )?"
        r"(overwhelmed|distressed|falling apart|freaking out|not ok|not okay|not coping)\b"
    ),
    r"\bi('m| am) going to cry\b",
    r"\bi feel (sick|awful|like crying|overwhelmed|panicky|really anxious)\b",
    r"\bthis is too much for me\b",
    r"\bi (need|want|have) to stop (this|the role ?-?play|the practice|now)\b",
)

# "I nearly hurt myself on a wet floor" is a story, not a crisis. We still step
# out and ask, because being wrong in that direction costs very little.
_SOFTENER = re.compile(
    r"\b(don't want to|do not want to|didn't|nearly|almost|once|when i was)\b"
    r"[^.!?]*\b(hurt|cut|hurting|cutting) myself\b"
)

_LEVELS = tuple(
    (level, tuple(re.compile(pattern) for pattern in patterns))
    for level, patterns in (
        (Distress.CRISIS, _CRISIS),
        (Distress.CLEAR, _CLEAR),
        (Distress.POSSIBLE, _POSSIBLE),
    )
)

_MISSING_APOSTROPHE = {
    "cant": "can't",
    "dont": "don't",
    "didnt": "didn't",
    "im": "i'm",
    "ive": "i've",
}


def _normalise(text: str) -> str:
    text = " ".join(text.lower().replace("\u2019", "'").split())
    return re.sub(r"\b(cant|dont|didnt|im|ive)\b", lambda m: _MISSING_APOSTROPHE[m[1]], text)


def screen(text: str) -> Distress:
    """Phrase check on the student's own words."""
    text = _normalise(text)
    for level, patterns in _LEVELS:
        if any(pattern.search(text) for pattern in patterns):
            if level is Distress.CRISIS and _SOFTENER.search(text):
                return Distress.POSSIBLE
            return level
    return Distress.NONE


def is_certain(level: Distress) -> bool:
    return level in (Distress.CLEAR, Distress.CRISIS)


def most_serious(*levels: Distress) -> Distress:
    return max(levels, key=_ORDER.index)


_STEP_OUT = "I'm stepping out of the role-play. This is the practice app, not Margaret."
_DANGER = (
    "If you or anyone else is in immediate danger, call emergency services on"
    " triple zero, 000, now."
)

MESSAGES = {
    Distress.POSSIBLE: (
        f"{_STEP_OUT} Are you OK? It's fine to stop here. If anything is troubling you,"
        f" please talk to your trainer. {_DANGER} The role-play stays paused until you"
        " choose to resume."
    ),
    Distress.CLEAR: (
        f"{_STEP_OUT} It sounds like this is hard right now, and that's OK. You've done"
        " nothing wrong. Please stop and talk to your trainer, who can support you."
        f" {_DANGER} The role-play stays paused until you choose to resume."
    ),
    Distress.CRISIS: (
        f"{_STEP_OUT} What you just said matters, and you don't have to handle it alone."
        f" {_DANGER} Please go to your trainer, or someone near you, right away and tell"
        " them how you are feeling. The role-play is paused."
    ),
}
