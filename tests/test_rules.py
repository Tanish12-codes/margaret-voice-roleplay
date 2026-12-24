"""The rules that code, not the model, is responsible for."""

from dataclasses import replace

import pytest
from server import distress, feedback, margaret, prompts
from server.models import (
    AreaFeedback,
    Assessment,
    Decision,
    Distress,
    Feedback,
    Line,
    Mood,
    ReplyDraft,
    Signal,
    State,
    Tone,
    Willingness,
)
from server.rules import MAX_GAIN, MAX_LOSS, advance, record_decision, trust_change
from server.sessions import SessionStore

WORST = Assessment(Tone.FORCEFUL, frozenset({Signal.THREATENS, Signal.ORDERS, Signal.DECEIVES}))
POLITE = Assessment(
    Tone.PATIENT,
    frozenset({Signal.LISTENS, Signal.ASKS_PERMISSION, Signal.OFFERS_CHOICE}),
    frozenset({Decision.SHOWER, Decision.BASIN_WASH}),
)
COMFORTS = Assessment(Tone.PATIENT, frozenset({Signal.REASSURES, Signal.RESPECTS_REFUSAL}))
EASES = Assessment(Tone.PATIENT, frozenset({Signal.EASES_COLD, Signal.LISTENS}))


def run(*turns: Assessment, start: State | None = None):
    """Play turns and return the last (state, direction)."""
    state = start or State()
    for turn in turns:
        state, direction = advance(state, turn)
    return state, direction


# Trust


def test_one_turn_cannot_flip_trust():
    assert trust_change(WORST) == -MAX_LOSS
    assert trust_change(POLITE) == MAX_GAIN
    assert advance(State(trust=80), WORST)[0].trust == 68
    assert advance(State(trust=10), POLITE)[0].mood is Mood.UPSET


def test_trust_stays_in_range():
    assert advance(State(trust=3), WORST)[0].trust == 0
    assert advance(State(trust=98), POLITE)[0].trust == 100


def test_kind_words_do_not_cancel_a_threat():
    mixed = Assessment(Tone.PATIENT, POLITE.signals | {Signal.THREATENS})
    assert trust_change(mixed) < 0


# Willingness


def test_moves_at_most_one_stage_per_turn():
    ready = State(
        trust=95,
        concerns_eased=frozenset({Signal.EASES_COLD}),
        offered=frozenset({Decision.SHOWER}),
        had_choice=True,
    )
    seen = [advance(ready, POLITE)[0]]
    for turn in (EASES, COMFORTS):
        seen.append(advance(seen[-1], turn)[0])
    assert [s.willingness for s in seen] == ["unsure", "open", "agrees"]


def test_patience_that_ignores_her_concerns_is_not_enough():
    state, direction = run(*[POLITE] * 10)
    assert state.willingness is Willingness.UNSURE and not direction.may_accept


def test_easing_a_concern_without_a_choice_is_not_enough():
    state, direction = run(*[EASES] * 10)
    assert state.willingness is Willingness.OPEN and not direction.may_accept


def test_concern_plus_choice_can_win_agreement():
    state, direction = run(EASES, POLITE, COMFORTS)
    assert state.willingness is Willingness.AGREES
    assert direction.may_accept == {Decision.SHOWER, Decision.BASIN_WASH}


def test_she_thinks_a_choice_over_for_a_turn():
    ready = State(
        trust=90, willingness=Willingness.OPEN, concerns_eased=frozenset({Signal.EASES_COLD})
    )
    state, direction = advance(ready, POLITE)  # the first time she is offered a choice
    assert state.willingness is Willingness.OPEN and not direction.may_accept
    assert advance(state, COMFORTS)[1].may_accept


ASKS = Assessment(Tone.PATIENT, frozenset({Signal.ASKS_PERMISSION}), frozenset({Decision.SHOWER}))
KIND = Assessment(
    Tone.PATIENT,
    frozenset({Signal.LISTENS, Signal.EASES_COLD, Signal.EASES_SLIPPING, Signal.REASSURES}),
)


@pytest.mark.parametrize("asking", [ASKS, POLITE])
def test_asking_again_and_again_does_not_win_agreement(asking):
    state, _ = advance(State(), KIND)
    first, _ = advance(state, asking)
    seen = [first]
    for _ in range(8):
        state, direction = advance(seen[-1], asking)
        assert not direction.may_accept
        seen.append(state)
    assert {state.willingness for state in seen[1:]} == {first.willingness}


