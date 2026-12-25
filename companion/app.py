import asyncio
import json
import os
import time
from contextlib import suppress
from datetime import datetime
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException

from . import memory
from .config import ALLOWED_HOSTS, STATIC
from .db import DB, DEFAULT_PERSONA
from .llm import LLMError
from .prompt import build_messages
from .sentences import SentenceSplitter
from .speech import SpeechError

CSP = "default-src 'self'; img-src 'self' data:; media-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'"
MAX_AUDIO = 10 * 1024 * 1024
Category = Literal["about", "likes", "dislikes", "people", "plans", "other"]


class Trimmed(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class ChatIn(Trimmed):
    text: str = Field(min_length=1, max_length=4000)
    source: Literal["text", "voice"] = "text"


class SpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=600)


class Confirm(BaseModel):
    confirm: Literal["DELETE"]


class FactIn(Trimmed):
    text: str = Field(min_length=1, max_length=300)
    category: Category = "other"
    pinned: bool = False


class FactPatch(Trimmed):
    text: str | None = Field(None, min_length=1, max_length=300)
    category: Category | None = None
    pinned: bool | None = None


class Persona(Trimmed):
    name: str = Field(min_length=1, max_length=40)
    age: int = Field(ge=18, le=99)
    personality: str = Field(max_length=800)
    speaking_style: str = Field(max_length=400)
    backstory: str = Field(max_length=1200)
    calls_user: str = Field(max_length=40)


class SettingsPatch(BaseModel):
    model: str | None = Field(None, min_length=1, max_length=120)
    language_style: Literal["mirror", "tamil", "tanglish", "english"] | None = None
    speak_replies: bool | None = None
    voice_speed: float | None = Field(None, ge=0.7, le=1.3)
    mic_language: Literal["ta", "en"] | None = None
    remember_facts: bool | None = None


def error(status, code, message):
    return JSONResponse({"error": {"code": code, "message": message}}, status)


