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
    if not settings.mock:
        raise RuntimeError("Only MOCK=1 is supported so far.")
    from server.providers import mock

    return Providers(mock.MockSpeechToText(), mock.MockModel(), mock.MockTextToSpeech())
