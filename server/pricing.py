"""List prices in US dollars, checked against the official pages on 23 December 2026
(Deepgram again on 24 December).

https://aistudio.google.com/docs/pricing, https://console.groq.com/docs/models
and https://deepgram.com/pricing
"""

import logging
from datetime import UTC, date, datetime

log = logging.getLogger("margaret")

# Nova-3, one language, pre-recorded, plus the key terms deepgram.py always sends.
DEEPGRAM_STT_PER_MINUTE = 0.0043 + 0.0013
DEEPGRAM_TTS_PER_1K_CHARS = 0.030  # Aura-2

# Per million tokens: (first day it applies, input, output including thinking).
_MODELS = {
    "gemini-3.8-flash": ((date.min, 0.75, 3.75), (date(2027, 1, 1), 1.50, 7.50)),
    "gemini-3.6-flash": ((date.min, 0.75, 3.75), (date(2027, 1, 1), 1.50, 7.50)),
    "gemini-3.5-flash-lite": ((date.min, 0.30, 2.50),),
    "gemini-3.1-flash-lite": ((date.min, 0.25, 1.50),),
    "openai/gpt-oss-120b": ((date.min, 0.33, 0.71),),
    "openai/gpt-oss-20b": ((date.min, 0.17, 0.36),),
}
_unknown: set[str] = set()


def speech_to_text(seconds: float) -> float:
    return seconds / 60 * DEEPGRAM_STT_PER_MINUTE


def text_to_speech(characters: int) -> float:
    return characters / 1000 * DEEPGRAM_TTS_PER_1K_CHARS


def model(name: str, input_tokens: int, output_tokens: int, today: date | None = None) -> float:
    today = today or datetime.now(UTC).date()
    periods = _MODELS.get(name)
    if periods is None:
        if name not in _unknown:
            _unknown.add(name)
            log.warning("no price for model=%s, using the highest known price", name)
        rates = [period[1:] for known in _MODELS.values() for period in known]
        per_input, per_output = max(r[0] for r in rates), max(r[1] for r in rates)
    else:
        _, per_input, per_output = [period for period in periods if period[0] <= today][-1]
    return (input_tokens * per_input + output_tokens * per_output) / 1_000_000
