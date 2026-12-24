"""The phrase check: the only distress check left when the model is down."""

import pytest
from server import distress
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
