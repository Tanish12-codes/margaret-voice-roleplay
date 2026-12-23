"""The three outside services the app needs, as interfaces.

The service depends only on these, so mock and real providers are swappable and
tests can replace any one of them.
"""

from dataclasses import dataclass
from typing import Protocol

from server.config import Settings
from server.models import (
    Assessment,
    CostMeter,
    Direction,
    Feedback,
    Line,
    ReplyDraft,
    Speaker,
    Speech,
)


class SpeechToText(Protocol):
    async def transcribe(self, audio: bytes, mime: str, meter: CostMeter) -> str: ...


class LanguageModel(Protocol):
    async def classify(self, text: str, history: list[Line], meter: CostMeter) -> Assessment: ...

    async def reply(
        self, text: str, history: list[Line], direction: Direction, meter: CostMeter
    ) -> ReplyDraft: ...

    async def feedback(self, history: list[Line], meter: CostMeter) -> Feedback: ...


class TextToSpeech(Protocol):
    async def speak(self, text: str, speaker: Speaker, meter: CostMeter) -> Speech: ...


@dataclass(frozen=True)
class Providers:
    stt: SpeechToText
    llm: LanguageModel
    tts: TextToSpeech

    async def close(self) -> None:
        for provider in (self.stt, self.llm, self.tts):
            if close := getattr(provider, "close", None):
                await close()


def create_providers(settings: Settings) -> Providers:
    # Imported here so mock mode never loads the real clients.
    if settings.mock:
        from server.providers import mock

        return Providers(mock.MockSpeechToText(), mock.MockModel(), mock.MockTextToSpeech())
    from server.providers.deepgram import DeepgramSpeechToText, DeepgramTextToSpeech
    from server.providers.http import client
    from server.providers.model import PromptedModel

    speech = client(settings.speech_timeout_s)
    return Providers(
        DeepgramSpeechToText(settings, speech),
        PromptedModel(language_backends(settings)),
        DeepgramTextToSpeech(settings, speech),
    )


def language_backends(settings: Settings, transport=None) -> list:
    """Who to ask first, and who gets the one retry.

    A different company is the best second try, as outages and rate limits are
    not shared. Without one, a different model is the next best thing.
    """
    from server.providers.gemini import GeminiBackend
    from server.providers.groq import GroqBackend

    backends = []
    if settings.gemini_api_key.get_secret_value():
        backends.append(GeminiBackend(settings, settings.gemini_model, transport))
    if settings.groq_api_key.get_secret_value():
        backends.append(GroqBackend(settings, transport))
        if settings.first_model_provider == "groq":
            backends.reverse()
    elif backends:
        backends.append(GeminiBackend(settings, settings.gemini_fallback_model, transport))
    return backends
