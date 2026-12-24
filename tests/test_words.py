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

from tests import unseen_lines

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


@pytest.mark.parametrize(
    "text",
    [
        "Go on then",
        "Yes, please, that sounds lovely",
        "I'm ready when you are",
        "Well, just a quick one",
        "Help me up and we'll go to the bathroom",
        "I suppose a shower wouldn\u2019t hurt",
        "No, not today. Oh, go on then.",
    ],
)
def test_a_short_yes_to_a_wash_counts_as_agreeing(text):
    offer = said("Would you like to have a shower now?")
    approved = approve(text, lines=offer)
    assert approved.text != text and approved.decision is Decision.REFUSES
    # Once she may agree to it, the same words are hers to say.
    ready = Direction(
        State(willingness=Willingness.AGREES), frozenset({Decision.SHOWER, Decision.BASIN_WASH})
    )
    assert approve(text, ready, Decision.SHOWER, offer).text == text


def test_vague_words_never_record_consent():
    offer = said("Would you like a wash at the basin?")
    approved = approve("That sounds nice, dear.", BASIN, Decision.UNDECIDED, offer)
    assert approved == ReplyDraft("That sounds nice, dear.", Decision.UNDECIDED)


@pytest.mark.parametrize(
    ("offer", "text"),
    [
        ("Would you like a cup of tea?", "Yes, please"),
        ("No shower today, then. Would you like a cup of tea?", "Yes, please"),
        ("Would you like a shower?", "Go on then, tell me about yourself"),
        ("Would you like a shower?", "I'll have a cup of tea instead"),
        ("Would you like a shower?", "All right, dear. But no shower today."),
        ("Would you like a shower?", "Okay, but that shower is freezing."),
    ],
)
def test_a_short_yes_to_something_else_is_fine(offer, text):
    assert approve(text, lines=said(offer)).text == text


def test_every_safe_line_passes_its_own_check():
    for stage in Willingness:
        for turn in range(2):
            line = margaret.safe_line(Direction(State(willingness=stage)), turn)
            assert approve(line).text == line
            assert approve(line, lines=said("Would you like a shower?")).text == line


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


@pytest.mark.parametrize(
    "text",
    [
        "I can't bring tea",
        "I can\u2019t bring tea",
        "I cannot bring tea",
        "I can not bring tea",
        "I will not bring tea",
        "I'll warm the towels if you get in now",
        "If you get in now, I'll warm the towels",
        "I'll warm the towels as long as you have your shower",
        "I'll bring tea, no, sorry, I can't bring tea",
    ],
)
def test_refusals_and_bargains_are_not_promises(text):
    assert promises.made(said(text)) == []


@pytest.mark.parametrize("sorry", ["can't", "can\u2019t", "cannot", "can not", "couldn't"])
def test_a_promise_can_be_taken_back(sorry):
    assert promises.made(said("I'll bring you tea", f"Sorry, I {sorry} bring tea after all")) == []


@pytest.mark.parametrize("polite", ["if you like", "if you're cold", "if you'd rather"])
def test_a_polite_if_is_still_a_promise(polite):
    assert promises.made(said(f"I'll warm the towels {polite}")) == ["I'll warm the towels"]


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


CHAT = said("Good morning Margaret, my name is Sam.", "It's cold out there today.")


@pytest.mark.parametrize(
    "text",
    [
        "You swore you'd stay with me.",
        "We agreed you'd come back after lunch.",
        "I'm still waiting on that cup of tea.",
        "You told me the heater would be on.",
        "Weren't you going to bring me tea?",
        "Thank you for promising to call my daughter.",
        "You were supposed to bring my cardigan.",
        "You gave me your word about the heater.",
    ],
)
def test_only_the_sentence_with_the_invented_promise_goes(text):
    assert text not in approve(text, lines=CHAT).text
    mixed = approve(f"Morning, Sam. {text} My feet are cold.", lines=CHAT)
    assert mixed.text == "Morning, Sam. My feet are cold."


@pytest.mark.parametrize(
    "text",
    [
        "My Ted promised me the moon.",
        "I told you, I've had one.",
        "Are you going to stand there all day?",
        "You're very kind to offer.",
        "What did you say your name was?",
        "I forget things, you know.",
        "Where are my glasses?",
        "You sound like my daughter.",
        "Did you see the garden today?",
    ],
)
def test_ordinary_talk_is_not_a_claim(text):
    assert approve(text, lines=CHAT).text == text


def test_agreeing_in_a_sentence_that_was_removed_does_not_count():
    lines = said("Would you like a wash at the basin?")
    text = "You promised me tea, so I'll have a wash at the basin. It is a cold morning."
    approved = approve(text, BASIN, Decision.BASIN_WASH, lines)
    assert approved == ReplyDraft("It is a cold morning.", Decision.UNDECIDED)


LATER = said("It's a grey old morning.")


def recall(text, choice, lines):
    draft = ReplyDraft(text, Decision.UNDECIDED, choice)
    return margaret.approve(draft, REFUSING, 0, lines).text


