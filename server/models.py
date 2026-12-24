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
    EASES_COLD = "eases_cold"
    EASES_SLIPPING = "eases_slipping"
    PROTECTS_PRIVACY = "protects_privacy"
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

    # The last three are agreements, and only possible if the student offered them.
    REFUSES = "refuses"
    UNDECIDED = "undecided"
    LATER = "later"
    BASIN_WASH = "basin_wash"
    SHOWER = "shower"


class Willingness(StrEnum):
    """How close Margaret is to agreeing. Moves at most one stage per turn."""

    REFUSING = "refusing"
    UNSURE = "unsure"
    OPEN = "open"
    AGREES = "agrees"


@dataclass(frozen=True)
class Assessment:
    """The classifier's reading of one student turn."""

    tone: Tone = Tone.NEUTRAL
    signals: frozenset[Signal] = frozenset()
    offers: frozenset[Decision] = frozenset()
    distress: Distress = Distress.NONE


@dataclass(frozen=True)
class State:
    trust: int = 40
    mood: Mood = Mood.CALM
    tone: Tone = Tone.NEUTRAL
    willingness: Willingness = Willingness.REFUSING
    concerns_eased: frozenset[Signal] = frozenset()
    offered: frozenset[Decision] = frozenset()
    had_choice: bool = False
    pressured: bool = False
    agreed_to: Decision | None = None
    # Every kindness so far, repeats included, so that each can count for less.
    shown: tuple[Signal, ...] = ()


@dataclass(frozen=True)
class Line:
    """One line of the role-play. assessment is set on student lines only."""

    text: str
    by_student: bool
    assessment: Assessment | None = None


@dataclass(frozen=True)
class Attempt:
    """One student turn and what came of it."""

    student_text: str
    reply_text: str
    trust_before: int
    trust_after: int
    assessment: Assessment = field(repr=False, default=Assessment())

    @property
    def change(self) -> int:
        return self.trust_after - self.trust_before


@dataclass(frozen=True)
class KeyMoment:
    """The turn that cost the most trust, and the session just before it."""

    attempt: Attempt
    state: State
    lines: tuple[Line, ...]

    @property
    def margaret_before(self) -> str:
        return self.lines[-1].text


@dataclass(frozen=True)
class Comparison:
    """A key moment beside a new try at it."""

    first: Attempt
    second: Attempt
    better: bool
    note: str
    can_retry: bool


@dataclass(frozen=True)
class Direction:
    """What code allows Margaret to do in her next reply."""

    state: State
    may_accept: frozenset[Decision] = frozenset()
    withdrawn: bool = False
    # False if the student's latest words had nothing to do with her care.
    about_washing: bool = True


@dataclass(frozen=True)
class ReplyDraft:
    text: str
    decision: Decision
    # The ID of a real promise for code to say back, as listed in the prompt.
    recall: str | None = None


@dataclass(frozen=True)
class Speech:
    audio: bytes
    mime: str


@dataclass
class CostMeter:
    """Running cost of a session. Providers add to it as usage is reported,
    so calls that were billed but later failed are still counted."""

    usd: float = 0.0
    turns: int = 0  # Answered by Margaret, retries included.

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
