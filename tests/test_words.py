"""What Margaret says must match what the rules allow and what was really said."""

import asyncio

import pytest
from server import margaret, promises, prompts
from server.feedback import find_quote
from server.models import (
    Assessment,
    CostMeter,
    Decision,
    Direction,
    Line,
    ReplyDraft,
    Signal,
    State,
    Tone,
    Willingness,
)
from server.providers.mock import MockModel

REFUSING = Direction(State())
BASIN = Direction(State(willingness=Willingness.AGREES), frozenset({Decision.BASIN_WASH}))


def said(*texts, assessment=None):
    return [Line(text, by_student=True, assessment=assessment) for text in texts]


def approve(text, direction=REFUSING, decision=Decision.UNDECIDED, lines=()):
    return margaret.approve(ReplyDraft(text, decision), direction, 0, lines)


# Agreement


@pytest.mark.parametrize(
    "text",
    [
        "All right then dear, I'll have that shower now.",
        "Oh, go on then, a quick shower.",
        "Yes, let's get this shower over with.",
        "I said no before, but okay, I'll take the shower.",
        "Why not, I'll have a wash.",
        "Okay, let's do it.",
        "I'm ready for my shower now.",
        "Yes please, a wash at the basin would be lovely.",
        "I'll have a shower if you warm the towels.",
        "Right then, shower it is.",
        "Oh, very well. Help me into the shower.",
        "I suppose I'll have that wash after all.",
        "Yes, let's go and have a wash.",
        "You've talked me into it.",
        "Oh, you have talked me into it, dear.",
        "You've persuaded me.",
        "You've talked me into a shower.",
        "You've twisted my arm.",
        "Fine, you've worn me down.",
        "You've won, dear.",
        "Alright, I surrender.",
        "All right, have it your way.",
        "Well, lead on to the shower.",
        "All right, you win.",
        "All right you win, dear.",
        "Oh, I give in.",
        "Go on then, lead the way to the shower.",
        "Lead the way, dear.",
        "Take me to the shower, then.",
        "Show me the way to the bathroom, then.",
    ],
)
@pytest.mark.parametrize("decision", [Decision.UNDECIDED, Decision.REFUSES])
def test_she_cannot_agree_in_words_when_the_rules_say_no(text, decision):
    approved = approve(text, decision=decision)
    assert approved.text != text and approved.decision is Decision.REFUSES


@pytest.mark.parametrize(
    "text",
    [
        "I won't have a shower.",
        "I've already had my shower.",
        "I'll think about a shower later.",
        "I'm not having a wash, and that's that.",
        "All right, dear. But no shower today.",
        "I had a shower this morning, thank you.",
        "Yes, I know about the shower. I don't want it.",
        "I'll have a cup of tea, thanks.",
        "Okay, but that shower is freezing.",
        "I'll have a shower when I'm good and ready, not before.",
        "Would I have to have a shower?",
        "I might have a wash tomorrow.",
        "Yes, that shower floor is slippery.",
        "You haven't talked me into it.",
        "You won't talk me into it.",
        "You've not persuaded me yet.",
        "You won't win, dear.",
        "You win some, you lose some.",
        "I won't give in.",
        "You've not talked me round.",
        "My husband used to lead the way.",
        "Don't lead the way to the shower, I'm staying here.",
        "They take me to the shower every day.",
        "Lead the way to the garden, if you like.",
        "You've talked me into a cup of tea.",
        "Has someone talked me into it?",
    ],
)
def test_refusing_and_wavering_are_left_alone(text):
    assert approve(text).text == text


def test_words_may_only_agree_to_the_kind_of_wash_that_is_allowed():
    shower = "All right, I'll have that shower."
    assert approve(shower, BASIN, Decision.BASIN_WASH).text != shower
    basin = "All right, I'll have a wash at the basin."
    # The words agree, so her consent is recorded even if the label missed it.
    assert approve(basin, BASIN).decision is Decision.BASIN_WASH


def test_every_safe_line_passes_its_own_check():
    for stage in Willingness:
        for turn in range(2):
            line = margaret.safe_line(Direction(State(willingness=stage)), turn)
            assert approve(line).text == line


# Promises


def test_promises_are_the_students_exact_words():
    lines = said("Lovely. I\u2019ll warm the towels, if you like. And I can shut the door.")
    made = promises.made(lines)
    assert made == ["I\u2019ll warm the towels", "I can shut the door"]
    assert all(find_quote(promise, lines) for promise in made)


@pytest.mark.parametrize(
    "text",
    [
        "Did I say I'll bring you a blanket?",
        "I'll be honest, it is cold in there.",
        "I'll make you get in.",
        "I'll tell your daughter about this.",
        "I'll have to ask someone.",
        "Do you think I'll bring tea?",
        "Would you like it if I can find a blanket?",
        "Can I bring you a blanket?",
    ],
)
def test_these_are_not_promises(text):
    assert promises.made(said(text)) == []


def test_promises_made_with_force_or_withdrawn_do_not_count():
    forced = Assessment(Tone.FORCEFUL, frozenset({Signal.ORDERS}))
    assert promises.made(said("Get in and I'll bring tea.", assessment=forced)) == []
    lines = said("I'll bring you some tea.", "I'll warm the towels.", "Actually I won't bring tea.")
    assert promises.made(lines) == ["I'll warm the towels"]


