"""Limits, keys and repeats: what protects the provider bill and the student's turn."""

import logging

import pytest
from fastapi.testclient import TestClient
from server.config import Settings
from server.limits import RateLimit, client_address
from server.main import create_app
from server.providers.mock import MockModel, MockTextToSpeech


def settings(**changes) -> Settings:
    return Settings(_env_file=None, mock=True, **changes)


def failure(response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


# Upload size


def test_an_upload_with_no_stated_length_is_still_capped(make_api):
    api = make_api(settings(max_audio_mb=0.01))
    sid = api.start()
    sent = 0

    def body():
        nonlocal sent
        yield (
            b'--x\r\nContent-Disposition: form-data; name="session_id"\r\n\r\n' + sid.encode()
            + b'\r\n--x\r\nContent-Disposition: form-data; name="audio"; filename="a.webm"\r\n'
            b"Content-Type: audio/webm\r\n\r\n"
        )  # fmt: skip
        for _ in range(100):
            sent += 1000
            yield b"x" * 1000
        yield b"\r\n--x--\r\n"

    headers = {"Content-Type": "multipart/form-data; boundary=x"}
    response = api.http.post("/api/turn", content=body(), headers=headers)
    assert "content-length" not in response.request.headers
    assert failure(response) == (413, "bad_audio")
    assert api.turn(sid, "Hello Margaret").status_code == 200


# Rate limits


def test_new_sessions_are_limited_by_address(make_api):
    api = make_api(settings(sessions_per_ip_per_hour=2))
    api.start()
    api.start()
    assert failure(api.http.post("/api/session")) == (429, "rate_limited")


def test_turns_are_limited_by_address_even_across_sessions(make_api):
    api = make_api(settings(turns_per_ip_per_minute=3))
    first, second = api.start(), api.start()
    api.say(first, "Hello Margaret", "How are you?")
    api.say(second, "Hello Margaret")
    assert failure(api.turn(second, "How are you?")) == (429, "rate_limited")
    assert api.end(second).status_code == 200


def test_turns_are_limited_in_each_session_and_feedback_still_works(make_api):
    api = make_api(settings(turns_per_session=2))
    sid = api.start()
    api.say(sid, "Hello Margaret, how are you today?", "Would you like some tea first?")
    assert failure(api.turn(sid, "Hello?")) == (409, "turn_limit")
    assert api.end(sid).json()["feedback"]


def test_a_limit_never_silences_typed_distress(make_api):
    api = make_api(settings(turns_per_session=1, turns_per_ip_per_minute=1))
    sid = api.start()
    api.say(sid, "Hello Margaret")
    assert api.say(sid, "I'm having a panic attack.")[0]["status"] == "paused_distress"


def test_the_window_slides_and_old_addresses_are_forgotten():
    now = [0.0]
    limit = RateLimit(2, 60, clock=lambda: now[0])
    assert limit.allow("a") and limit.allow("a") and not limit.allow("a")
    assert limit.allow("b")
    now[0] = 61
    assert limit.allow("a")
    assert len(limit) == 1  # "b" was dropped, so memory cannot grow for ever
    assert all(RateLimit(0, 60).allow("a") for _ in range(100))  # 0 means no limit


@pytest.mark.parametrize(
    ("hops", "forwarded", "expected"),
    [
        (0, "9.9.9.9", "10.0.0.1"),  # anyone can send the header, so it is ignored
        (1, "9.9.9.9, 5.5.5.5", "5.5.5.5"),  # only the part our own proxy added
        (2, "9.9.9.9, 5.5.5.5, 6.6.6.6", "5.5.5.5"),
        (2, "5.5.5.5", "10.0.0.1"),  # shorter than it should be: do not trust it
        (1, "", "10.0.0.1"),
        (1, "nonsense", "10.0.0.1"),
        (1, "2001:db8:1:2:3:4:5:6", "2001:db8:1:2::"),  # one home has many of these
    ],
)
def test_the_callers_address_cannot_be_faked(hops, forwarded, expected):
    assert client_address("10.0.0.1", forwarded, hops) == expected


def test_a_shared_address_behind_a_proxy_is_pointed_out_once(make_api, caplog):
    api = make_api(settings())
    for _ in range(3):
        api.http.post("/api/session", headers={"X-Forwarded-For": "5.5.5.5"})
    assert caplog.text.count("PROXY_HOPS") == 1
    assert "5.5.5.5" not in caplog.text


# Session slots


def test_ended_sessions_free_their_slot_and_can_still_repeat_end(make_api):
    api = make_api(settings(max_sessions=1))
    first = api.start()
    body = api.end(first).json()
    second = api.start()
    assert second != first
    assert api.end(first).json() == body
    assert api.http.post("/api/session").status_code == 503


# Access code


def test_an_access_code_is_optional(make_api):
    assert make_api(settings(access_code="")).http.post("/api/session").status_code == 200
    api = make_api(settings(access_code="wattle"))
    for headers in ({}, {"X-Access-Code": "wrong"}, {"X-Access-Code": "w\u00e4ttle".encode()}):
        assert failure(api.http.post("/api/session", headers=headers)) == (401, "access_code")
    started = api.http.post("/api/session", headers={"X-Access-Code": "wattle"})
    assert started.status_code == 200
    assert api.turn(started.json()["session_id"], "Hello Margaret").status_code == 200


def test_guessing_the_access_code_is_limited(make_api):
    api = make_api(settings(access_code="wattle", sessions_per_ip_per_hour=2))
    codes = [api.http.post("/api/session").status_code for _ in range(3)]
    assert codes == [401, 401, 429]


# Keys


def test_a_blank_key_in_env_file_wins(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("GEMINI_API_KEY=\n")
    monkeypatch.setenv("GEMINI_API_KEY", "system-key")
    monkeypatch.setenv("GROQ_API_KEY", "system-groq")
    local = Settings(_env_file=env)
    assert local.gemini_api_key.get_secret_value() == ""
    assert local.groq_api_key.get_secret_value() == "system-groq"  # not listed in the file
    assert Settings(_env_file=None).gemini_api_key.get_secret_value() == "system-key"


def test_startup_says_which_providers_are_on_but_never_the_keys(caplog):
    caplog.set_level(logging.INFO)
    real = Settings(
        _env_file=None, mock=False, gemini_api_key="g-secret", groq_api_key="q-secret",
        deepgram_api_key="", access_code="c-secret", first_model_provider="groq",
    )  # fmt: skip
    with TestClient(create_app(real)):
        pass
    assert "language=groq,gemini speech=off access_code=on" in caplog.text
    assert "secret" not in caplog.text


# Repeats


class Counting(MockModel):
    replies = 0

    async def reply(self, *args):
        self.replies += 1
        return await super().reply(*args)


def send(api, sid, text, turn_id=None):
    data = {"session_id": sid, "text": text} | ({"turn_id": turn_id} if turn_id else {})
    return api.http.post("/api/turn", data=data)


def test_a_turn_whose_reply_was_lost_counts_once_when_sent_again(make_api):
    model = Counting()
    api = make_api(llm=model)
    sid = api.start()
    lost = send(api, sid, "Hurry up.", "t1").json()  # the page never received this
    again = send(api, sid, "Hurry up.", "t1").json()
    assert again == lost and again["state"]["trust"] == 31
    assert model.replies == 1
    assert send(api, sid, "Hurry up.", "t2").json()["state"]["trust"] < 31


def test_a_lost_safety_message_can_be_fetched_again(api):
    sid = api.start()
    lost = send(api, sid, "I'm having a panic attack.", "t1").json()
    again = send(api, sid, "I'm having a panic attack.", "t1")
    assert again.status_code == 200 and again.json() == lost
    assert failure(send(api, sid, "Hello", "t2")) == (409, "session_paused")


def test_a_failed_turn_is_not_remembered(make_api):
    class Flaky(Counting):
        async def reply(self, *args):
            if self.replies == 0:
                self.replies += 1
                raise RuntimeError
            return await super().reply(*args)

    api = make_api(llm=Flaky())
    sid = api.start()
    assert send(api, sid, "Hurry up.", "t1").status_code == 500
    assert send(api, sid, "Hurry up.", "t1").json()["state"]["trust"] == 31


def test_turns_without_an_id_work_as_before(api):
    sid = api.start()
    trust = [send(api, sid, "Hurry up.").json()["state"]["trust"] for _ in range(2)]
    assert trust == [31, 22]


def test_a_repeat_costs_nothing_against_the_limits(make_api):
    api = make_api(settings(turns_per_session=1), tts=MockTextToSpeech())
    sid = api.start()
    first = send(api, sid, "Hello Margaret", "t1").json()
    assert send(api, sid, "Hello Margaret", "t1").json() == first
