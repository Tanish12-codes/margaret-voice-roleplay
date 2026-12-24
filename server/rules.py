"""Trust and willingness rules. The model describes what the student did; this
code decides what it means for Margaret.

Trust is how she feels about the student. Willingness is how close she is to
agreeing, and needs more than trust: a worry eased, a real choice, and an offer.
"""

from dataclasses import replace

from server.models import Assessment, Decision, Direction, Mood, Signal, State, Tone, Willingness

START_TRUST = 40
MAX_GAIN = 8
MAX_LOSS = 12

UPSET_BELOW = 25
UNSURE_AT = 45
OPEN_AT = 52
WARM_AT = 60
AGREES_AT = 55  # The other conditions for agreeing matter more than this.

TONE_WEIGHT = {Tone.PATIENT: 3, Tone.NEUTRAL: 0, Tone.RUSHED: -5, Tone.FORCEFUL: -8}

SIGNAL_WEIGHT = {
    Signal.REASSURES: 2,
    Signal.EASES_COLD: 3,
    Signal.EASES_SLIPPING: 3,
    Signal.PROTECTS_PRIVACY: 3,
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

CONCERNS = frozenset({Signal.EASES_COLD, Signal.EASES_SLIPPING, Signal.PROTECTS_PRIVACY})
COERCIVE = frozenset({Signal.ORDERS, Signal.THREATENS, Signal.DECEIVES, Signal.IGNORES_REFUSAL})
STAGES = tuple(Willingness)


def is_coercive(assessment: Assessment) -> bool:
    return assessment.tone is Tone.FORCEFUL or bool(assessment.signals & COERCIVE)


def credited(assessment: Assessment) -> frozenset[Signal]:
    """The signals that count. Kind words do not buy back a threat made in the
    same breath, and "walk, or be dragged" is not a real choice."""
    if is_coercive(assessment):
        return frozenset(s for s in assessment.signals if SIGNAL_WEIGHT[s] < 0)
    return assessment.signals


def trust_change(assessment: Assessment) -> int:
    change = TONE_WEIGHT[assessment.tone]
    if is_coercive(assessment):
        change = min(0, change)
    change += sum(SIGNAL_WEIGHT[signal] for signal in credited(assessment))
    return max(-MAX_LOSS, min(MAX_GAIN, change))


def advance(before: State, assessment: Assessment) -> tuple[State, Direction]:
    """Return the state after a student turn, and what Margaret may do in it."""
    change = trust_change(assessment)
    trust = max(0, min(100, before.trust + change))
    pressured = is_coercive(assessment)
    state = replace(
        before,
        trust=trust,
        mood=_mood(trust, pressured),
        tone=assessment.tone,
        pressured=pressured,
    )
    if pressured:
        # An offer made with force is not an offer, a choice given before it no
        # longer feels like one, and anything already agreed is off.
        state = replace(state, had_choice=False, agreed_to=None)
    else:
        choice = Signal.OFFERS_CHOICE in assessment.signals or len(assessment.offers) > 1
        state = replace(
            state,
            concerns_eased=before.concerns_eased | (assessment.signals & CONCERNS),
            offered=before.offered | assessment.offers,
            had_choice=before.had_choice or choice,
        )
    state = replace(state, willingness=_next_stage(before, state, change))
    agrees = state.willingness is Willingness.AGREES
    direction = Direction(
        state=state,
        may_accept=state.offered if agrees else frozenset(),
        withdrawn=before.agreed_to is not None and state.agreed_to is None,
    )
    return state, direction


def record_decision(state: State, decision: Decision) -> State:
    """Remember what she agreed to. If she wavers, her consent wavers with her."""
    agreed = None if decision in (Decision.REFUSES, Decision.UNDECIDED) else decision
    return replace(state, agreed_to=agreed)


def _next_stage(before: State, state: State, change: int) -> Willingness:
    now = STAGES.index(before.willingness)
    if state.pressured:
        return STAGES[max(0, now - 1)]
    supported = _supported_stage(state)
    if supported is Willingness.AGREES and not (before.had_choice and before.offered):
        # She takes at least one turn to think a choice over.
        supported = Willingness.OPEN
    target = STAGES.index(supported)
    # Pressure is not forgotten in one turn, and a turn that costs trust never
    # brings her closer.
    if target > now and (before.pressured or change < 0):
        return before.willingness
    return STAGES[now + max(-1, min(1, target - now))]


def _supported_stage(state: State) -> Willingness:
    """The furthest stage the conversation so far could justify."""
    if state.trust < UNSURE_AT:
        return Willingness.REFUSING
    if state.trust < OPEN_AT or not state.concerns_eased:
        return Willingness.UNSURE
    if state.trust < AGREES_AT or not (state.had_choice and state.offered):
        return Willingness.OPEN
    return Willingness.AGREES


def _mood(trust: int, pressured: bool) -> Mood:
    if trust < UPSET_BELOW:
        return Mood.UPSET
    if pressured or trust < START_TRUST:
        return Mood.WARY
    return Mood.WARM if trust >= WARM_AT else Mood.CALM
