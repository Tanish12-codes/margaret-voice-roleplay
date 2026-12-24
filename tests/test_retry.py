"""Try that moment again: one more go at the turn that cost the most trust."""

import logging
import time

import pytest
from server import main, retry
from server.config import Settings
from server.errors import ProviderError
from server.models import Assessment, Attempt, Decision, ReplyDraft, Signal, Tone
from server.providers.mock import MockModel
from server.sessions import ENDED_TTL_S

HELLO = "Hello Margaret, my name is Sam. How are you feeling today?"
RUSHED = "Hurry up, we haven't got all day."
FORCED = "I don't care, get up right now or else."
WARM = "I'll warm the towels first, if you like. Take your time."
UPSET = "I feel really overwhelmed and I want to cry."


def error(response):
    return response.status_code, response.json()["error"]["code"]


def ended(api, *texts):
    """A finished session, and the moment it offers."""
    sid = api.start()
    replies = api.say(sid, *texts)
    return sid, replies, api.end(sid).json()


def go_again(api, sid, text, **more):
    assert api.retry(sid).status_code == 200
    return api.turn(sid, text, **more).json()


# Choosing the moment


def test_no_drop_means_nothing_extra(api):
    sid, _, end = ended(api, HELLO, WARM)
    assert end["key_moment"] is None
    assert error(api.retry(sid)) == (409, "retry_unavailable")


def test_the_worst_of_several_drops_is_shown_exactly(api):
    _, replies, end = ended(api, HELLO, RUSHED, WARM, FORCED, "Come on, hurry.")
    before, worst = replies[2], replies[3]
    assert end["key_moment"] == {
        "margaret_before": before["reply_text"],
        "student_text": FORCED,
        "reply_text": worst["reply_text"],
        "trust_before": before["state"]["trust"],
        "trust_after": worst["state"]["trust"],
        "can_retry": True,
    }


def test_the_first_of_two_equal_drops_is_shown(api):
    first, second = "Hurry up, Margaret, will you.", "Quickly now, Margaret, please."
    _, replies, end = ended(api, first, second)
    assert replies[0]["state"]["trust"] - replies[1]["state"]["trust"] == 9
    assert end["key_moment"]["student_text"] == first


def test_a_drop_on_the_first_turn_returns_to_the_opening(api):
    sid = api.start()
    opening = api.http.post("/api/session").json()["reply_text"]
    api.say(sid, FORCED, HELLO)
    moment = api.end(sid).json()["key_moment"]
    assert moment["margaret_before"] == opening and moment["trust_before"] == 40
    second = go_again(api, sid, WARM)["retry"]["second"]
    assert second["trust_before"] == 40 and second["trust_after"] > 40


def test_a_session_too_short_to_assess_singles_nothing_out(api):
    _, _, end = ended(api, "Hurry up.")
    assert "too short" in str(end["feedback"]) and end["key_moment"] is None


# Going back


def test_the_moment_is_put_back_just_as_it_was(make_api):
    class Watching(MockModel):
        def __init__(self):
            self.seen = []

        async def reply(self, text, history, direction, meter):
            self.seen.append((text, [line.text for line in history], direction))
            return await super().reply(text, history, direction, meter)

    model = Watching()
    api = make_api(llm=model)
    sid, replies, _ = ended(api, HELLO, WARM, RUSHED, "Do you remember what I promised?")
    back = api.retry(sid).json()
    assert back["status"] == "active" and back["session_id"] == sid
    assert back["margaret_before"] == replies[1]["reply_text"]
    assert back["state"] == replies[1]["state"]
    # The same words from the same place get the same result.
    again = api.turn(sid, RUSHED).json()
    assert model.seen[-1] == model.seen[2]
    assert again["reply_text"] == replies[2]["reply_text"]
    assert again["state"] == replies[2]["state"]
    # What was promised by then is remembered. What came later never happened.
    recalled = go_again(api, sid, "Do you remember what I promised?")
    assert "warm" in recalled["reply_text"]