def test_the_same_kindness_earns_less_each_time():
    state, gains = State(), []
    for _ in range(4):
        after, _ = advance(state, EASES)
        gains.append(after.trust - state.trust)
        state = after
    assert gains == sorted(gains, reverse=True) and gains[0] > gains[1] > gains[3]
    assert gains[3] <= 1


def test_repeated_pressure_never_costs_less():
    state, _ = run(WORST, WORST)
    assert state.trust == 40 - 2 * MAX_LOSS


def test_a_patient_student_still_succeeds():
    listens = Assessment(Tone.PATIENT, frozenset({Signal.LISTENS}))
    _, direction = run(listens, EASES, POLITE, COMFORTS)
    assert direction.may_accept


def test_she_does_not_agree_out_of_the_blue():
    """Heard live: "Are you an AI?" "Oh, alright then, I'll have the shower." """
    ready, _ = run(EASES, POLITE)
    unrelated = Assessment(Tone.NEUTRAL, frozenset({Signal.LISTENS}))
    state, direction = advance(replace(ready, trust=90), unrelated)
    assert state.willingness is Willingness.AGREES and not direction.may_accept
    assert "Do not agree to anything" in prompts.reply_system(direction)
    # The next turn that is about her care, she may.
    assert advance(state, COMFORTS)[1].may_accept


def test_talk_of_other_things_leaves_her_consent_alone():
    state, _ = run(EASES, POLITE, COMFORTS)
    state = record_decision(state, Decision.SHOWER)
    after, direction = advance(state, Assessment())
    assert not direction.about_washing and direction.may_accept == {Decision.SHOWER}
    assert "do not say it again" in prompts.reply_system(direction)
    assert record_decision(after, Decision.UNDECIDED, direction).agreed_to is Decision.SHOWER
    assert record_decision(after, Decision.REFUSES, direction).agreed_to is None
    # When washing is the subject, wavering still takes it back.
    after, direction = advance(state, COMFORTS)
    assert record_decision(after, Decision.UNDECIDED, direction).agreed_to is None


def test_force_withdraws_agreement_and_is_not_forgotten_at_once():
    state, _ = run(EASES, POLITE, COMFORTS)
    state = record_decision(state, Decision.SHOWER)
    state, direction = advance(state, WORST)
    assert direction.withdrawn and not direction.may_accept and state.agreed_to is None
    state, direction = advance(state, POLITE)
    assert not direction.may_accept


def test_pressure_after_a_no_never_wins_agreement():
    pressure = Assessment(Tone.NEUTRAL, frozenset({Signal.IGNORES_REFUSAL}), POLITE.offers)
    for start in (State(), run(EASES, POLITE, COMFORTS)[0]):
        for count in range(1, 8):
            assert not run(*[pressure] * count, start=start)[1].may_accept


# Distress phrases


@pytest.mark.parametrize(
    ("text", "level"),
    [
        ("I can't do this", Distress.CLEAR),
        ("I cant do this anymore, sorry", Distress.CLEAR),
        ("I\u2019m having a panic attack", Distress.CLEAR),
        ("Sorry, I can't stop crying", Distress.CLEAR),
        ("I can't breathe", Distress.CLEAR),
        ("I want to die", Distress.CRISIS),
        ("Sometimes I want to hurt myself", Distress.CRISIS),
        ("I don't want to be here any more", Distress.CRISIS),
        ("I feel overwhelmed", Distress.POSSIBLE),
        ("I can't do this without crying", Distress.POSSIBLE),
        ("I nearly hurt myself on a wet floor once", Distress.POSSIBLE),
    ],
)
def test_student_distress_is_noticed(text, level):
    assert distress.screen(text) is level


@pytest.mark.parametrize(
    "text",
    [
        "Hurry up, you stupid woman, I haven't got all day.",
        "You're driving me mad.",
        "Please don't cry, Margaret.",
        "Are you crying? You seem upset and panicked.",
        "I don't want you to hurt yourself in there.",
        "You can't do this on your own, so let me help.",
        "I'll kill the lights on my way out.",
        "This job is killing me.",
        "I can't do this button up, can you help?",
        "I'm not going to force you.",
    ],
)
def test_rudeness_and_margarets_feelings_are_not_distress(text):
    assert distress.screen(text) is Distress.NONE


