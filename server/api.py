"""HTTP routes. Translation only: the behaviour lives in the service."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile

from server.errors import BadAudio, NoSpeech
from server.schemas import Ended, FeedbackOut, Health, Reply, SessionRequest
from server.service import RolePlayService

MAX_TEXT_CHARS = 4000

router = APIRouter(prefix="/api")


def get_service(request: Request) -> RolePlayService:
    return request.app.state.service


Service = Annotated[RolePlayService, Depends(get_service)]


@router.get("/health")
async def health(request: Request) -> Health:
    return Health(ok=True, mock=request.app.state.settings.mock)


@router.post("/session")
async def start(service: Service) -> Reply:
    return Reply.of(await service.start())


@router.post("/turn")
async def turn(
    service: Service,
    session_id: Annotated[str, Form()],
    audio: Annotated[UploadFile | None, File()] = None,
    text: Annotated[str, Form()] = "",
) -> Reply:
    if len(text) > MAX_TEXT_CHARS:
        raise BadAudio("That turn is too long. Please say a little less.", status=413)
    if audio is None:
        if not text.strip():
            raise NoSpeech()
        return Reply.of(await service.turn(session_id, text=text))
    recording = await audio.read()
    mime = audio.content_type or "application/octet-stream"
    return Reply.of(await service.turn(session_id, audio=recording, mime=mime))


@router.post("/resume")
async def resume(service: Service, body: SessionRequest) -> Reply:
    return Reply.of(await service.resume(body.session_id))


@router.post("/end")
async def end(service: Service, body: SessionRequest) -> Ended:
    session, feedback = await service.end(body.session_id)
    return Ended(
        session_id=session.id,
        status=session.status,
        feedback=FeedbackOut.model_validate(feedback),
        cost_usd=round(session.meter.usd, 6),
    )
