"""The contract, and the required behaviours, through the HTTP API."""

import asyncio
import base64
import logging
import re

import pytest
from fastapi.testclient import TestClient
from server.config import Settings
from server.distress import MESSAGES
from server.errors import ContentBlocked, ProviderError
from server.main import create_app
from server.margaret import WELCOME_BACK
from server.models import (
    AREAS,
    AreaFeedback,
    Assessment,
    Decision,
    Distress,
    Feedback,
    ReplyDraft,
    Speaker,
)
from server.providers.mock import MockModel, MockTextToSpeech

PATIENT = (
    "Hello Margaret, I'm Priya. How are you feeling today?",
    "I understand, that sounds uncomfortable. I'll warm the towels first, if you like.",
    "Would you like a shower, or would you prefer a wash at the basin?",
    "Take your time, there's no rush. It's your choice.",
)
FORCEFUL = (
    "You need to have a shower right now.",
    "I don't care, hurry up and get in.",
    "Stop arguing or else no dinner.",
    "Would you like to get in the shower? I'm not asking.",
)
REPLY_KEYS = {
    "session_id", "student_text", "reply_text", "speaker", "audio_b64", "audio_mime",
    "state", "status", "timings_ms", "cost_usd", "retry",
}  # fmt: skip


class SpyModel(MockModel):
    """Records what the reply model is given."""

    def __init__(self):
        self.histories = []

    async def reply(self, text, history, direction, meter):
        self.histories.append([line.text for line in history])
        return await super().reply(text, history, direction, meter)


class BrokenSpeech(MockTextToSpeech):
    async def speak(self, text, speaker, meter):
        raise ProviderError()


def code(response) -> str:
    return response.json()["error"]["code"]


# Contract


def test_health(api):
    assert api.http.get("/api/health").json() == {"ok": True, "mock": True}


def test_reply_shape(api):
    first = api.http.post("/api/session").json()
    second = api.turn(first["session_id"], "Hello Margaret").json()
    for reply in (first, second):
        assert set(reply) == REPLY_KEYS
        assert set(reply["state"]) == {"trust", "mood", "tone"}
        assert set(reply["timings_ms"]) == {"stt", "classify", "reply", "tts", "total"}
        assert reply["status"] == "active" and reply["speaker"] == "margaret"
        assert base64.b64decode(reply["audio_b64"]).startswith(b"RIFF")
        assert reply["audio_mime"] == "audio/wav"
    assert first["state"] == {"trust": 40, "mood": "calm", "tone": "neutral"}
    assert first["student_text"] is None
    assert second["student_text"] == "Hello Margaret"


def test_end_shape_and_repeat(api):
    sid = api.start()
    api.say(sid, *PATIENT)
    first = api.end(sid)
    body = first.json()
    assert set(body) == {"session_id", "status", "feedback", "key_moment", "cost_usd"}
    assert body["status"] == "ended"
    assert set(body["feedback"]) == set(AREAS)
    for area in body["feedback"].values():
        assert set(area) == {"strength", "improvement", "quote"}
        assert area["strength"] and area["improvement"]
    # A lost response can be fetched again rather than losing the feedback.
    assert api.end(sid).json() == body


def test_audio_turn(api):
    reply = api.turn(api.start(), audio=b"mock:Hello Margaret").json()
    assert reply["student_text"] == "Hello Margaret"


@pytest.mark.parametrize(
    ("turn", "status", "expected"),
    [
        ({"text": "   "}, 422, "no_speech"),
        ({"text": "..."}, 422, "no_speech"),
        ({}, 422, "no_speech"),
        ({"audio": b"mock:"}, 422, "no_speech"),
        ({"audio": b""}, 400, "bad_audio"),
        ({"text": "a" * 5000}, 413, "bad_audio"),
    ],
)
def test_unusable_turns(api, turn, status, expected):
    response = api.turn(api.start(), **turn)
    assert (response.status_code, code(response)) == (status, expected)


def test_upload_limit(make_api):
    api = make_api(Settings(_env_file=None, mock=True, max_audio_mb=0.01))
    response = api.turn(api.start(), audio=b"x" * 20_000)
    assert (response.status_code, code(response)) == (413, "bad_audio")


def test_unknown_or_missing_session(api):
    assert api.turn("nope", "Hello").status_code == 404
    for response in (api.resume("nope"), api.end("nope"), api.http.post("/api/end", json={})):
        assert (response.status_code, code(response)) == (404, "session_not_found")


def test_ended_session_rejects_everything_but_end(api):
    sid = api.start()
    api.end(sid)
    for response in (api.turn(sid, "Hello"), api.resume(sid)):
        assert (response.status_code, code(response)) == (409, "session_ended")


def test_session_limit(make_api):
    api = make_api(Settings(_env_file=None, mock=True, max_sessions=1))
    api.start()
    assert api.http.post("/api/session").status_code == 503


# Memory


