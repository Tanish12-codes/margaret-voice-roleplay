"""The JSON shapes in the API contract."""

from pydantic import BaseModel, ConfigDict

from server.models import Mood, Speaker, Status, Tone
from server.service import Outcome


class FromDomain(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class SessionRequest(BaseModel):
    session_id: str


class Health(BaseModel):
    ok: bool
    mock: bool


class StateOut(FromDomain):
    trust: int
    mood: Mood
    tone: Tone


class TimingsOut(FromDomain):
    stt: int
    classify: int
    reply: int
    tts: int
    total: int


class Reply(BaseModel):
    session_id: str
    student_text: str | None
    reply_text: str
    speaker: Speaker
    audio_b64: str | None
    audio_mime: str | None
    state: StateOut
    status: Status
    timings_ms: TimingsOut
    cost_usd: float

    @classmethod
    def of(cls, outcome: Outcome) -> "Reply":
        session = outcome.session
        return cls(
            session_id=session.id,
            student_text=outcome.student_text,
            reply_text=outcome.reply_text,
            speaker=outcome.speaker,
            audio_b64=outcome.audio_b64,
            audio_mime=outcome.speech.mime if outcome.speech else None,
            state=StateOut.model_validate(session.state),
            status=session.status,
            timings_ms=TimingsOut.model_validate(outcome.timings),
            cost_usd=round(session.meter.usd, 6),
        )


class AreaOut(FromDomain):
    strength: str
    improvement: str
    quote: str | None


class FeedbackOut(FromDomain):
    communication: AreaOut
    consent: AreaOut
    dignity: AreaOut


class Ended(BaseModel):
    session_id: str
    status: Status
    feedback: FeedbackOut
    cost_usd: float
