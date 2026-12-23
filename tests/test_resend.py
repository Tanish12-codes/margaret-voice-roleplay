"""A slow turn that the page gives up on and sends again counts once.

Needs a real server and socket, because the test client never disconnects.
"""

import asyncio
import threading
import time
from dataclasses import replace

import httpx
import pytest
import uvicorn
from server.config import Settings
from server.main import create_app
from server.providers import create_providers
from server.providers.mock import MockModel, MockTextToSpeech

SLOW_S = 1.0


class SlowModel(MockModel):
    async def reply(self, *args):
        await asyncio.sleep(SLOW_S)
        return await super().reply(*args)


class SlowSpeech(MockTextToSpeech):
    async def speak(self, text, speaker, meter):
        await asyncio.sleep(SLOW_S)
        return await super().speak(text, speaker, meter)


@pytest.mark.parametrize("slow", [{"llm": SlowModel()}, {"tts": SlowSpeech()}])
def test_a_resent_turn_counts_once(slow):
    settings = Settings(_env_file=None, mock=True)
    app = create_app(settings, replace(create_providers(settings), **slow))
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=10) as http:
            sid = http.post("/api/session").json()["session_id"]
            turn = {"session_id": sid, "text": "Hurry up."}
            with pytest.raises(httpx.TimeoutException):
                http.post("/api/turn", data=turn, timeout=SLOW_S / 2)
            assert http.post("/api/turn", data=turn).json()["state"]["trust"] == 31
    finally:
        server.should_exit = True
        thread.join(5)