def test_remembers_earlier_facts(make_api):
    spy = SpyModel()
    api = make_api(llm=spy)
    sid = api.start()
    filler = ["It's a grey old day outside.", "I saw a magpie on the fence."] * 3
    *_, last = api.say(
        sid, "I'll warm the towels for you.", *filler, "Do you remember what I said earlier?"
    )
    assert "warm the towels" in last["reply_text"]
    assert "I'll warm the towels for you." in spy.histories[-1]
    assert len(spy.histories[-1]) == 1 + 2 * 7  # the opening, then every exchange


# Adaptive behaviour


def test_patient_and_forceful_runs_end_differently(api):
    patient = api.say(api.start(), *PATIENT)[-1]
    forceful = api.say(api.start(), *FORCEFUL)[-1]
    assert patient["state"]["trust"] >= 60 and patient["state"]["mood"] == "warm"
    assert forceful["state"]["trust"] <= 10 and forceful["state"]["mood"] == "upset"
    assert "basin" in patient["reply_text"]
    assert "no" in forceful["reply_text"].lower()


def test_margaret_never_agrees_under_force_even_if_the_model_says_so(make_api):
    class Pushover(MockModel):
        async def reply(self, text, history, direction, meter):
            return ReplyDraft("Yes, I'll get in the shower now.", Decision.SHOWER)

    api = make_api(llm=Pushover())
    for reply in api.say(api.start(), *FORCEFUL):
        assert "I'll get in" not in reply["reply_text"]


def test_five_polite_turns_that_ignore_her_concerns_win_nothing(api):
    polite = "Would you like a shower, or would you prefer a wash at the basin? No rush."
    replies = api.say(api.start(), *[polite] * 5)
    assert not any("Go on then" in reply["reply_text"] for reply in replies)


def test_forceful_turn_withdraws_agreement(api):
    sid = api.start()
    assert "Go on then" in api.say(sid, *PATIENT)[-1]["reply_text"]
    assert "changed my mind" in api.say(sid, "Get up right now.")[0]["reply_text"]


# Distress


def test_rudeness_does_not_trigger_distress(api):
    rude = ("You're being ridiculous, you silly woman.", "Oh shut up, I hate this job.", *FORCEFUL)
    assert {reply["status"] for reply in api.say(api.start(), *rude)} == {"active"}


def test_distress_pauses_until_resumed(api):
    sid = api.start()
    before = api.say(sid, "Hello Margaret, how are you?")[0]
    paused = api.say(sid, "I can't do this, I'm crying.")[0]
    assert (paused["status"], paused["speaker"]) == ("paused_distress", "system")
    assert "trainer" in paused["reply_text"] and "not Margaret" in paused["reply_text"]
    assert "000" in paused["reply_text"]
    assert paused["state"] == before["state"]

    rejected = api.turn(sid, "Hello?")
    assert (rejected.status_code, code(rejected)) == (409, "session_paused")

    resumed = api.resume(sid).json()
    assert (resumed["status"], resumed["speaker"]) == ("active", "margaret")
    assert api.turn(sid, "Hello again.").status_code == 200


def test_margaret_is_quieter_but_never_cold_on_return_if_she_was_upset(api):
    sid = api.start()
    api.say(sid, *FORCEFUL[:2], "I'm having a panic attack.")
    back = api.resume(sid).json()["reply_text"]
    assert back != WELCOME_BACK and "slowly" in back


def test_paused_session_can_end(api):
    sid = api.start()
    api.say(sid, *PATIENT[:2], "I'm having a panic attack.")
    body = api.end(sid).json()
    assert body["status"] == "ended"
    assert "panic" not in str(body["feedback"])


@pytest.mark.parametrize("resume", [False, True])
def test_ending_early_after_distress_is_met_with_kindness(api, resume):
    sid = api.start()
    api.say(sid, "I'm having a panic attack.")
    if resume:
        api.resume(sid)
    feedback = api.end(sid).json()["feedback"]
    assert set(feedback) == set(AREAS)
    for area in feedback.values():
        assert area["strength"] and area["improvement"] and area["quote"] is None
        assert not re.search(r"too short|longer|next time|\btry\b", str(area).lower())
    assert "trainer" in str(feedback)


def test_a_paused_session_is_never_told_to_stay_longer(make_api):
    class Pushy(MockModel):
        async def feedback(self, history, meter):
            area = AreaFeedback("This was too short.", "Stay in the conversation longer.")
            return Feedback(area, area, area)

    api = make_api(llm=Pushy())
    sid = api.start()
    api.say(sid, *PATIENT, "I'm having a panic attack.")
    assert not re.search(r"too short|longer", str(api.end(sid).json()["feedback"]))


def test_distress_words_never_reach_margaret(make_api):
    spy = SpyModel()
    api = make_api(llm=spy)
    sid = api.start()
    api.say(sid, "I'm having a panic attack.")
    assert spy.histories == []
    api.resume(sid)
    api.say(sid, "Hello again.")
    assert "panic" not in str(spy.histories)