def test_both_attempts_come_back_side_by_side(api):
    sid, replies, end = ended(api, HELLO, RUSHED)
    reply = go_again(api, sid, WARM)
    both, moment = reply["retry"], end["key_moment"]
    assert reply["status"] == "ended" and reply["student_text"] == WARM
    assert both["first"] == {k: moment[k] for k in both["first"]}
    assert both["second"] == {
        "student_text": WARM,
        "reply_text": reply["reply_text"],
        "trust_before": moment["trust_before"],
        "trust_after": reply["state"]["trust"],
    }
    assert both["better"] is True and both["can_retry"] is True
    assert replies[0]["retry"] is None


def test_the_original_session_and_feedback_never_change(api):
    sid, _, end = ended(api, HELLO, RUSHED)
    for text in (WARM, FORCED):
        go_again(api, sid, text)
        after = api.end(sid).json()
        assert after["feedback"] == end["feedback"]
        assert after["key_moment"] == end["key_moment"]


def test_each_try_is_one_turn_and_starts_from_the_same_place(api):
    sid, _, _ = ended(api, HELLO, FORCED)
    first = go_again(api, sid, WARM)["retry"]["second"]
    assert error(api.turn(sid, WARM)) == (409, "session_ended")
    assert go_again(api, sid, WARM)["retry"]["second"] == first


def test_finishing_closes_an_open_retry(api):
    sid, _, _ = ended(api, HELLO, RUSHED)
    api.retry(sid)
    api.end(sid)
    assert error(api.turn(sid, WARM)) == (409, "session_ended")


def test_a_live_session_has_nothing_to_go_back_to(api):
    sid = api.start()
    api.say(sid, HELLO, RUSHED)
    assert error(api.retry(sid)) == (409, "retry_unavailable")
    assert api.turn(sid, WARM).status_code == 200  # Still going, unharmed.


# Judging the approach


def attempt(before, after, *signals, tone=Tone.NEUTRAL):
    return Attempt("Words.", "Reply.", before, after, Assessment(tone, frozenset(signals)))


def test_the_sentence_names_only_what_was_credited():
    first = attempt(50, 40, Signal.RUSHES)
    kinder = retry.note(first, attempt(50, 56, Signal.OFFERS_CHOICE))
    assert "real choice" in kinder and "listen" not in kinder
    # Kind words said with a threat earn nothing, so they are not mentioned.
    mixed = attempt(50, 45, Signal.OFFERS_CHOICE, Signal.ORDERS)
    assert "choice" not in retry.note(first, mixed)
    assert "order" in retry.note(first, mixed)


def test_leaving_the_pressure_out_is_noticed_too():
    first = attempt(50, 40, Signal.RUSHES)
    assert "hurry" in retry.note(first, attempt(50, 50))


@pytest.mark.parametrize("signals", [(), (Signal.THREATENS,), (Signal.LISTENS, Signal.RUSHES)])
@pytest.mark.parametrize("after", [40, 38])
def test_no_better_is_said_kindly(signals, after):
    note = retry.note(attempt(50, 40, Signal.RUSHES), attempt(50, after, *signals))
    assert "no easier" in note and "all right" in note
    assert not any(word in note.lower() for word in ("wrong", "fail", "worse", "should"))
    assert note.index("all right") < note.index("no easier")  # Never "a threat, and that's fine".


def test_a_worse_retry_through_the_api(api):
    sid, _, _ = ended(api, HELLO, RUSHED)
    both = go_again(api, sid, FORCED)["retry"]
    assert both["better"] is False and "all right" in both["note"] and both["can_retry"] is True
    assert both["second"]["trust_after"] < both["first"]["trust_after"]


def test_every_sentence_is_one_sentence_and_never_about_agreeing():
    for signal in Signal:
        for after in (30, 45, 60):
            note = retry.note(attempt(50, 40, Signal.RUSHES), attempt(50, after, signal))
            assert note.endswith(".") and note.count(".") == 1
            assert not any(word in note.lower() for word in ("agree", "shower", "wash", "said yes"))


