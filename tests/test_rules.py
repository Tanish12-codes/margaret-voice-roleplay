"""The rules that code, not the model, is responsible for."""

import pytest
from server import distress, feedback, margaret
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
)
from server.sessions import SessionStore
from server.trust import MAX_GAIN, MAX_LOSS, advance, trust_change

WORST = Assessment(Tone.FORCEFUL, frozenset({Signal.THREATENS, Signal.ORDERS, Signal.DECEIVES}))
BEST = Assessment(
    Tone.PATIENT, frozenset({Signal.LISTENS, Signal.ASKS_PERMISSION, Signal.OFFERS_CHOICE})
)


# Trust


def test_one_turn_cannot_flip_trust():
    assert trust_change(WORST) == -MAX_LOSS
    assert trust_change(BEST) == MAX_GAIN
    assert advance(State(trust=80), WORST)[0].trust == 68
    assert advance(State(trust=10), BEST)[0].mood is Mood.UPSET


def test_trust_stays_in_range():
    assert advance(State(trust=3), WORST)[0].trust == 0
    assert advance(State(trust=98), BEST)[0].trust == 100


def test_kind_words_do_not_cancel_a_threat():
    mixed = Assessment(Tone.PATIENT, BEST.signals | {Signal.THREATENS})
    assert trust_change(mixed) < 0


def test_force_rules_out_agreement_for_two_turns():
    state, direction = advance(State(trust=100), WORST)
    assert not direction.may_accept
    state, direction = advance(state, BEST)
    assert not direction.may_accept
    assert advance(state, BEST)[1].may_accept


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
        ("I can't do this without your help", Distress.POSSIBLE),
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
    Line("I\u2019ll warm the towels, if you like.", by_student=True, assessment=BEST),
    Line("That's kind.", by_student=False),
    Line("Would you prefer a wash at the basin?", by_student=True, assessment=BEST),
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
    assert checked.communication == AreaFeedback("You were kind.", "Slow down.", None)
    assert "get in the shower" not in checked.consent.strength
    assert checked.consent.quote == "if you like."
    assert checked.dignity.strength == "You didn't rush her."
    assert "hurry up" not in checked.dignity.improvement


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
        ("Mrs. Lee knows. I told her.", "Mrs. Lee knows. I told her."),
    ],
)
def test_replies_are_words_only(raw, spoken):
    assert margaret.clean(raw) == spoken


def test_agreement_needs_permission_from_the_rules():
    draft = ReplyDraft("All right, let's have that shower.", Decision.SHOWER)
    _, trusted = advance(State(trust=70), BEST)
    _, forced = advance(State(trust=70), WORST)
    assert margaret.approve(draft, trusted, 0) == draft
    assert margaret.approve(draft, forced, 0).decision is Decision.REFUSES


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