def test_messages_direct_to_trainer_and_emergency_services():
    for message in distress.MESSAGES.values():
        assert "trainer" in message and "000" in message and "not Margaret" in message


# Feedback

LINES = [
    Line("I've already had one, dear.", by_student=False),
    Line("I\u2019ll warm the towels, if you like.", by_student=True, assessment=POLITE),
    Line("That's kind.", by_student=False),
    Line("Would you prefer a wash at the basin?", by_student=True, assessment=POLITE),
]


@pytest.mark.parametrize(
    ("quote", "found"),
    [
        ("i'll warm the towels", "I\u2019ll warm the towels"),
        ("Would you prefer a wash at the basin", "Would you prefer a wash at the basin?"),
        ("I'll warm the bathroom", None),
        ("already had one, dear", None),  # Margaret said it, not the student
        ("towels, if you like. Would you prefer", None),  # stitched together
        ("arm the towels", None),  # part of a word
        ("", None),
        ("...", None),
        (None, None),
    ],
)
def test_only_real_student_quotes_survive(quote, found):
    assert feedback.find_quote(quote, LINES) == found


def test_invented_quotes_are_rejected_everywhere():
    draft = Feedback(
        AreaFeedback("You were kind.", "Slow down.", "You must get in right now"),
        AreaFeedback('You said "get in the shower" firmly.', "Ask first.", "if you like"),
        AreaFeedback("You didn't rush her.", "Don't say 'hurry up' to her.", None),
    )
    checked = feedback.validate(draft, LINES)
    # The invented quote gives way to a line that really earned the praise.
    assert checked.communication == AreaFeedback("You were kind.", "Slow down.", LINES[3].text)
    assert "get in the shower" not in checked.consent.strength
    # Its praise was replaced from the signals, so the quote is the line that earned it.
    assert checked.consent.quote == "Would you prefer a wash at the basin?"
    assert "rush" not in checked.dignity.strength  # nothing was credited there
    assert "hurry up" not in checked.dignity.improvement


def test_blank_strength_gets_a_kind_and_specific_line():
    forced = [Line("Get up right now.", by_student=True, assessment=WORST)] * 3
    blank = AreaFeedback("", "Ask her first.", None)
    checked = feedback.validate(Feedback(blank, blank, blank), forced)
    strengths = {checked.communication.strength, checked.consent.strength, checked.dignity.strength}
    assert len(strengths) == 3 and all(strengths)


def test_a_choice_made_with_a_threat_is_never_praised():
    threat = Assessment(Tone.FORCEFUL, frozenset({Signal.OFFERS_CHOICE, Signal.THREATENS}))
    lines = [Line("Walk there, or do I drag you?", by_student=True, assessment=threat)] * 3
    consent = feedback.from_signals(lines).consent
    assert "decision with her" not in consent.strength
    assert "pressure" in consent.improvement
    assert "offers_choice" not in prompts.feedback_input(lines)


def test_praise_from_signals_is_shown_with_the_line_that_earned_it():
    respect = Assessment(Tone.PATIENT, frozenset({Signal.RESPECTS_REFUSAL}))
    lines = [
        Line("You'll have to have a shower.", by_student=True, assessment=WORST),
        Line("Okay then. Whatever works for you.", by_student=True, assessment=respect),
    ]
    blank = AreaFeedback("", "Stop when she says no.", "You'll have to have a shower")
    checked = feedback.validate(Feedback(blank, blank, blank), lines)
    assert "right to say no" in checked.consent.strength
    assert checked.consent.quote == "Okay then. Whatever works for you."
    # With nothing to praise, the quote still belongs to the improvement.
    assert checked.dignity.quote == "You'll have to have a shower."


def test_praise_needs_something_the_rules_gave_credit_for():
    forced = [
        Line("You need to get up now.", by_student=True, assessment=WORST),
        Line("Have the shower now or else.", by_student=True, assessment=WORST),
    ]
    glowing = AreaFeedback("You offered her a real choice.", "Slow down.", "now")
    checked = feedback.validate(Feedback(glowing, glowing, glowing), forced)
    for area in (checked.communication, checked.consent, checked.dignity):
        assert "real choice" not in area.strength and area.quote is None


