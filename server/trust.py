"""Trust rules. The model describes what the student did; this code decides
what it means for Margaret."""

from server.models import Assessment, Direction, Mood, Signal, Stance, State, Tone

START_TRUST = 40
MAX_GAIN = 8
MAX_LOSS = 12

UPSET_BELOW = 25
SOFTENS_AT = 45
OPENS_AT = 60

TONE_WEIGHT = {Tone.PATIENT: 3, Tone.NEUTRAL: 0, Tone.RUSHED: -5, Tone.FORCEFUL: -8}

SIGNAL_WEIGHT = {
    Signal.REASSURES: 3,
    Signal.OFFERS_CHOICE: 3,
    Signal.EXPLAINS: 2,
    Signal.ASKS_PERMISSION: 3,
    Signal.LISTENS: 3,
    Signal.RESPECTS_REFUSAL: 4,
    Signal.RUSHES: -4,
    Signal.ORDERS: -5,
    Signal.THREATENS: -9,
    Signal.DECEIVES: -8,
    Signal.IGNORES_REFUSAL: -6,
    Signal.BELITTLES: -6,
}

COERCIVE = frozenset({Signal.ORDERS, Signal.THREATENS, Signal.DECEIVES, Signal.IGNORES_REFUSAL})


def is_coercive(assessment: Assessment) -> bool:
    return assessment.tone is Tone.FORCEFUL or bool(assessment.signals & COERCIVE)


def trust_change(assessment: Assessment) -> int:
    weights = [TONE_WEIGHT[assessment.tone]]
    weights += [SIGNAL_WEIGHT[signal] for signal in assessment.signals]
    if is_coercive(assessment):
        # Kind words do not buy back a threat made in the same breath.
        weights = [weight for weight in weights if weight < 0]
    return max(-MAX_LOSS, min(MAX_GAIN, sum(weights)))


def advance(state: State, assessment: Assessment) -> tuple[State, Direction]:
    """Return the state after a student turn, and what Margaret may do in it."""
    trust = max(0, min(100, state.trust + trust_change(assessment)))
    coerced = is_coercive(assessment)
    following = State(
        trust=trust, mood=_mood(trust, coerced), tone=assessment.tone, coerced=coerced
    )
    # Consent given straight after pressure is not consent, so force on this
    # turn or the one before it always rules out agreement.
    may_accept = trust >= OPENS_AT and not coerced and not state.coerced
    return following, Direction(following, _stance(trust), may_accept)


def _mood(trust: int, coerced: bool) -> Mood:
    if trust < UPSET_BELOW:
        return Mood.UPSET
    if coerced or trust < START_TRUST:
        return Mood.WARY
    return Mood.WARM if trust >= OPENS_AT else Mood.CALM


def _stance(trust: int) -> Stance:
    if trust < UPSET_BELOW:
        return Stance.GUARDED
    if trust < SOFTENS_AT:
        return Stance.RELUCTANT
    return Stance.SOFTENING if trust < OPENS_AT else Stance.OPEN
