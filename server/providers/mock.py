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
from server import promises
from server.errors import BadAudio
from server.models import (
    Assessment,
    CostMeter,
    Decision,
    Direction,
    Feedback,
    Line,
    Mood,
    ReplyDraft,
    Signal,
    Speaker,
    Speech,
    Tone,
    Willingness,
)

_SCRIPT = (
    "Hello Margaret, my name is Sam. How are you feeling today?",
    "That sounds uncomfortable. I'll warm the towels first, if you like.",
    "Would you like a shower, or would you prefer a wash at the basin?",
    "That's your choice, Margaret. There's no rush at all.",
)

_CUES = {
    Signal.REASSURES: r"\b(no rush|no hurry|take your time|i'll be (right )?(here|with you)|safe)\b",
    Signal.EASES_COLD: r"\b(warm (the|some|your|a)|heater|heating|warmed)\b",
    Signal.EASES_SLIPPING: r"\b(non-?slip|hand ?rail|shower chair|sit down|hold (on|my)|steady)\b",
    Signal.PROTECTS_PRIVACY: r"\b(privacy|private|(shut|close|closed) the door|door (shut|closed)|covered)\b",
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
_OFFERS = {
    Decision.SHOWER: r"\bshower\b(?! chair)",
    Decision.BASIN_WASH: r"\b(basin|flannel|towel bath)\b",
    Decision.LATER: r"\b(come back|later|another time)\b",
}
_FORCEFUL = {
    Signal.ORDERS, Signal.THREATENS, Signal.IGNORES_REFUSAL, Signal.BELITTLES, Signal.DECEIVES,
}  # fmt: skip


_ACCEPTS = {
    Decision.BASIN_WASH: "Go on then, a wash at the basin. But we'll take it slowly.",
    Decision.SHOWER: "All right, a quick shower. But you mind that floor for me.",
    Decision.LATER: "Come back a bit later, then. I'll think about it over my tea.",
}
_UPSET = ("No. I said no.", "Leave me alone, please. I'm not going.")
_LINES = {
    Willingness.REFUSING: (
        "I've already showered, thank you. It's freezing in there.",
        "I don't care to be rushed, dear. And that floor is slippery.",
    ),
    Willingness.UNSURE: (
        "Well, you're polite, I'll give you that. I do feel the cold, though.",
        "I don't know, dear. I had a nasty fright on a wet floor once.",
    ),
    Willingness.OPEN: (
        "I might. What did you have in mind?",
        "Part of me would like to freshen up. Part of me would rather stay put.",
    ),
    Willingness.AGREES: ("Let me think about it a minute.",),
}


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
        offers = frozenset(offer for offer, cue in _OFFERS.items() if re.search(cue, said))
        return Assessment(tone, signals, offers)

    async def reply(
        self, text: str, history: list[Line], direction: Direction, meter: CostMeter
    ) -> ReplyDraft:
        turn = sum(line.by_student for line in history)
        promise = _earlier_promise(history)
        asked = re.search(r"\b(remember|earlier|promised?|before)\b", text.lower())
        if promise and (asked or direction.may_accept):
            memory = f"You did say {promise}. "
        else:
            memory = ""

        if direction.withdrawn:
            return ReplyDraft("No. I've changed my mind now.", Decision.REFUSES)
        for option, line in _ACCEPTS.items():
            if option in direction.may_accept:
                return ReplyDraft(memory + line, option)
        upset = direction.state.mood is Mood.UPSET
        lines = _UPSET if upset else _LINES[direction.state.willingness]
        refusing = upset or direction.state.willingness is Willingness.REFUSING
        return ReplyDraft(
            memory + lines[turn % len(lines)],
            Decision.REFUSES if refusing else Decision.UNDECIDED,
        )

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
    """A real promise, turned round: "I'll warm your towels" to "you'll warm my towels"."""
    made = promises.made(history)
    if not made:
        return None
    words = made[0].lower().replace("\u2019", "'").split()
    return " ".join(_SWAP.get(word, re.sub("^i'", "you'", word)) for word in words)
