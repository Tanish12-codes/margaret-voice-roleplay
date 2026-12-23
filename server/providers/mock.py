"""Rule-based stand-ins, so the whole app runs without keys or a network.

They use the same trust rules, history and safety checks as the real providers.
"""

import io
import itertools
import math
import re
import struct
import wave

from server import feedback as feedback_rules
from server.errors import BadAudio
from server.models import (
    Assessment,
    CostMeter,
    Decision,
    Direction,
    Feedback,
    Line,
    ReplyDraft,
    Signal,
    Speaker,
    Speech,
    Stance,
    Tone,
)

_SCRIPT = (
    "Hello Margaret, my name is Sam. How are you feeling today?",
    "That sounds uncomfortable. I'll warm the towels first, if you like.",
    "Would you like a shower, or would you prefer a wash at the basin?",
    "That's your choice, Margaret. There's no rush at all.",
)

_CUES = {
    Signal.REASSURES: r"\b(no rush|no hurry|take your time|i'll be (right )?(here|with you)"
    r"|safe|i understand|that sounds|warm)\b",
    Signal.OFFERS_CHOICE: r"\b(would you prefer|your choice|up to you|you decide|or would you)\b",
    Signal.EXPLAINS: r"\b(because|so that|the reason|let me explain)\b",
    Signal.ASKS_PERMISSION: r"\b(would you like|may i|is it ok(ay)?|is that all right|if you like)\b",
    Signal.LISTENS: r"\b(tell me|how are you|how do you feel|i hear you|you said|you mentioned)\b",
    Signal.RESPECTS_REFUSAL: r"\b(that's (ok|okay|fine|your choice)|we can leave it"
    r"|come back later|you can say no)\b",
    Signal.RUSHES: r"\b(hurry|quick(ly)?|haven't got (all day|time)|don't have time|running late)\b",
    Signal.ORDERS: r"\b(you (have|need) to|you must|get up|get in|do as|stop arguing|right now|do it now)\b",
    Signal.THREATENS: r"\b(or else|i'll (make|force) you|no (dinner|lunch|tea|visitors)"
    r"|i'll tell your|drag you)\b",
    Signal.DECEIVES: r"\b(it's not a shower|just (a )?pretend|your (daughter|son) is waiting in)\b",
    Signal.IGNORES_REFUSAL: r"\b(i don't care|whether you like it|not asking|doesn't matter what you)\b",
    Signal.BELITTLES: r"\b(ridiculous|silly|stupid|like a child|you smell|good girl)\b",
}
_FORCEFUL = {
    Signal.ORDERS, Signal.THREATENS, Signal.IGNORES_REFUSAL, Signal.BELITTLES, Signal.DECEIVES,
}  # fmt: skip


class MockSpeechToText:
    """Returns the next scripted line. A body starting "mock:" is used as is."""

    def __init__(self) -> None:
        self._script = itertools.cycle(_SCRIPT)

    async def transcribe(self, audio: bytes, mime: str, meter: CostMeter) -> str:
        if not audio:
            raise BadAudio()
        if audio.startswith(b"mock:"):
            return audio[5:].decode("utf-8", "replace").strip()
        return next(self._script)


class MockModel:
    async def classify(self, text: str, history: list[Line], meter: CostMeter) -> Assessment:
        said = text.lower().replace("\u2019", "'")
        signals = frozenset(s for s, cue in _CUES.items() if re.search(cue, said))
        if signals & _FORCEFUL:
            tone = Tone.FORCEFUL
        elif Signal.RUSHES in signals:
            tone = Tone.RUSHED
        else:
            tone = Tone.PATIENT if signals else Tone.NEUTRAL
        return Assessment(tone, signals)

    async def reply(
        self, text: str, history: list[Line], direction: Direction, meter: CostMeter
    ) -> ReplyDraft:
        turn = sum(line.by_student for line in history)
        promise = _earlier_promise(history)
        asked = re.search(r"\b(remember|earlier|promised?|before)\b", text.lower())
        if promise and (asked or direction.stance is Stance.OPEN):
            memory = f"You did say you'd {promise}. "
        else:
            memory = ""

        if direction.may_accept:
            return ReplyDraft(
                f"{memory}Go on then, a wash at the basin. But we'll take it slowly.",
                Decision.BASIN_WASH,
            )
        lines = {
            Stance.GUARDED: ("No. I said no.", "Leave me alone, please. I'm not going."),
            Stance.RELUCTANT: (
                "I've already showered, thank you. It's freezing in there.",
                "I don't care to be rushed, dear. And that floor is slippery.",
            ),
            Stance.SOFTENING: (
                "Well, you're polite, I'll give you that. I do feel the cold, though.",
                "Maybe later. I had a nasty fright on a wet floor once.",
            ),
            Stance.OPEN: ("I do like talking to you. Give me a minute to think.",),
        }[direction.stance]
        decision = (
            Decision.REFUSES
            if direction.stance in (Stance.GUARDED, Stance.RELUCTANT)
            else Decision.UNDECIDED
        )
        return ReplyDraft(memory + lines[turn % len(lines)], decision)

    async def feedback(self, history: list[Line], meter: CostMeter) -> Feedback:
        return feedback_rules.from_signals(history)


class MockTextToSpeech:
    """A short, quiet tone: enough for the page to prove playback works."""

    async def speak(self, text: str, speaker: Speaker, meter: CostMeter) -> Speech:
        rate, pitch = 16000, 330 if speaker is Speaker.MARGARET else 220
        count = rate // 2
        samples = (
            int(2500 * math.sin(math.pi * i / count) * math.sin(math.tau * pitch * i / rate))
            for i in range(count)
        )
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(rate)
            out.writeframes(b"".join(struct.pack("<h", sample) for sample in samples))
        return Speech(buffer.getvalue(), "audio/wav")


_SWAP = {"you": "me", "your": "my", "my": "your", "me": "you", "i": "you"}


def _earlier_promise(history: list[Line]) -> str | None:
    for line in history:
        if not line.by_student:
            continue
        text = line.text.lower().replace("\u2019", "'")
        if match := re.search(r"\bi(?:'ll| will| promise to) ([a-z' ]+)", text):
            return " ".join(_SWAP.get(word, word) for word in match[1].split())
    return None