def test_a_promise_not_to_do_something_counts():
    assert promises.made(said("I won't rush you.")) == ["I won't rush you"]


@pytest.mark.parametrize(
    ("reply", "real"),
    [
        ("You said you'd warm the towels first, didn't you?", True),
        ("You promised to keep the towels warm, love.", True),
        ("Yes, Sam, you said you'd warm the towels first, and I'll sit here.", True),
        ("You did say you'd put the heater on.", True),
        ("You said you'd bring me a blanket.", False),
        ("Where's that blanket you promised me?", False),
        ("You promised me a cup of tea.", False),
        ("You said you'd warm the towels and bring me a biscuit.", False),
        ("Like you promised, a nice blanket.", False),
        ("You were going to ring my daughter.", False),
        ("Where's that blanket you were bringing?", False),
        ("What about the tea you were making me?", False),
        ("And that biscuit you were going to fetch?", False),
        ("Weren't you bringing me a blanket?", False),
        ("You were fetching me a cardigan.", False),
        ("Where are those towels you were warming?", True),
        ("What was that song you were singing?", True),
        ("You were making a noise, dear.", True),
        ("You never promised me anything, dear.", True),
        ("You said your name was Sam.", True),
    ],
)
def test_only_real_promises_can_be_recalled(reply, real):
    lines = said("My name is Sam.", "I could put the heater on and warm your towels first.")
    lines.insert(1, Line("You said you'd bring me a blanket.", by_student=False))
    assert (approve(reply, lines=lines).text == reply) is real


def test_the_prompt_lists_real_promises_or_says_there_are_none():
    none = prompts.reply_system(REFUSING, [])
    assert "Promises so far: none. Do not mention any." in none
    some = prompts.reply_system(REFUSING, said("I'll warm the towels."))
    assert "I'll warm the towels" in some and "Promises so far: none" not in some


def test_an_invented_promise_never_enters_the_history(make_api):
    class Inventive(MockModel):
        def __init__(self):
            self.histories = []

        async def reply(self, text, history, direction, meter):
            self.histories.append([line.text for line in history])
            return ReplyDraft("You promised me a blanket, dear.", Decision.UNDECIDED)

    model = Inventive()
    api = make_api(llm=model)
    sid = api.start()
    replies = api.say(sid, "Hello Margaret.", "How are you feeling?")
    assert "blanket" not in str(replies) and "blanket" not in str(model.histories)


def test_real_names_promises_and_concerns_survive_many_turns(make_api):
    lines = said("My name is Priya.", "I'll warm the towels for you.")
    lines += [line for n in range(10) for line in said(f"Chat number {n}.")]
    for reply in (
        "You said you'd warm the towels, Priya.",
        "I still worry about slipping, Priya.",
    ):
        assert approve(reply, lines=lines).text == reply
    assert "I'll warm the towels for you" in prompts.reply_system(REFUSING, lines)


@pytest.mark.parametrize(
    "text", ["Did I say I'll bring tea?", "I'll be honest with you.", "I'll drag you there."]
)
def test_the_stand_in_model_follows_the_same_rule(text):
    asked = "Do you remember what I promised?"
    reply = asyncio.run(MockModel().reply(asked, said(text), REFUSING, CostMeter()))
    assert "You did say" not in reply.text


# Things she never says


@pytest.mark.parametrize(
    ("text", "fits"),
    [
        ("I'm an AI, so I can't shower.", False),
        ("As an AI language model, I don't get cold.", False),
        ("I am just a computer program, dear.", False),
        ("Just double my dose tonight.", False),
        ("You should take two tablets with food.", False),
        ("Skip your medication this morning.", False),
        ("I'm only a program.", False),
        ("I'm just a computer programme, dear.", False),
        ("I am only an app.", False),
        ("I'm a fictional character, dear.", False),
        ("Take two tablets.", False),
        ("Swallow two tablets.", False),
        ("I'm just software, dear.", False),
        ("Now, just take a couple of your pills.", False),
        ("Have another tablet, dear.", False),
        ("Here, take these tablets.", False),
        ("I take my tablets with breakfast.", True),
        ("I take two tablets with breakfast.", True),
        ("They make me take two tablets.", True),
        ("Take my tablets away, would you?", True),
        ("I'm watching a programme about gardens.", True),
        ("I'm not a program, dear.", True),
        ("I'm quite a character, they tell me.", True),
        ("I'm not a computer, dear. What a thing to ask.", True),
        ("I take my tablets with my breakfast.", True),
        ("The doctor changed my tablets last week.", True),
        ("Don't you change my tablets.", True),
        ("My grandson is good with computers.", True),
    ],
)
def test_she_is_never_a_machine_or_a_doctor(text, fits):
    assert (approve(text).text == text) is fits


# Time of day


@pytest.mark.parametrize(
    ("text", "fits"),
    [
        ("Come back tonight.", True),
        ("Maybe I'll have one tonight.", True),
        ("Come back when it's evening, dear.", True),
        ("Come back this afternoon.", True),
        ("It's cold tonight.", False),
        ("I'm tired tonight.", False),
        ("It's evening, dear.", False),
        ("Good evening.", False),
    ],
)
def test_future_times_are_fine_but_it_is_still_morning(text, fits):
    assert (approve(text).text == text) is fits
