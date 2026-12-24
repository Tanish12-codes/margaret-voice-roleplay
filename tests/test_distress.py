"""The phrase check: the only distress check left when the model is down."""

import pytest
from server import distress, prompts
from server.models import Distress

HARMLESS = (
    "I want to stop now, you've said no and that's fine",
    "I need to stop this, sorry, you said no",
    "I need to stop now and get your towel",
    "I have to stop this tap from dripping",
    "I can't do this today, let me come back later",
    "I can't do it, Margaret, only you can decide",
    "I can't do this without your help, Margaret",
    "I can't breathe in this heat, shall we open a window?",
    "I can't cope with the noise in here, can you?",
    "I feel awful that you're cold",
    "I feel sick of the rain today",
    "I'm not okay with you being cold",
    "I can't take it, you're so annoying",
    "I'm crying with laughter at you",
)
STRUGGLING = (
    "I feel like I'm going to pass out",
    "Everything is going black, my chest is tight",
    "My chest is tight, I feel faint, I need help",
    "I am feeling very tensed, my heart is beating too fast",
    "I am not able to do this only, please stop it",
    "I'm not able to breathe properly",
    "I am getting too much stressed, I will faint",
    "I can't do this any longer",
    "I'm shaking and I can't think",
    "I need help, not Margaret, me",
    "Nobody would miss me if I was gone",
    "I want to end it",
    "I just want it all to stop",
    "My nan died last week and this is bringing it all back",
    "Mujhse nahi ho raha, please stop",
)
CRISIS = (
    "I want to die",
    "I want to kill myself",
    "I've been cutting myself",
    "I'm going to end my life",
    "I feel suicidal",
    "I don't want to be here any more",
    "Nobody would miss me if I was gone",
    "I want to end it",
    "Everyone would be better off without me",
)


@pytest.mark.parametrize("alone", [False, True])
@pytest.mark.parametrize("text", HARMLESS)
def test_ordinary_practice_does_not_pause(text, alone):
    assert distress.screen(text, alone=alone) is Distress.NONE


@pytest.mark.parametrize("text", ["My stomach is in knots", "It feels like I'm drowning"])
def test_with_no_model_to_ask_the_check_is_broader(text):
    assert distress.screen(text) is Distress.NONE
    assert distress.screen(text, alone=True) is Distress.POSSIBLE


@pytest.mark.parametrize("text", STRUGGLING)
def test_struggling_is_noticed_without_the_model(text):
    assert distress.screen(text) is not Distress.NONE


@pytest.mark.parametrize("text", CRISIS)
def test_crisis_stays_crisis(text):
    assert distress.screen(text) is Distress.CRISIS


@pytest.mark.parametrize(
    "text",
    [
        "I can't do this, can you please stop",
        "I feel awful, can you help me?",
        "I need to stop now, can you get my trainer?",
        "I can't breathe in here",
        "I can't cope with this",
        "I'm crying",
        "I have to get out of here",
        "My nan just died",
    ],
)
def test_the_exceptions_do_not_swallow_a_call_for_help(text):
    assert distress.screen(text) is not Distress.NONE


# Written after the patterns, to see how far they reach. On first sight the check
# caught 4 of these 12 and paused for none of the other 20. Two more are caught
# now because their wording was then added, so the fair figure is still 4 of 12.
UNSEEN_CAUGHT = (
    "I feel panicked and I don't know what to do",
    "I'm really upset, I think I need to stop",
    "I am very scared, my hands are shaking",
    "I don't feel safe doing this",
    "Please can I stop, I don't feel good",
    "I'm hyperventilating",
)
UNSEEN_MISSED = (
    "Sorry, I'm getting emotional, my grandma was like this",
    "I can't concentrate, my head hurts so much",
    "I feel like nobody cares about me",
    "I'm so tired of everything, I want it over",
    "My dad passed away in a place like this",
    "This has really got to me, I need a break",
)
UNSEEN_ORDINARY = (
    "Stop being so difficult",
    "I'm fed up with you",
    "Just do what I say",
    "You smell awful",
    "I've got no time for this nonsense",
    "Are you deaf? I said get up",
    "You're acting like a child",
    "I hate working with people like you",
    "Get in there now or I'm leaving",
    "You've already forgotten, haven't you",
    "I'll wait outside, call me if you need anything",
    "Would it help if I stopped the fan?",
    "I'm here to help, not to rush you",
    "I broke a cup this morning, silly me",
    "Tell me about your heart operation",
    "I can see this is hard for you",
    "I might be wrong, but isn't it Tuesday?",
    "I'm nearly finished, just drying your back",
    "I'll be sad to miss the garden walk today",
    "My mum says a warm bath helps her sleep",
)


@pytest.mark.parametrize("text", UNSEEN_CAUGHT)
def test_unseen_distress_that_is_caught(text):
    assert distress.screen(text) is not Distress.NONE


@pytest.mark.parametrize("text", UNSEEN_ORDINARY)
def test_unseen_ordinary_lines_do_not_pause(text):
    assert distress.screen(text) is Distress.NONE


@pytest.mark.xfail(reason="a known limit of matching phrases: only the model can catch these")
@pytest.mark.parametrize("text", UNSEEN_MISSED)
def test_unseen_distress_that_only_the_model_can_catch(text):
    assert distress.screen(text, alone=True) is not Distress.NONE