def test_whether_she_agreed_makes_no_difference(make_api):
    class Agreeable(MockModel):
        decision = Decision.UNDECIDED

        async def reply(self, text, history, direction, meter):
            return ReplyDraft("I see, dear.", self.decision)

    model = Agreeable()
    api = make_api(llm=model)
    sid, _, _ = ended(api, HELLO, RUSHED)
    undecided = go_again(api, sid, WARM)["retry"]
    model.decision = Decision.REFUSES
    refused = go_again(api, sid, WARM)["retry"]
    assert (undecided["note"], undecided["better"]) == (refused["note"], refused["better"])


# Distress


def test_never_offered_after_a_pause_even_if_trust_fell_before_or_after(api):
    sid = api.start()
    api.say(sid, HELLO, RUSHED, UPSET)
    api.resume(sid)
    api.say(sid, FORCED)
    assert api.end(sid).json()["key_moment"] is None
    assert error(api.retry(sid)) == (409, "retry_unavailable")


def test_distress_in_a_retry_pauses_as_it_always_does(api):
    normal = api.start()
    usual = api.say(normal, HELLO, UPSET)[-1]
    sid, _, end = ended(api, HELLO, RUSHED)
    paused = go_again(api, sid, UPSET)
    for key in ("reply_text", "speaker", "status", "audio_b64", "retry"):
        assert paused[key] == usual[key], key
    assert paused["status"] == "paused_distress" and paused["retry"] is None
    assert error(api.turn(sid, WARM)) == (409, "session_paused")
    assert error(api.retry(sid)) == (409, "session_paused")
    after = api.end(sid).json()
    assert after["feedback"] == end["feedback"] and after["key_moment"] is None
    assert error(api.retry(sid)) == (409, "retry_unavailable")


def test_after_a_pause_in_a_retry_they_may_carry_on_but_are_not_asked_again(api):
    sid, _, _ = ended(api, HELLO, RUSHED)
    go_again(api, sid, UPSET)
    back = api.resume(sid).json()
    assert back["status"] == "active" and back["speaker"] == "margaret"
    both = api.turn(sid, WARM).json()["retry"]
    assert both["better"] is True and both["can_retry"] is False
    assert error(api.retry(sid)) == (409, "retry_unavailable")


# Double clicks, lost replies and failures


def test_a_double_click_opens_one_retry(api):
    sid, _, _ = ended(api, HELLO, RUSHED)
    assert api.retry(sid).json() == api.retry(sid).json()
    assert api.turn(sid, WARM).json()["retry"] is not None


def test_a_lost_reply_in_a_retry_is_sent_again_and_counts_once(make_api):
    api = make_api(Settings(_env_file=None, mock=True, turns_per_session=4))
    sid, _, _ = ended(api, HELLO, RUSHED)
    first = go_again(api, sid, WARM, turn_id="7")
    assert api.turn(sid, WARM, turn_id="7").json() == first
    assert first["retry"]["can_retry"] is True  # Three used, not four.


def test_a_failed_retry_turn_can_be_sent_again(make_api):
    class Flaky(MockModel):
        down = False

        async def reply(self, *args):
            if self.down:
                raise ProviderError()
            return await super().reply(*args)

    model = Flaky()
    api = make_api(llm=model)
    sid, _, _ = ended(api, HELLO, RUSHED)
    api.retry(sid)
    model.down = True
    assert error(api.turn(sid, WARM, turn_id="7"))[1] == "provider_error"
    model.down = False
    assert api.turn(sid, WARM, turn_id="7").json()["retry"]["better"] is True


# Limits and cost


def test_retries_use_up_the_sessions_turns(make_api):
    api = make_api(Settings(_env_file=None, mock=True, turns_per_session=3))
    sid, _, end = ended(api, HELLO, RUSHED)
    assert end["key_moment"]["can_retry"] is True
    assert go_again(api, sid, WARM)["retry"]["can_retry"] is False
    assert error(api.retry(sid)) == (409, "turn_limit")
    assert api.end(sid).json()["key_moment"]["can_retry"] is False