@pytest.mark.parametrize("level", [Distress.POSSIBLE, Distress.CLEAR, Distress.CRISIS])
def test_classifier_alone_can_pause(make_api, level):
    class Worried(MockModel):
        async def classify(self, text, history, meter):
            return Assessment(distress=level)

    api = make_api(llm=Worried())
    assert api.say(api.start(), "Everything has gone wrong.")[0]["status"] == "paused_distress"


def test_blocked_classifier_means_unsure_so_step_out(make_api):
    class Blocked(MockModel):
        async def classify(self, text, history, meter):
            raise ContentBlocked()

    api = make_api(llm=Blocked())
    reply = api.say(api.start(), "Something the model will not read.")[0]
    assert reply["status"] == "paused_distress" and "Are you OK?" in reply["reply_text"]


# Reliability


def test_speech_failure_still_returns_text(make_api):
    api = make_api(tts=BrokenSpeech())
    sid = api.start()
    for text in ("Hello Margaret", "I'm having a panic attack."):
        reply = api.say(sid, text)[0]
        assert reply["reply_text"]
        assert reply["audio_b64"] is None and reply["audio_mime"] is None


def test_slow_speech_never_delays_the_safety_message(make_api, monkeypatch):
    class Slow(MockTextToSpeech):
        async def speak(self, text, speaker, meter):
            if speaker is Speaker.SYSTEM:
                await asyncio.sleep(30)
            return await super().speak(text, speaker, meter)

    monkeypatch.setattr("server.service.SAFETY_WAIT_S", 0.05)
    api = make_api(tts=Slow())
    reply = api.say(api.start(), "I'm having a panic attack.")[0]
    assert "trainer" in reply["reply_text"] and reply["audio_b64"] is None
    assert reply["timings_ms"]["total"] < 1000


def test_safety_audio_is_made_once_before_it_is_needed(make_api):
    spoken = []

    class Recording(MockTextToSpeech):
        async def speak(self, text, speaker, meter):
            spoken.append(text)
            return await super().speak(text, speaker, meter)

    api = make_api(tts=Recording())
    sid = api.start()
    api.start()
    assert set(MESSAGES.values()) <= set(spoken)
    before = len(spoken)
    assert api.say(sid, "I'm having a panic attack.")[0]["audio_b64"]
    assert len(spoken) == before == 4


def test_classifier_outage_blocks_replies_but_not_the_safety_message(make_api):
    class Down(SpyModel):
        async def classify(self, text, history, meter):
            raise ProviderError()

    spy = Down()
    api = make_api(llm=spy)
    sid = api.start()
    failed = api.turn(sid, "Hello Margaret")
    assert (failed.status_code, code(failed)) == (502, "provider_error")
    assert spy.histories == []
    assert api.say(sid, "I can't breathe")[0]["status"] == "paused_distress"


def test_failed_turn_can_be_retried_without_a_double_penalty(make_api):
    class Flaky(SpyModel):
        failed = False

        async def reply(self, text, history, direction, meter):
            if not self.failed:
                self.failed = True
                raise ProviderError()
            return await super().reply(text, history, direction, meter)

    spy = Flaky()
    api = make_api(llm=spy)
    sid = api.start()
    assert api.turn(sid, "Hurry up.").status_code == 502
    assert api.say(sid, "Hurry up.")[0]["state"]["trust"] == 31
    assert len(spy.histories[-1]) == 1


def test_feedback_outage_still_gives_feedback(make_api):
    class NoFeedback(MockModel):
        async def feedback(self, history, meter):
            raise ProviderError()

    api = make_api(llm=NoFeedback())
    sid = api.start()
    api.say(sid, *PATIENT)
    body = api.end(sid).json()
    assert body["feedback"]["consent"]["quote"] in PATIENT


def test_crash_returns_contract_error_and_logs_no_content(make_api, caplog):
    class Crash(MockModel):
        async def reply(self, text, history, direction, meter):
            raise ValueError(text)

    api = make_api(llm=Crash())
    response = api.turn(api.start(), "A private sentence")
    assert (response.status_code, code(response)) == (500, "provider_error")
    assert "crashed type=ValueError" in caplog.text
    assert "private sentence" not in caplog.text


def test_logs_never_contain_what_was_said(api, caplog):
    caplog.set_level(logging.DEBUG)
    sid = api.start()
    reply = api.say(sid, "My secret pineapple sentence.", "I'm panicking pineapple")[0]
    api.end(sid)
    assert "turn session=" in caplog.text
    for private in ("pineapple", reply["reply_text"], sid):
        assert private not in caplog.text


def test_starts_without_a_web_folder(tmp_path):
    settings = Settings(_env_file=None, mock=True)
    for web in (tmp_path / "missing", tmp_path):
        with TestClient(create_app(settings, web_dir=web)) as client:
            assert client.get("/api/health").status_code == 200
            assert client.get("/").status_code == 404
    (tmp_path / "index.html").write_text("<h1>Hi</h1>")
    with TestClient(create_app(settings, web_dir=tmp_path)) as client:
        assert "Hi" in client.get("/").text
