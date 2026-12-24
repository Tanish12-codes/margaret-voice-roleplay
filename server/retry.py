"""The "Try that moment again" feature: one more go at the turn that cost the most trust.

The approach is judged, by the change in trust and the signals that were credited.
Whether Margaret agreed to wash plays no part.
"""

from server.models import Attempt, KeyMoment, Signal
from server.rules import SIGNAL_WEIGHT, credited

_KIND = {
    Signal.RESPECTS_REFUSAL: "respected her right to say no",
    Signal.OFFERS_CHOICE: "gave her a real choice",
    Signal.LISTENS: "listened to her",
    Signal.ASKS_PERMISSION: "asked her first",
    Signal.PROTECTS_PRIVACY: "looked after her privacy",
    Signal.EASES_COLD: "helped with the cold",
    Signal.EASES_SLIPPING: "helped with her worry about slipping",
    Signal.REASSURES: "reassured her",
    Signal.EXPLAINS: "explained what you meant",
}
_PRESSING = {
    Signal.THREATENS: "your words held a threat",
    Signal.DECEIVES: "your words were not quite honest",
    Signal.IGNORES_REFUSAL: "your words passed over her no",
    Signal.BELITTLES: "your words talked down to her",
    Signal.ORDERS: "your words gave her an order",
    Signal.RUSHES: "your words hurried her",
}
_LEFT_OUT = {
    Signal.THREATENS: "left out the threat",
    Signal.DECEIVES: "left out the pretence",
    Signal.IGNORES_REFUSAL: "did not pass over her no",
    Signal.BELITTLES: "did not talk down to her",
    Signal.ORDERS: "left out the order",
    Signal.RUSHES: "did not hurry her",
}


def worst(so_far: KeyMoment | None, latest: KeyMoment) -> KeyMoment | None:
    """The turn where trust fell most. The first one, if two are equal."""
    if latest.attempt.change >= 0:
        return so_far
    if so_far and so_far.attempt.change <= latest.attempt.change:
        return so_far
    return latest


def is_better(first: Attempt, second: Attempt) -> bool:
    return second.change > first.change


def note(first: Attempt, second: Attempt) -> str:
    """One sentence about the second attempt, from credited signals only."""
    seen, before = credited(second.assessment), credited(first.assessment)
    kind = next((words for signal, words in _KIND.items() if signal in seen), None)
    pressing = next((words for signal, words in _PRESSING.items() if signal in seen), None)
    if not is_better(first, second):
        reason = f", as {pressing}" if pressing else ""
        # The kindness is about trying. It must never sound as if a threat is all right.
        return (
            "Not every try goes better, and that's all right:"
            f" this one was no easier for Margaret{reason}."
        )
    if pressing:
        start = f"This time you {kind}" if kind else "This time she lost less trust"
        return f"{start}, though {pressing}."
    left_out = [
        words for signal, words in _LEFT_OUT.items() if signal in before and signal not in seen
    ]
    parts = [words for words in (kind, *left_out[:1]) if words]
    return f"This time you {' and '.join(parts)}." if parts else "This time trust held up better."


assert set(_KIND) == {s for s in Signal if SIGNAL_WEIGHT[s] > 0}
assert set(_PRESSING) == set(_LEFT_OUT) == set(Signal) - set(_KIND)
