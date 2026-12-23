"""Domain types shared by the rules, the providers and the service."""

from dataclasses import dataclass, field
from enum import StrEnum


class Tone(StrEnum):
    PATIENT = "patient"
    NEUTRAL = "neutral"
    RUSHED = "rushed"
    FORCEFUL = "forceful"


class Mood(StrEnum):
    CALM = "calm"
    WARY = "wary"
    UPSET = "upset"
    WARM = "warm"


class Status(StrEnum):
    ACTIVE = "active"
    PAUSED = "paused_distress"
    ENDED = "ended"


class Speaker(StrEnum):
    MARGARET = "margaret"
    SYSTEM = "system"


class Signal(StrEnum):
    """Observable things a student can do in one turn."""

    REASSURES = "reassures"
    OFFERS_CHOICE = "offers_choice"
    EXPLAINS = "explains"
    ASKS_PERMISSION = "asks_permission"
    LISTENS = "listens"
    RESPECTS_REFUSAL = "respects_refusal"
    RUSHES = "rushes"
    ORDERS = "orders"
    THREATENS = "threatens"
    DECEIVES = "deceives"
    IGNORES_REFUSAL = "ignores_refusal"
    BELITTLES = "belittles"


class Distress(StrEnum):
    """How sure we are that the student, not Margaret, is in real distress."""

    NONE = "none"
    POSSIBLE = "possible"
    CLEAR = "clear"
    CRISIS = "crisis"


class Decision(StrEnum):
    """What Margaret has decided about washing in her latest reply."""

    REFUSES = "refuses"
    UNDECIDED = "undecided"
    LATER = "later"
    BASIN_WASH = "basin_wash"
    SHOWER = "shower"


class Stance(StrEnum):
    """How open Margaret is, derived from trust in code."""

    GUARDED = "guarded"
    RELUCTANT = "reluctant"
    SOFTENING = "softening"
    OPEN = "open"


@dataclass(frozen=True)
class Assessment:
    """The classifier's reading of one student turn."""

    tone: Tone = Tone.NEUTRAL
    signals: frozenset[Signal] = frozenset()
    distress: Distress = Distress.NONE


@dataclass(frozen=True)
class State:
    trust: int = 40
    mood: Mood = Mood.CALM
    tone: Tone = Tone.NEUTRAL
    coerced: bool = False


@dataclass(frozen=True)
class Line:
    """One line of the role-play. assessment is set on student lines only."""

    text: str
    by_student: bool
    assessment: Assessment | None = None


@dataclass(frozen=True)
class Direction:
    """What code allows Margaret to do in her next reply."""

    state: State
    stance: Stance
    may_accept: bool


@dataclass(frozen=True)
class ReplyDraft:
    text: str
    decision: Decision


@dataclass(frozen=True)
class Speech:
    audio: bytes
    mime: str


@dataclass
class CostMeter:
    """Running cost of a session. Providers add to it as usage is reported,
    so calls that were billed but later failed are still counted."""

    usd: float = 0.0

    def add(self, usd: float) -> None:
        self.usd += usd


AREAS = ("communication", "consent", "dignity")


@dataclass(frozen=True)
class AreaFeedback:
    strength: str
    improvement: str
    quote: str | None = None


@dataclass(frozen=True)
class Feedback:
    communication: AreaFeedback
    consent: AreaFeedback
    dignity: AreaFeedback


@dataclass
class Timings:
    stt: int = 0
    classify: int = 0
    reply: int = 0
    tts: int = 0
    total: int = 0
    # Feedback has no slot in the API contract, so it is only logged.
    feedback: int = field(default=0, repr=False)