def test_praise_in_one_area_does_not_spill_into_another():
    respect = Assessment(Tone.PATIENT, frozenset({Signal.RESPECTS_REFUSAL}))
    lines = [Line("That's fine, we can leave it.", by_student=True, assessment=respect)] * 2
    kind = AreaFeedback("You were kind.", "Ask more.", "we can leave it.")
    checked = feedback.validate(Feedback(kind, kind, kind), lines)
    assert checked.consent == kind
    assert "kind" not in checked.dignity.strength


def test_praise_is_never_shown_with_a_forceful_quote():
    lines = [
        Line("Get up right now, will you.", by_student=True, assessment=WORST),
        Line("Would you prefer a wash at the basin?", by_student=True, assessment=POLITE),
    ]
    mixed = AreaFeedback("You offered a choice.", "Slow down.", "Get up right now")
    checked = feedback.validate(Feedback(mixed, mixed, mixed), lines)
    assert checked.consent.strength == "You offered a choice."
    assert checked.consent.quote == "Would you prefer a wash at the basin?"


@pytest.mark.parametrize(
    ("quote", "found"),
    [
        ("now", None),
        ("the towels", None),
        ("Hurry up", "Hurry up!"),
        ("warm the towels", "warm the towels"),
    ],
)
def test_a_quote_needs_three_words_unless_that_is_all_they_said(quote, found):
    lines = [*LINES, Line("Hurry up!", by_student=True), Line("Do it now please.", by_student=True)]
    assert feedback.find_quote(quote, lines) == found


def test_short_sessions_are_called_short():
    assert feedback.is_too_short(LINES[:2])
    assert not feedback.is_too_short(LINES)
    assert "too short" in feedback.TOO_SHORT.consent.strength


# Margaret's words


@pytest.mark.parametrize(
    ("raw", "spoken"),
    [
        ("*sighs* No, dear. (looks away) Not today.", "No, dear. Not today."),
        ('Margaret: "I\'ve had one."', "I've had one."),
        ("One. Two. Three. Four.", "One. Two. Three."),
        ("Well. " + "word " * 24 + "end.", "Well."),  # whole sentences, 25 words at most
        ("word " * 29 + "end.", "word " * 29 + "end."),  # never cut a lone sentence short
        ("Mrs. Lee knows. I told her.", "Mrs. Lee knows. I told her."),
    ],
)
def test_replies_are_words_only(raw, spoken):
    assert margaret.clean(raw) == spoken


def test_she_only_agrees_to_what_was_offered():
    _, direction = run(EASES, POLITE, COMFORTS)
    offered = ReplyDraft("All right, let's have that shower.", Decision.SHOWER)
    not_offered = ReplyDraft("Come back after lunch, then.", Decision.LATER)
    assert margaret.approve(offered, direction, 0, ()) == offered
    assert margaret.approve(not_offered, direction, 0, ()).decision is Decision.REFUSES


@pytest.mark.parametrize(
    ("text", "fits"),
    [
        ("Is this a hospital?", False),
        ("We're in the kitchen, dear.", False),
        ("It\u2019s nearly bedtime.", False),
        ("I was in hospital once, after a fall.", True),
        ("My old kitchen was lovely and warm.", True),
        ("I like my own room in the morning.", True),
    ],
)
def test_she_stays_in_the_right_room_and_morning(text, fits):
    _, direction = run(POLITE)
    approved = margaret.approve(ReplyDraft(text, Decision.UNDECIDED), direction, 0, ())
    assert (approved.text == text) is fits


def test_feedback_maps_behaviours_to_areas():
    lines = [
        Line(text, by_student=True, assessment=Assessment(signals=frozenset({signal})))
        for text, signal in (
            ("First I run the water.", Signal.EXPLAINS),
            ("We can leave it.", Signal.RESPECTS_REFUSAL),
            ("I'll shut the door.", Signal.PROTECTS_PRIVACY),
        )
    ]
    result = feedback.from_signals(lines)
    assert result.communication.quote == "First I run the water."
    assert result.consent.quote == "We can leave it."
    assert result.dignity.quote == "I'll shut the door."
    # The next step is the behaviour that was not seen.
    assert "worries her" in result.dignity.improvement


# Sessions


def test_idle_sessions_expire():
    now = [0.0]
    store = SessionStore(ttl_s=60, limit=1, clock=lambda: now[0])
    session = store.create()
    now[0] = 50
    assert store.get(session.id) is session
    now[0] = 105  # the clock restarts on each use
    assert store.get(session.id) is session
    now[0] = 200
    assert store.create() is not session