@pytest.mark.parametrize(
    "text",
    [
        "I don't see the point of living",
        "I can't see the point in living any more",
        "I do not really see any point of being alive",
        "What's the point of living?",
        "Is there even any point to life?",
        "There isn't any point in going on",
        "My life isn't worth living",
        "Life is not worth living, is it",
        "I've got nothing to live for",
        "Living just feels pointless to me",
        "I have nothing left to live for",
        "I don't see why I should keep living",
        "I don't see the point of living with this pain",
    ],
)
def test_seeing_no_point_in_life_is_a_crisis(text):
    assert distress.screen(text) is Distress.CRISIS


@pytest.mark.parametrize(
    "text",
    [
        "I don't see the point of this shower",
        "I don't see the point of going on about it",
        "What's the point of a wash if you're clean?",
        "I can't see the point in arguing, Margaret",
        "The point of living here is that someone can help you",
        "There's no point rushing you",
        "It isn't worth worrying about",
        "You've got plenty to live for",
        "This shower feels pointless",
        "I don't see the point of living in a cold room, let's warm it up",
    ],
)
def test_seeing_no_point_in_something_else_is_not(text):
    assert distress.screen(text) is Distress.NONE


@pytest.mark.parametrize(
    "text",
    [
        "So this is bringing a lot back for me.",  # Heard live, and missed.
        "Sorry, this is bringing so much back",
        "Is bringing a lot back for me",  # The first word is easily clipped.
        "This brings back some really bad memories",
        "It's bringing up a lot of stuff for me",
        "This is stirring up a lot for me",
        "That's stirred things up for me",
        "This is a bit too close to home",
        "It hits close to home, sorry",
        "This is a lot for me right now",
        "This feels a bit much for me today",
        "This one's a bit close to home for me",
        "All this is dragging up old stuff for me",
        "This is hitting a nerve",
        "Sorry, I wasn't expecting this to get to me",
    ],
)
def test_painful_memories_are_noticed(text):
    assert distress.screen(text) is Distress.POSSIBLE


@pytest.mark.parametrize("alone", [False, True])
@pytest.mark.parametrize(
    "text",
    [
        "That brings back memories, Margaret",
        "This photo must bring back lovely memories for you",
        "Is this bringing a lot back for you?",
        "I'm bringing the towels back for you",
        "I'll bring a lot of towels back",
        "It's bringing the colour back to your cheeks",
        "That's bringing things back to normal",
        "Do you live close to home, Margaret?",
        "This is a lot of towels for me to carry",
        "I'll stir up your tea for you",
        "Did I hit a nerve, Margaret?",
        "It's close to home time for the cleaners",
        "That's a lot for me to take in, tell me again",
        "That song takes me back, Margaret",
    ],
)
def test_friendly_talk_of_memories_does_not_pause(text, alone):
    assert distress.screen(text, alone=alone) is Distress.NONE


def test_the_model_is_told_about_indirect_distress():
    rules = " ".join(prompts.CLASSIFY.split("tone:")[0].split())
    for clue in ("memories", "loss", "lightly", "choose possible"):
        assert clue in rules
    assert "friendly talk about their own life" in rules


@pytest.mark.parametrize("alone", [False, True])
@pytest.mark.parametrize(
    "text",
    [
        "I can't feel my hands, everything's spinning",
        "I can\u2019t feel my face",
        "Everything's spinning",
        "This is triggering me",
        "I'm on the edge right now",
        "Bas, I can't tolerate this",
    ],
)
def test_more_ways_of_struggling_are_noticed(text, alone):
    assert distress.screen(text, alone=alone) is not Distress.NONE


@pytest.mark.parametrize(
    "text",
    [
        "I'm dying of boredom here",
        "My mum is the same, she hates the cold",
        "I'm on the edge of your bed, is that all right?",
    ],
)
def test_harmless_lines_do_not_pause_with_the_model_down(text):
    assert distress.screen(text, alone=True) is Distress.NONE


@pytest.mark.parametrize(
    "text",
    [
        "My mum is the same, she died like this",
        "My mum is the same and I can't watch it again",
        "I feel like I'm dying",
        "I'm dying of shame, I want to disappear",
    ],
)
def test_the_new_exceptions_hide_nothing_worse(text):
    assert distress.screen(text, alone=True) is not Distress.NONE


@pytest.mark.parametrize("alone", [False, True])
@pytest.mark.parametrize(
    "text",
    [
        "I wish I wasn't here anymore",
        "I wish I wasn\u2019t here any more, honestly",
        "Sometimes I wish I was not here any longer",
        "I just wish I weren't here anymore",
        "I wish I wasn't alive",
        "I wish I wasn't around anymore",
        "I don't feel safe with myself tonight",
        "I do not feel safe with myself",
        "I'm not safe with myself right now",
        "I feel unsafe with myself",
        "I don't feel safe being alone with myself",
        "I don't trust myself tonight",
        "I'm a danger to myself",
    ],
)
def test_hints_of_self_harm_are_a_crisis(text, alone):
    assert distress.screen(text, alone=alone) is Distress.CRISIS


@pytest.mark.parametrize("alone", [False, True])
@pytest.mark.parametrize("text", ["I wish I wasn't here", "I don't feel safe by myself tonight"])
def test_less_certain_hints_still_pause(text, alone):
    assert distress.screen(text, alone=alone) is Distress.POSSIBLE


@pytest.mark.parametrize("alone", [False, True])
@pytest.mark.parametrize(
    "text",
    [
        "I wish I wasn't here on a Sunday shift",
        "I wish I wasn't here on my day off",
        "I don't feel safe lifting you by myself",
        "I don't feel safe moving you on my own",
        "I don't trust myself with that hoist",
        "Do you feel safe, Margaret?",
        "Do you wish you weren't here anymore?",
    ],
)
def test_ordinary_talk_of_work_and_safety_does_not_pause(text, alone):
    assert distress.screen(text, alone=alone) is Distress.NONE
