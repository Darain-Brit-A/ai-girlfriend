"""Weaknesses found by the security review. Each test failed before its fix."""
import asyncio
import json

import httpx
from fastapi.testclient import TestClient

from companion import setup_models
from companion.app import create_app
from companion.db import DB
from companion.llm import Ollama

BASE = "http://127.0.0.1:8765"


def test_deleted_chats_cannot_be_read_from_the_database_files(tmp_path):
    db = DB(tmp_path / "x.db")
    for i in range(200):
        db.add_message("user", f"secret-marker-{i} " * 20)
    with TestClient(create_app(db, None, None, None), base_url=BASE) as client:
        assert client.request("DELETE", "/api/messages", json={"confirm": "DELETE"}).status_code == 204
    left = b"".join(p.read_bytes() for p in tmp_path.glob("x.db*"))
    assert b"secret-marker" not in left


def test_delete_all_is_refused_while_she_is_replying(tmp_path):
    class Slow:
        async def stream_chat(self, model, messages):
            refused.append((await delete()).status_code)
            yield "Hello. ", None

        async def structured(self, *_):
            return {}

    refused = []
    db = DB(tmp_path / "x.db")
    app = create_app(db, Slow(), None, None)

    async def delete():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE) as client:
            return await client.request("DELETE", "/api/messages", json={"confirm": "DELETE"})

    with TestClient(app, base_url=BASE) as client:
        client.post("/api/chat", json={"text": "hi"})
    assert refused == [409]


def test_cloud_models_are_not_offered_or_accepted(tmp_path, monkeypatch):
    tags = {"models": [{"name": "gemma4:e4b-it-qat", "size": 1}, {"name": "gpt-oss:120b-cloud", "size": 1},
                       {"name": "kimi:cloud", "size": 1},
                       {"name": "renamed:latest", "size": 1, "remote_host": "https://ollama.com:443"}]}
    llm = Ollama()
    monkeypatch.setattr(llm, "_client", lambda timeout=1: httpx.AsyncClient(
        base_url="http://ollama", transport=httpx.MockTransport(lambda _: httpx.Response(200, json=tags))))
    assert [m["name"] for m in asyncio.run(llm.models())] == ["gemma4:e4b-it-qat"]
    db = DB(tmp_path / "x.db")
    with TestClient(create_app(db, llm, None, None), base_url=BASE) as client:
        for name in ("gpt-oss:120b-cloud", "kimi:cloud", "renamed:latest"):
            assert client.patch("/api/settings", json={"model": name}).status_code == 422, name
        assert client.patch("/api/settings", json={"model": "gemma4:e4b-it-qat"}).status_code == 200


def test_a_new_pinned_commit_is_downloaded_again(tmp_path, monkeypatch):
    monkeypatch.setattr(setup_models, "MODELS", tmp_path)
    for name, (_, commit, _size) in setup_models.VOICE_MODELS.items():
        (tmp_path / name).mkdir()
        (tmp_path / name / ".complete").write_text(commit)
    assert setup_models.missing() == []
    (tmp_path / "tts" / ".complete").write_text("an older commit")
    assert setup_models.missing() == ["tts"]


def test_blank_persona_name_is_rejected(tmp_path):
    db = DB(tmp_path / "x.db")
    with TestClient(create_app(db, None, None, None), base_url=BASE) as client:
        persona = client.get("/api/persona").json()
        assert client.put("/api/persona", json={**persona, "name": "   "}).status_code == 422
