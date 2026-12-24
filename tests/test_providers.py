"""Real provider clients against simulated HTTP responses. No network."""

import asyncio
import itertools
import json
from datetime import date

import httpx
import pytest
from server import pricing, prompts
from server.config import Settings
from server.errors import BadAudio, ContentBlocked, ProviderError
from server.margaret import SCENE
from server.models import (
    Assessment,
    CostMeter,
    Decision,
    Direction,
    Distress,
    Line,
    Mood,
    Signal,
    Speaker,
    State,
    Tone,
    Willingness,
)
from server.providers import create_providers, language_backends
from server.providers.deepgram import DeepgramSpeechToText, DeepgramTextToSpeech
from server.providers.http import client
from server.providers.model import PromptedModel

KEYS = {"gemini_api_key": "g-key", "groq_api_key": "", "deepgram_api_key": "d-key"}
SETTINGS = Settings(_env_file=None, mock=False, **KEYS)
WITH_GROQ = Settings(_env_file=None, mock=False, **KEYS | {"groq_api_key": "q-key"})
ONLY_GROQ = Settings(
    _env_file=None, mock=False, **KEYS | {"gemini_api_key": "", "groq_api_key": "q-key"}
)
CLASSIFIED = {
    "distress": "none", "tone": "patient",
    "signals": ["eases_cold", "not_a_signal"], "offers": ["shower", "refuses"],
}  # fmt: skip


@pytest.fixture(autouse=True)
def no_pause(monkeypatch):
    monkeypatch.setattr("server.providers.http.RETRY_PAUSE_S", 0)
    monkeypatch.setattr("server.providers.model.RETRY_PAUSE_S", 0)


class Fake:
    """Replays responses in order and records the requests."""

    def __init__(self, *responses):
        self.responses, self.requests = list(responses), []

    def transport(self):
        def handle(request):
            self.requests.append(request)
            response = self.responses.pop(0)
            if isinstance(response, Exception):
                raise response
            return response

        return httpx.MockTransport(handle)


def gemini_says(data, finish="STOP"):
    text = data if isinstance(data, str) else json.dumps(data)
    return httpx.Response(
        200,
        json={
            "candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": finish}],
            "usageMetadata": {
                "promptTokenCount": 1000, "candidatesTokenCount": 80, "thoughtsTokenCount": 20,
            },
        },
    )  # fmt: skip


def classify(fake, meter=None, settings=SETTINGS):
    model = PromptedModel(language_backends(settings, fake.transport()))
    return asyncio.run(model.classify("Hello", [], meter or CostMeter()))


# Gemini


def test_classify_parses_and_counts_real_usage():
    fake, meter = Fake(gemini_says(CLASSIFIED)), CostMeter()
    assert classify(fake, meter) == Assessment(
        Tone.PATIENT,
        frozenset({Signal.EASES_COLD}),
        frozenset({Decision.SHOWER}),
        Distress.NONE,
    )
    assert meter.usd == pytest.approx((1000 * 0.30 + 100 * 2.50) / 1e6)
    request = fake.requests[0]
    assert request.headers["x-goog-api-key"] == "g-key"
    assert "g-key" not in str(request.url)


@pytest.mark.parametrize(
    "first",
    [
        httpx.Response(503),
        httpx.ReadTimeout("slow"),
        gemini_says("{not json"),
        gemini_says('{"tone": "pat', finish="MAX_TOKENS"),
        gemini_says({"tone": "patient"}),
    ],
)
def test_gemini_retries_once_on_the_fallback_model(first):
    fake = Fake(first, gemini_says(CLASSIFIED))
    assert classify(fake).tone is Tone.PATIENT
    assert SETTINGS.gemini_model in str(fake.requests[0].url)
    assert SETTINGS.gemini_fallback_model in str(fake.requests[1].url)


def test_gemini_gives_up_after_one_retry():
    fake = Fake(httpx.Response(503), httpx.Response(503), gemini_says(CLASSIFIED))
    with pytest.raises(ProviderError):
        classify(fake)
    assert len(fake.requests) == 2


