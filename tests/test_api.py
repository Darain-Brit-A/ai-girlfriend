import json

import pytest
from fastapi.testclient import TestClient

from companion.app import create_app
from companion.db import DB
from companion.llm import LLMError
from companion.speech import speakable


class FakeLLM:
    down = False

    async def stream_chat(self, model, messages):
        if self.down:
            raise LLMError("ollama_down", "down")
        yield "Hello there, how are you? ", None
        yield "Tell me.", {"tokens_per_s": 20.0}

    async def structured(self, model, messages, schema):
        return {"mood_score": 4, "mood_label": "happy",
                "new_facts": [{"text": "Likes filter coffee", "category": "likes"}]}


class FakeVoice:
    def state(self, *_):
        return "ready"

    def synthesize(self, text, speed):
        return b"RIFF" if speakable(text) else None


@pytest.fixture
def api(tmp_path):
    (tmp_path / "s").mkdir()
    db, llm = DB(tmp_path / "x.db"), FakeLLM()
    with TestClient(create_app(db, llm, FakeVoice(), FakeVoice()), base_url="http://127.0.0.1:8765") as client:
        client.db, client.llm = db, llm
        yield client


def events(response):
    return [json.loads(line) for line in response.text.splitlines()]


def test_rejects_other_hosts_and_origins(api):
    assert api.get("/api/settings", headers={"host": "evil.com"}).status_code == 403
    assert api.post("/api/persona/reset", headers={"origin": "https://evil.com"}).status_code == 403
    ok = api.post("/api/persona/reset", headers={"origin": "http://127.0.0.1:8765"})
    assert ok.status_code == 200 and "default-src 'self'" in ok.headers["content-security-policy"]


def test_chat_streams_saves_and_remembers(api):
    out = events(api.post("/api/chat", json={"text": "enakku coffee pidikkum"}))
    assert [e["type"] for e in out] == ["start", "token", "sentence", "token", "sentence", "done"]
    second = events(api.post("/api/chat", json={"text": "again"}))
    assert second[-1]["type"] == "done"
    messages = api.get("/api/messages").json()["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant", "user", "assistant"]


def test_ollama_down_keeps_the_user_message(api):
    api.llm.down = True
    out = events(api.post("/api/chat", json={"text": "hi"}))
    assert out[-1] == {"type": "error", "code": "ollama_down", "message": "down"}
    assert len(api.get("/api/messages").json()["messages"]) == 1


def test_validation(api):
    persona = api.get("/api/persona").json()
    assert api.put("/api/persona", json={**persona, "age": 17}).status_code == 422
    assert api.request("DELETE", "/api/messages", json={"confirm": "no"}).status_code == 422
    assert api.post("/api/speak", json={"text": "x" * 601}).status_code == 422
    assert api.post("/api/speak", json={"text": "❤️"}).status_code == 204
    assert api.post("/api/transcribe", content=b"x", headers={"content-type": "text/plain"}).status_code == 400


def test_memory_extraction(tmp_path):
    import asyncio

    from companion.memory import extract_pending

    db = DB(tmp_path / "m.db")
    db.add_message("user", "I like filter coffee")
    db.add_message("user", "coffee again")
    asyncio.run(extract_pending(db, FakeLLM()))
    assert [f["text"] for f in db.facts()] == ["Likes filter coffee"]
    assert db.stats(7)["daily"][-1]["mood_avg"] == 4
    db.run("DELETE FROM facts")
    asyncio.run(extract_pending(db, FakeLLM()))
    assert db.facts() == []