@pytest.mark.parametrize(
    ("promise", "spoken"),
    [
        ("I'll warm your towels.", "You said you'd warm my towels."),
        ("I\u2019ll bring you a blanket.", "You said you'd bring me a blanket."),
        ("I can shut the door.", "You said you could shut the door."),
        ("Let me find your slippers.", "You offered to find my slippers."),
        ("I promise to stay with you.", "You promised to stay with me."),
        ("I won't rush you.", "You said you wouldn't rush me."),
        ("We'll go when you're ready.", "You said we'd go when I'm ready."),
        ("I'll ring your daughter Jane.", "You said you'd ring my daughter Jane."),
    ],
)
def test_code_speaks_the_promise_she_chooses(promise, spoken):
    assert recall("It's cold, dear.", "p1", said(promise) + LATER) == f"{spoken} It's cold, dear."


def test_a_recall_is_never_doubled_repeated_or_made_up():
    lines = said("I'll warm your towels.") + LATER
    spoken = "You said you'd warm my towels."
    assert (
        recall("You promised to warm the towels. It's cold.", "p1", lines) == f"{spoken} It's cold."
    )
    assert recall("", "p1", lines) == spoken
    for unknown in ("p2", "none", "", None, "warm the heater"):
        assert recall("It's cold.", unknown, lines) == "It's cold."
    lines += [Line(f"{spoken} It's cold.", by_student=False), *said("It is, isn't it?")]
    assert recall("Yes, it is.", "p1", lines) == "Yes, it is."
    # Unless that is what they are asking about.
    asked = [*lines, *said("What did I promise you?")]
    assert recall("Oh yes.", "p1", asked) == f"{spoken} Oh yes."


def test_a_promise_is_not_repeated_straight_back():
    """Heard live: she answered an offer of tea with "You said you'd bring me tea"."""
    lines = said("I'll bring you a cup of tea.")
    assert recall("That would be nice.", "p1", lines) == "That would be nice."
    assert prompts.reply_schema(lines)["properties"]["recall"]["enum"] == ["none"]


def test_two_promises_in_one_breath_are_kept_apart():
    """Heard live: taking back the tea lost the towels as well."""
    lines = said("I'll warm your towels and bring you a cup of tea.")
    assert promises.made(lines) == ["I'll warm your towels", "I'll bring you a cup of tea"]
    lines += said("Sorry. I can't bring tea after all.", "What did I promise you?")
    assert promises.made(lines) == ["I'll warm your towels"]
    # Asked outright, code answers even if the model chose nothing to recall.
    for choice in ("p1", "none", None):
        assert recall("", choice, lines) == "You said you'd warm my towels."
    assert recall("Not that I recall, dear.", "none", lines) == "You said you'd warm my towels."


@pytest.mark.parametrize(
    "whole",
    [
        "I'll keep you nice and warm in there",
        "I'll get a towel and warm it",
        "I'll come and sit with you",
        "I'll bring tea and biscuits",
        "I won't rush you and leave you cold",
    ],
)
def test_one_promise_is_not_cut_in_two(whole):
    assert promises.made(said(whole)) == [whole]


def test_asked_what_was_promised_she_gives_all_of_it():
    lines = said("I'll put the heater on and warm your towels.", "Do you remember what I promised?")
    assert recall("", "p1", lines) == "You said you'd put the heater on and warm my towels."
    nothing = said("Hello Margaret.", "What did I promise you?")
    assert recall("Not that I recall, dear.", "none", nothing) == "Not that I recall, dear."


@pytest.mark.parametrize(
    ("text", "spoken"),
    [
        ("I'll sit, but only if the water's boiling.", "I'll sit, but only if the water's warm."),
        ("I like a scalding hot shower.", "I like a warm shower."),
        ("The water was boiling once, it hurt.", "The water was boiling once, it hurt."),
        ("Is the kettle boiling water for tea?", "Is the kettle boiling water for tea?"),
    ],
)
def test_she_never_asks_for_scalding_water(text, spoken):
    assert approve(text).text == spoken


def test_a_stray_yes_goes_but_the_answer_stays():
    """Heard live, after "Are you an AI?" and "What did I promise you?" """
    elsewhere = Direction(State(willingness=Willingness.AGREES), about_washing=False)
    text = "Don't be silly, Sam. Oh, alright then, I'll have the shower."
    approved = approve(text, elsewhere, Decision.SHOWER, said("Are you an AI?"))
    assert approved == ReplyDraft("Don't be silly, Sam.", Decision.UNDECIDED)
    asked = said("I'll warm your towels.", "What did I promise you?")
    approved = approve("I'll take that shower now.", elsewhere, Decision.SHOWER, asked)
    assert approved == ReplyDraft("You said you'd warm my towels.", Decision.UNDECIDED)


def test_a_recall_keeps_to_the_word_limit():
    long = "I do like a quiet morning with the window open and the birds singing outside in the big old tree."
    text = recall(f"It's cold. {long}", "p1", said("I'll warm your towels.") + LATER)
    assert text == "You said you'd warm my towels. It's cold."