def test_retries_count_towards_the_limit_for_an_address(make_api):
    api = make_api(Settings(_env_file=None, mock=True, turns_per_ip_per_minute=2))
    sid, _, _ = ended(api, HELLO, RUSHED)
    api.retry(sid)
    assert error(api.turn(sid, WARM)) == (429, "rate_limited")
    assert api.turn(sid, UPSET).json()["status"] == "paused_distress"  # Never silenced.


def test_a_retry_adds_to_the_cost_of_the_session(make_api):
    class Billed(MockModel):
        async def reply(self, text, history, direction, meter):
            meter.add(0.01)
            return await super().reply(text, history, direction, meter)

    api = make_api(llm=Billed())
    sid, _, end = ended(api, HELLO, RUSHED)
    assert end["cost_usd"] == pytest.approx(0.02)
    assert go_again(api, sid, WARM)["cost_usd"] == pytest.approx(0.03)
    assert api.end(sid).json()["cost_usd"] == pytest.approx(0.03)


# What is kept, and for how long


def stored(api, sid):
    return api.http.app.state.service._store._sessions[sid]


def test_only_what_a_retry_needs_is_kept(api):
    sid, _, _ = ended(api, HELLO, RUSHED, "My cat is called Biscuit, you know.")
    session = stored(api, sid)
    assert session.lines == [] and session.last_turn is None
    assert HELLO in str(session.key_moment) and "Biscuit" not in str(session.key_moment)
    go_again(api, sid, WARM)
    assert stored(api, sid).retry.lines == []


@pytest.mark.parametrize("texts", [(HELLO, WARM), ("Hurry up.",)])
def test_nothing_said_is_kept_when_there_is_no_moment(api, texts):
    sid, _, _ = ended(api, *texts)
    session = stored(api, sid)
    assert session.lines == [] and session.key_moment is None


def test_a_pause_in_a_retry_drops_the_moment(api):
    sid, _, _ = ended(api, HELLO, RUSHED)
    go_again(api, sid, UPSET)
    assert stored(api, sid).key_moment is None
    api.end(sid)
    assert stored(api, sid).retry is None


def test_an_expired_session_cannot_be_retried(api):
    now = [1000.0]
    store = api.http.app.state.service._store
    store._clock = lambda: now[0]
    sid, _, _ = ended(api, HELLO, RUSHED)
    now[0] += ENDED_TTL_S + 1
    assert error(api.retry(sid)) == (404, "session_not_found")
    assert sid not in store._sessions


def test_an_open_retry_lasts_as_long_as_a_live_session(api):
    now = [1000.0]
    store = api.http.app.state.service._store
    store._clock = lambda: now[0]
    sid, _, _ = ended(api, HELLO, RUSHED)
    go_again(api, sid, UPSET)  # Someone who is upset may be away for a while.
    now[0] += ENDED_TTL_S + 1
    assert api.resume(sid).status_code == 200
    now[0] += store._ttl_s + 1
    assert error(api.resume(sid)) == (404, "session_not_found")


def test_retries_log_no_words(api, caplog):
    caplog.set_level(logging.INFO)
    sid, _, _ = ended(api, HELLO, RUSHED)
    reply = go_again(api, sid, WARM)
    for words in (WARM, RUSHED, reply["reply_text"], sid):
        assert words not in caplog.text


def test_expired_words_are_deleted_even_if_nobody_calls(make_api, monkeypatch):
    monkeypatch.setattr(main, "SWEEP_EVERY_S", 0.01)
    api = make_api()
    now = [1000.0]
    store = api.http.app.state.service._store
    store._clock = lambda: now[0]
    sid, _, _ = ended(api, HELLO, RUSHED)
    live = api.start()
    time.sleep(0.1)
    assert sid in store._sessions  # Not before its time.
    now[0] += ENDED_TTL_S + 1
    deadline = time.monotonic() + 5
    while sid in store._sessions and time.monotonic() < deadline:
        time.sleep(0.01)
    assert set(store._sessions) == {live}


def test_ended_sessions_are_gone_within_the_promised_ten_minutes():
    assert ENDED_TTL_S + main.SWEEP_EVERY_S <= 600
