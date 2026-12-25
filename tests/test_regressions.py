import asyncio

import httpx
from fastapi.testclient import TestClient

from companion import memory
from companion.app import create_app
from companion.db import DB
from companion.llm import LLMError, Ollama
from companion.__main__ import warm_up


def test_one_unreadable_answer_does_not_block_memory_forever(tmp_path, monkeypatch):
    def reply(request):
        text = request.content.decode()
        content = "not json" if "first" in text else '{"mood_score": 4, "mood_label": "happy", "new_facts": []}'
        return httpx.Response(200, json={"message": {"content": content}})

    llm = Ollama()
    monkeypatch.setattr(llm, "_client", lambda timeout=1: httpx.AsyncClient(
        base_url="http://ollama", transport=httpx.MockTransport(reply)))
    db = DB(tmp_path / "x.db")
    db.add_message("user", "first")
    db.add_message("user", "second")
    asyncio.run(memory.extract_pending(db, llm))
    assert [r["extracted"] for r in db.rows("SELECT extracted FROM messages ORDER BY id")] == [1, 1]


def test_memory_waits_when_ollama_is_down(tmp_path):
    class Down:
        async def structured(self, *_):
            raise LLMError("ollama_down", "down")

    db = DB(tmp_path / "x.db")
    db.add_message("user", "hello")
    asyncio.run(memory.extract_pending(db, Down()))
    assert db.rows("SELECT extracted FROM messages")[0]["extracted"] == 0


def test_blank_text_is_rejected(tmp_path):
    db = DB(tmp_path / "x.db")
    with TestClient(create_app(db, None, None, None), base_url="http://127.0.0.1:8765") as client:
        assert client.post("/api/chat", json={"text": "   "}).status_code == 422
        assert client.post("/api/facts", json={"text": "   "}).status_code == 422
    assert db.messages()[0] == [] and db.facts() == []


def test_a_broken_voice_does_not_stop_the_chat_model_warming_up(monkeypatch):
    class Broken:
        def synthesize(self, *_):
            raise RuntimeError("voice failed")

    posted = []
    monkeypatch.setattr("companion.__main__.setup_models.missing", lambda: [])
    monkeypatch.setattr("companion.__main__.httpx.post", lambda url, **_: posted.append(url))
    warm_up({"mic_language": "ta", "model": "m"}, None, Broken())
    assert posted