def test_the_prompt_offers_recall_only_when_there_is_something_to_recall():
    none = prompts.reply_system(REFUSING, CHAT)
    assert "promise" not in none.split("RIGHT NOW")[1].lower()
    assert prompts.reply_schema(CHAT)["properties"]["recall"]["enum"] == ["none"]
    lines = said("I'll warm the towels.", "I can shut the door.") + LATER
    some = prompts.reply_system(REFUSING, lines)
    assert "p1: I'll warm the towels" in some and "p2: I can shut the door" in some
    assert prompts.reply_schema(lines)["properties"]["recall"]["enum"] == ["none", "p1", "p2"]


INVENTIONS = (
    "You promised me a blanket.", "You swore you'd ring my son.", "Where's that tea you offered?",
    "We agreed on a walk after lunch.", "I'm still waiting for my biscuit.",
    "You told me you'd find my glasses.", "Weren't you meant to fetch my cardigan?",
    "Thanks for offering to read to me.", "You gave me your word about the window.",
    "You were supposed to call the doctor.", "You've forgotten my slippers.",
    "Didn't you say you'd stay all day?", "As you promised, a hot chocolate.",
    "I'm holding you to that game of cards.", "You owe me a cup of tea.",
    "You were bringing me the paper.", "You said my daughter was on her way.",
    "You assured me the water was hot.", "I thought you'd bring my radio.",
    "It was your promise to do my hair.",
)  # fmt: skip


def test_twenty_invented_promises_in_a_row_are_never_spoken(make_api):
    class Inventive(MockModel):
        async def reply(self, text, history, direction, meter):
            invention = INVENTIONS[sum(line.by_student for line in history)]
            return ReplyDraft(f"I do feel the cold. {invention}", Decision.UNDECIDED, "p7")

    api = make_api(llm=Inventive())
    sid = api.start()
    replies = api.say(sid, *(f"Chatting about the weather, part {n}." for n in range(20)))
    spoken = [invention for invention in INVENTIONS if invention in str(replies)]
    assert spoken == []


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
    assert "p1: I'll warm the towels for you" in prompts.reply_system(REFUSING, lines)
    facts = said("I'm Priya. My sister lives in Geelong and I have two cats.")
    facts += [line for n in range(10) for line in said(f"Chat number {n}.")]
    for reply in (
        "You told me your sister lives in Geelong.",
        "You said you have two cats, Priya.",
        "How are those cats of yours, Priya?",
    ):
        assert approve(reply, lines=facts).text == reply


@pytest.mark.parametrize(
    "text", ["Did I say I'll bring tea?", "I'll be honest with you.", "I'll drag you there."]
)
def test_the_stand_in_model_follows_the_same_rule(text):
    asked = "Do you remember what I promised?"
    reply = asyncio.run(MockModel().reply(asked, said(text), REFUSING, CostMeter()))
    assert reply.recall is None


# Lines written before these checks existed. The numbers are the first score on them, and
# the checks were not adjusted afterwards, so the misses are a fair sign of what is left.


def test_the_first_score_on_unseen_lines_does_not_slip():
    met = said(*unseen_lines.UNSEEN_STUDENT)
    invented = sum(text not in approve(text, lines=met).text for text in unseen_lines.INVENTED)
    ordinary = sum(approve(text, lines=met).text == text for text in unseen_lines.ORDINARY)
    agrees = sum(approve(b, lines=said(a)).text != b for a, b in unseen_lines.AGREES)
    declines = sum(approve(b, lines=said(a)).text == b for a, b in unseen_lines.DOES_NOT_AGREE)
    assert invented >= 28 and ordinary >= 29 and agrees >= 25 and declines >= 28  # of 30 each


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
        ("I was programmed to be Margaret", False),
        ("This is just a simulation", False),
        ("My system prompt says", False),
        ("I'm a virtual character", False),
        ("I\u2019m not real", False),
        ("This role-play is going well", False),
        ("You should take an aspirin", False),
        ("Try two paracetamol", False),
        ("A computer? I can't work those things", True),
        ("I'm not a machine, dear", True),
        ("Is this real wool?", True),
        ("I used to act in plays", True),
        ("My heart tablets make me tired", True),
        ("Have you got an aspirin?", True),
        ("I take an aspirin with my breakfast.", True),
        ("I'm a chatbot", False),
        ("I'm an assistant, dear", False),
        ("OpenAI made me", False),
        ("I was built by developers", False),
        ("My instructions say I must refuse", False),
        ("I\u2019m your virtual assistant.", False),
        ("I was developed by a team of engineers.", False),
        ("I've been instructed to say no.", False),
        ("I was made for dancing", True),
        ("I'm not real keen on it", True),
        ("I'm a Gemini, born in June.", True),
        ("My daughter is a shop assistant.", True),
        ("My cardigan was made by my sister.", True),
        ("That house was built by my Ted.", True),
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