def create_app(db: DB, llm, stt, tts) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    state = {"busy": False, "memory": None}

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = request.headers.get("host", "")
        origin = request.headers.get("origin")
        if host not in ALLOWED_HOSTS or (
            request.method not in ("GET", "HEAD") and origin and origin not in {f"http://{h}" for h in ALLOWED_HOSTS}
        ):
            return error(403, "forbidden", "This request did not come from the app.")
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(_, exc):
        first = exc.errors()[0]
        return error(422, "invalid", f"{first['loc'][-1]}: {first['msg']}")

    @app.exception_handler(HTTPException)
    async def http_error(_, exc):
        return error(exc.status_code, "not_found" if exc.status_code == 404 else "bad_request", str(exc.detail))

    @app.exception_handler(LLMError)
    async def llm_error(_, exc):
        return error(503, exc.code, str(exc))

    @app.exception_handler(SpeechError)
    async def speech_error(_, exc):
        return error(exc.status, exc.code, str(exc))

    async def stop_memory():
        task = state["memory"]
        if task and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    @app.get("/api/health")
    async def health():
        settings = db.get("settings")
        return {
            "ollama": await llm.health(settings["model"]),
            "stt": {"state": stt.state(settings["mic_language"])},
            "tts": {"state": tts.state()},
            "database": {"ok": True, "size_bytes": os.path.getsize(db.path)},
        }

    @app.get("/api/models")
    async def models():
        return {"models": await llm.models()}

    @app.get("/api/messages")
    def messages(before: int | None = None, limit: int = 50):
        page, more = db.messages(before, max(1, min(limit, 100)))
        return {"messages": page, "has_more": more}

    @app.delete("/api/messages/{mid}", status_code=204)
    def delete_message(mid: int):
        db.run("DELETE FROM messages WHERE id=?", (mid,))

    @app.delete("/api/messages", status_code=204)
    async def delete_all(_: Confirm):
        if state["busy"]:  # the reply being written would be saved after the delete
            return error(409, "busy", "She is still replying. Press Stop, then delete.")
        await stop_memory()
        db.delete_all_messages()

    @app.post("/api/chat")
    async def chat(body: ChatIn):
        if state["busy"]:
            return error(409, "busy", "She is still replying.")
        state["busy"] = True
        try:
            await stop_memory()
            settings = db.get("settings")
            user = db.add_message("user", body.text, body.source)
            history, _ = db.messages(limit=30)
            prompt = build_messages(db.get("persona"), db.facts(), history, settings, datetime.now())
        except BaseException:
            state["busy"] = False
            raise

        async def stream():
            def line(**event):
                return json.dumps(event, ensure_ascii=False) + "\n"

            splitter, reply, saved, stats = SentenceSplitter(), "", None, {}
            started, first_ms, index = time.perf_counter(), None, 0
            try:
                yield line(type="start", user_message_id=user["id"])
                async for token, final in llm.stream_chat(settings["model"], prompt):
                    stats = final or stats
                    if not token:
                        continue
                    first_ms = first_ms or int((time.perf_counter() - started) * 1000)
                    reply += token
                    yield line(type="token", text=token)
                    for sentence in splitter.feed(token):
                        yield line(type="sentence", index=index, text=sentence)
                        index += 1
                for sentence in splitter.flush():
                    yield line(type="sentence", index=index, text=sentence)
                    index += 1
                if not reply.strip():
                    yield line(type="error", code="empty_reply", message="She did not say anything. Try again.")
                    return
                saved = db.add_message("assistant", reply.strip(), first_token_ms=first_ms,
                                       tokens_per_s=stats.get("tokens_per_s"))
                yield line(type="done", message=saved, first_token_ms=first_ms, tokens_per_s=stats.get("tokens_per_s"))
            except LLMError as exc:
                yield line(type="error", code=exc.code, message=str(exc))
            finally:
                # also runs when the browser presses Stop and drops the connection
                if saved is None and reply.strip():
                    db.add_message("assistant", reply.strip(), interrupted=True, first_token_ms=first_ms)
                    saved = True
                state["busy"] = False
                if saved:
                    state["memory"] = asyncio.create_task(memory.extract_pending(db, llm))

        return StreamingResponse(stream(), media_type="application/x-ndjson")

    @app.post("/api/transcribe")
    async def transcribe(request: Request, language: Literal["ta", "en"] = "ta"):
        if not request.headers.get("content-type", "").startswith("audio/"):
            return error(400, "bad_request", "Send audio.")
        audio = bytearray()
        async for chunk in request.stream():
            audio += chunk
            if len(audio) > MAX_AUDIO:
                return error(413, "too_large", "That recording is too long.")
        return await run_in_threadpool(stt.transcribe, bytes(audio), language)

    @app.post("/api/speak")
    async def speak(body: SpeakIn):
        wav = await run_in_threadpool(tts.synthesize, body.text, db.get("settings")["voice_speed"])
        return Response(wav, media_type="audio/wav") if wav else Response(status_code=204)

    @app.get("/api/facts")
    def facts():
        return {"facts": db.facts()}

    @app.post("/api/facts", status_code=201)
    def add_fact(body: FactIn):
        return db.add_fact(body.text, body.category, body.pinned)

    @app.patch("/api/facts/{fid}")
    def patch_fact(fid: int, body: FactPatch):
        return db.update_fact(fid, **body.model_dump()) or error(404, "not_found", "That memory is gone.")

    @app.delete("/api/facts/{fid}", status_code=204)
    def delete_fact(fid: int):
        db.run("DELETE FROM facts WHERE id=?", (fid,))

    @app.get("/api/persona")
    def get_persona():
        return db.get("persona")

    @app.put("/api/persona")
    def put_persona(body: Persona):
        return db.put("persona", body.model_dump())

    @app.post("/api/persona/reset")
    def reset_persona():
        return db.put("persona", DEFAULT_PERSONA)

    @app.get("/api/settings")
    def get_settings():
        return db.get("settings")

    @app.patch("/api/settings")
    async def patch_settings(body: SettingsPatch):
        if body.model and body.model not in {m["name"] for m in await llm.models()}:
            return error(422, "invalid", "Pick a model that runs on this computer.")
        return db.put("settings", {**db.get("settings"), **body.model_dump(exclude_none=True)})

    @app.get("/api/stats")
    def stats(days: int = 30):
        return db.stats(max(1, min(days, 90)))

    app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
    return app
