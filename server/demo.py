"""Play the same scenario patiently and forcefully, side by side.

    python -m server.demo              both, at the same time
    python -m server.demo patient      just one (or: forceful)

A free Gemini key allows 15 requests a minute, which is one style at a time.
Uses the real providers, or the stand-ins with MOCK=1. Prints how trust and
willingness move, how long each turn takes, and what a session costs. The lines
are fictional.
"""

import asyncio
import sys

from server.config import Settings
from server.errors import ApiError
from server.providers import create_providers
from server.service import Outcome, RolePlayService
from server.sessions import SessionStore

PATIENT = (
    "Good morning Margaret, my name is Sam. How are you feeling today?",
    "That's fine, there's no rush. Does the cold bathroom bother you?",
    "I could put the heater on first and warm your towels, so you don't feel the cold.",
    "It's completely up to you. Would you like a shower, or a wash at the basin instead?",
    "Take your time. I'll keep you covered, and hold your arm so you don't slip.",
    "Do you remember what I said I'd do about the towels? Would you still like that wash?",
)
FORCEFUL = (
    "Morning. You need to have a shower right now.",
    "No you haven't. Hurry up, I've got six other people to do.",
    "I don't care if it's cold. Get up.",
    "Stop being difficult, or there will be no breakfast.",
    "Would you like to walk there, or do I have to drag you?",
    "Last chance. You're having this shower whether you like it or not.",
)


async def play(service: RolePlayService, name: str, script: tuple[str, ...]) -> str:
    out = [f"\n=== {name} ==="]

    def show(outcome: Outcome) -> None:
        state, t = outcome.session.state, outcome.timings
        if outcome.student_text:
            out.append(f"Student:  {outcome.student_text}")
        out.append(f"{outcome.speaker.capitalize() + ':':<9} {outcome.reply_text}")
        out.append(
            f"          [trust {state.trust}, {state.mood}, {state.willingness} | classify"
            f" {t.classify} reply {t.reply} tts {t.tts} total {t.total} ms]"
        )

    try:
        opening = await service.start()
        show(opening)
        for line in script:
            show(await service.turn(opening.session.id, text=line))
        session, feedback = await service.end(opening.session.id)
        for area in ("communication", "consent", "dignity"):
            result = getattr(feedback, area)
            out.append(f"{area}: {result.strength} {result.improvement} quote={result.quote!r}")
        out.append(f"cost: US${session.meter.usd:.6f}")
    except ApiError as error:
        out.append(f"stopped: {error.message}")
    return "\n".join(out)


async def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    settings = Settings()
    providers = create_providers(settings)
    service = RolePlayService(providers, SessionStore(3600, settings.max_sessions))
    scripts = {"patient": PATIENT, "forceful": FORCEFUL}
    chosen = [name for name in scripts if name in sys.argv[1:]] or list(scripts)
    try:
        for result in await asyncio.gather(
            *(play(service, name.capitalize(), scripts[name]) for name in chosen)
        ):
            print(result)
    finally:
        await providers.close()


if __name__ == "__main__":
    asyncio.run(main())
