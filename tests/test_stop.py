"""Pressing Stop drops the connection. Only a real server shows what happens then."""
import asyncio
import socket
import threading
import time

import httpx
import uvicorn

from companion.app import create_app
from companion.db import DB


class SlowLLM:
    async def stream_chat(self, model, messages):
        for _ in range(100):
            await asyncio.sleep(0.05)
            yield "word ", None

    async def structured(self, *_):
        return {"mood_score": 3, "mood_label": "calm", "new_facts": []}


def test_stop_saves_the_partial_reply_and_frees_the_chat(tmp_path, monkeypatch):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    monkeypatch.setattr("companion.app.ALLOWED_HOSTS", {f"127.0.0.1:{port}"})
    db = DB(tmp_path / "x.db")
    server = uvicorn.Server(uvicorn.Config(create_app(db, SlowLLM(), None, None), port=port, log_level="critical"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        while not server.started:
            time.sleep(0.05)
        url = f"http://127.0.0.1:{port}/api/chat"
        with httpx.Client(trust_env=False, timeout=10) as client:
            with client.stream("POST", url, json={"text": "hi"}) as response:
                for i, _ in enumerate(response.iter_lines()):
                    if i == 3:
                        break
        time.sleep(0.5)
        saved = db.messages()[0]
        assert [m["role"] for m in saved] == ["user", "assistant"] and saved[1]["interrupted"]
        with httpx.Client(trust_env=False, timeout=10) as client:
            with client.stream("POST", url, json={"text": "again"}) as response:
                assert response.status_code == 200
    finally:
        server.should_exit = True
        thread.join(5)