def test_gemini_does_not_retry_a_refused_request():
    fake = Fake(httpx.Response(403))
    with pytest.raises(ProviderError):
        classify(fake)
    assert len(fake.requests) == 1


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}}),
        gemini_says("", finish="PROHIBITED_CONTENT"),
    ],
)
def test_blocked_content_is_reported_as_blocked(response):
    with pytest.raises(ContentBlocked):
        classify(Fake(response))


# Groq


def groq_says(data):
    return httpx.Response(
        200,
        json={
            "choices": [
                {
                    "message": {"content": json.dumps(data), "reasoning": "hidden thoughts"},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 100},
        },
    )


@pytest.mark.parametrize(
    "first", [httpx.Response(429), httpx.Response(403), httpx.ReadTimeout("slow")]
)
def test_groq_takes_over_whatever_went_wrong_with_gemini(first):
    fake, meter = Fake(first, groq_says(CLASSIFIED)), CostMeter()
    assert classify(fake, meter, WITH_GROQ).offers == {Decision.SHOWER}
    assert [r.url.host for r in fake.requests] == [
        "generativelanguage.googleapis.com",
        "api.groq.com",
    ]
    assert fake.requests[1].headers["authorization"] == "Bearer q-key"
    assert meter.usd == pytest.approx((1000 * 0.33 + 100 * 0.71) / 1e6)


def test_groq_can_go_first():
    fake = Fake(httpx.Response(429), gemini_says(CLASSIFIED))
    classify(fake, settings=WITH_GROQ.model_copy(update={"first_model_provider": "groq"}))
    assert ["groq" in r.url.host for r in fake.requests] == [True, False]


def test_groq_is_not_used_while_gemini_works():
    fake = Fake(gemini_says(CLASSIFIED))
    classify(fake, settings=WITH_GROQ)
    assert len(fake.requests) == 1


def test_a_gemini_block_steps_out_rather_than_asking_someone_else():
    fake = Fake(gemini_says("", finish="SAFETY"))
    with pytest.raises(ContentBlocked):
        classify(fake, settings=WITH_GROQ)


@pytest.mark.parametrize("status", [500, 400])  # 400 is how it reports invalid JSON
def test_groq_works_alone_with_one_retry(status):
    fake = Fake(httpx.Response(status), groq_says(CLASSIFIED))
    assert classify(fake, settings=ONLY_GROQ).tone is Tone.PATIENT
    assert ONLY_GROQ.missing_keys() == []


def test_schemas_meet_strict_mode_rules():
    def check(schema):
        if schema["type"] == "object":
            assert schema["additionalProperties"] is False
            assert schema["required"] == list(schema["properties"])
            for child in schema["properties"].values():
                check(child)

    for schema in (prompts.CLASSIFY_SCHEMA, prompts.reply_schema(), prompts.FEEDBACK_SCHEMA):
        check(schema)


# The conversation


def test_margaret_gets_the_whole_conversation_and_the_scene():
    history = [Line("Hello dear.", by_student=False)]
    for number in range(20):
        history += [
            Line(f"Student line {number}", by_student=True),
            Line(f"Margaret line {number}", by_student=False),
        ]
    history.append(Line("Where were we?", by_student=False))  # as after a resume
    fake = Fake(gemini_says({"text": "Hello.", "decision": "refuses"}))
    model = PromptedModel(language_backends(SETTINGS, fake.transport()))
    asyncio.run(model.reply("Latest words", history, Direction(State()), CostMeter()))
    sent = json.loads(fake.requests[0].content)
    everything = json.dumps(sent["contents"])
    assert all(line.text in everything for line in history) and "Latest words" in everything
    roles = [content["role"] for content in sent["contents"]]
    assert roles[0] == "user" and all(a != b for a, b in itertools.pairwise(roles))


def test_every_reply_prompt_fixes_the_scene():
    for mood in Mood:
        for willingness in Willingness:
            for accept in (frozenset(), frozenset({Decision.SHOWER})):
                state = State(mood=mood, willingness=willingness)
                assert SCENE in prompts.reply_system(Direction(state, accept))
    for fact in ("morning", "your own room", "care home", "offer you a shower"):
        assert fact in SCENE


def test_margaret_is_shown_her_own_last_lines_so_she_does_not_repeat_them():
    lines = [Line(f"Her line {n}.", by_student=False) for n in range(5)]
    prompt = prompts.reply_system(Direction(State()), [*lines, Line("Mine.", by_student=True)])
    assert "Her line 4." in prompt and "Her line 2." in prompt
    assert "Her line 1." not in prompt and "Mine." not in prompt


def test_prompt_only_mentions_agreement_when_the_rules_allow_it():
    closed = prompts.reply_system(Direction(State(willingness=Willingness.OPEN)))
    basin = prompts.reply_system(
        Direction(State(willingness=Willingness.AGREES), frozenset({Decision.BASIN_WASH}))
    )
    assert "Do not agree" in closed
    assert "yes to a basin wash" in basin and "a shower," not in basin


# Deepgram


def heard(text, seconds=6.0):
    channels = [{"alternatives": [{"transcript": text, "confidence": 0.9}]}]
    return httpx.Response(
        200, json={"metadata": {"duration": seconds}, "results": {"channels": channels}}
    )


def transcribe(fake, meter=None, audio=b"sound"):
    stt = DeepgramSpeechToText(SETTINGS, client(1, fake.transport()))
    return asyncio.run(stt.transcribe(audio, "audio/webm;codecs=opus", meter or CostMeter()))


def test_transcribe():
    fake, meter = Fake(heard("Hello Margaret.")), CostMeter()
    assert transcribe(fake, meter) == "Hello Margaret."
    assert meter.usd == pytest.approx(0.00056)  # with key terms
    request = fake.requests[0]
    assert request.url.path == "/v1/listen" and request.content == b"sound"
    assert request.headers["authorization"] == "Token d-key"
    assert request.headers["content-type"] == "audio/webm;codecs=opus"
    assert {"Margaret", "towels", "basin"} <= set(request.url.params.get_list("keyterm"))
    assert {k: v for k, v in request.url.params.items() if k != "keyterm"} == {
        "model": "nova-3", "language": "en-AU", "smart_format": "true",
        "mip_opt_out": "true",
    }  # fmt: skip


def test_transcribe_failures():
    with pytest.raises(BadAudio):
        transcribe(Fake(httpx.Response(400)))
    with pytest.raises(ProviderError):
        transcribe(Fake(httpx.Response(401)))
    assert transcribe(Fake(httpx.Response(500), heard("Second try."))) == "Second try."


def test_speak_uses_different_voices():
    fake, meter = Fake(*[httpx.Response(200, content=b"mp3")] * 2), CostMeter()
    tts = DeepgramTextToSpeech(SETTINGS, client(1, fake.transport()))

    async def both():
        await tts.speak("a" * 100, Speaker.MARGARET, meter)
        return await tts.speak("b" * 100, Speaker.SYSTEM, meter)

    speech = asyncio.run(both())
    assert (speech.audio, speech.mime) == (b"mp3", "audio/mpeg")
    hers, system = (dict(request.url.params) for request in fake.requests)
    assert hers["model"] != system["model"]
    assert hers["speed"] == "0.9" and "speed" not in system
    assert json.loads(fake.requests[0].content) == {"text": "a" * 100}
    assert meter.usd == pytest.approx(0.006)


def test_both_directions_of_speech_share_a_connection_pool():
    providers = create_providers(SETTINGS)
    assert providers.stt._http is providers.tts._http


def test_missing_keys_give_a_clear_error_without_a_request():
    bare = Settings(
        _env_file=None, mock=False, gemini_api_key="", groq_api_key="", deepgram_api_key=""
    )
    fake = Fake()
    with pytest.raises(ProviderError, match="DEEPGRAM_API_KEY"):
        asyncio.run(
            DeepgramSpeechToText(bare, client(1, fake.transport())).transcribe(
                b"x", "", CostMeter()
            )
        )
    with pytest.raises(ProviderError, match="GEMINI_API_KEY"):
        asyncio.run(
            PromptedModel(language_backends(bare, fake.transport())).classify("Hi", [], CostMeter())
        )
    assert fake.requests == []


# Switching providers, through the whole app


def replies(decision="undecided"):
    return {"text": "I'm not sure, dear.", "decision": decision}


@pytest.mark.parametrize("first", ["gemini", "groq"])
def test_hitting_a_limit_mid_session_keeps_everything(make_api, first):
    says = {"gemini": gemini_says, "groq": groq_says}
    other = "groq" if first == "gemini" else "gemini"
    # A different kindness each turn, as the same one again would earn less.
    cold, slipping, privacy = (
        CLASSIFIED | {"signals": [signal]}
        for signal in ("eases_cold", "eases_slipping", "protects_privacy")
    )
    fake = Fake(
        says[first](cold), says[first](replies()),
        says[first](slipping), says[first](replies()),
        httpx.Response(429), says[other](privacy),
        httpx.Response(429), says[other](replies()),
    )  # fmt: skip
    settings = WITH_GROQ.model_copy(update={"first_model_provider": first})
    api = make_api(llm=PromptedModel(language_backends(settings, fake.transport())))
    turns = api.say(
        api.start(), "I'll warm the towels first.", "Shall I pop the heater on?", "How is that?"
    )
    # Trust climbs by the same amount each turn, limit or no limit.
    assert [turn["state"]["trust"] for turn in turns] == [46, 52, 58]
    assert all(turn["speaker"] == "margaret" and turn["status"] == "active" for turn in turns)
    # The provider that took over was given the conversation from the start.
    assert "I'll warm the towels first." in fake.requests[-1].content.decode()


@pytest.mark.parametrize("first", ["gemini", "groq"])
@pytest.mark.parametrize(
    "text", ["I can't do this, I'm crying.", "I feel overwhelmed.", "I want to hurt myself."]
)
def test_phrase_check_still_pauses_when_both_models_fail(make_api, first, text):
    fake = Fake(httpx.Response(503), httpx.Response(429))
    settings = WITH_GROQ.model_copy(update={"first_model_provider": first})
    api = make_api(llm=PromptedModel(language_backends(settings, fake.transport())))
    reply = api.say(api.start(), text)[0]
    assert (reply["status"], reply["speaker"]) == ("paused_distress", "system")


def test_env_file_keys_beat_the_terminal_but_other_settings_do_not(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("GEMINI_API_KEY=from-file\nGROQ_API_KEY=\nMOCK=0\n")
    monkeypatch.setenv("GEMINI_API_KEY", "old-terminal-key")
    monkeypatch.setenv("GROQ_API_KEY", "terminal-groq-key")
    monkeypatch.setenv("MOCK", "1")
    local = Settings(_env_file=env)
    assert local.gemini_api_key.get_secret_value() == "from-file"
    assert local.groq_api_key.get_secret_value() == ""  # blank in the file, and that counts
    assert local.mock is True
    hosted = Settings(_env_file=None)
    assert hosted.gemini_api_key.get_secret_value() == "old-terminal-key"


# Prices


def test_gemini_price_rise_applies_from_january():
    before = pricing.model("gemini-3.8-flash", 1_000_000, 0, date(2026, 12, 31))
    after = pricing.model("gemini-3.8-flash", 1_000_000, 0, date(2027, 1, 1))
    assert (before, after) == (0.75, 1.50)


def test_unknown_model_is_never_priced_as_free():
    assert pricing.model("something-new", 1_000_000, 0) == 1.50


def test_connections_are_kept_open_between_turns(monkeypatch):
    made = {}
    monkeypatch.setattr(httpx, "AsyncClient", lambda **options: made.update(options))
    client(8.0)
    assert made["limits"].keepalive_expiry == 120
