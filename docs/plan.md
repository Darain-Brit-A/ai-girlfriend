# Local AI Companion ("Nila") Implementation Plan

> For the implementer: work task by task; tick the `- [ ]` steps. Save this file as `docs/plan.md` as part of Task 1. Every task ends in at least one commit, pushed.

**Goal:** A single-user AI girlfriend that chats and speaks in Tamil, Tanglish and English, remembers the user, and has a dashboard, all running on this laptop.

**Architecture:** One Python process on `127.0.0.1:8765` serves a static web page and a small API. It calls Ollama for replies. Speech-to-text (STT) and text-to-speech (TTS) run in the same process on the CPU, so the GPU belongs to the LLM alone. SQLite holds everything personal.

**Stack:** Python 3.12 (uv), FastAPI, uvicorn, httpx, faster-whisper, onnxruntime, numpy, SQLite from the standard library, plain HTML/CSS/ES modules. No Node, no build step, no PyTorch, no CUDA libraries.

I followed `planning-kit:writing-plans` and `planning-kit:planning-and-task-breakdown`. I installed, downloaded and ran nothing, so **no model quality, speed or memory figure below was measured on this laptop** unless marked "checked here".

## 1. Things the coordinator should know first

2. **Downloads:** about 7.5 GB for the default setup, plus 7.2 GB if the larger LLM is tried. Tell the user the sizes before starting. No Hugging Face account or token is needed for the chosen models.
3. **The TTS model repo ships its own Python code**, which we run. Pin the commit and read that code before first run (Task 2). I only had two of its files summarised to me (`onnx_infer.py`, `textproc.py`); neither showed subprocess or eval use, and the only network call is an optional model download.
4. **Only the user can judge whether the voice is pleasant and whether their own speech is understood.** Task 2 produces samples for that. Continue with the defaults meanwhile; nothing else waits on it.

## 2. Model decisions

### LLM: Gemma 4 through Ollama

| Tag | Download | Role |
|---|---|---|
| `gemma4:e4b-it-qat` | 6.1 GB | **Default** |
| `gemma4:12b-it-qat` | 7.2 GB | Quality option; likely spills partly to CPU |
| `gemma4:e2b-it-qat` | 4.3 GB | Fallback if memory is tight |
| `qwen3.5:9b-q4_K_M` | 6.6 GB | Only if both Gemma models disappoint |

- Tags and sizes come from the current Ollama library page.
- Evidence for Gemma: in arXiv 2610.26006, Table C.1 (English to Tamil translation, chrF++, higher is better), Gemma-4-12B-it scores 52.6, Gemma-4-31B-it 53.2, and Qwen3.5-35B-A3B 40.0.
- **Not verified:** I found no Tamil score for E4B and no Tanglish chat benchmark for any of these. E4B is the default because it should fit, not because its Tamil is proven. Task 2 compares E4B and 12B.
- The community Tamil fine-tunes on Ollama have very few pulls and no scores I could find. Skip them.
- Send `think: false`. Gemma's listed sampling is temperature 1.0, top_p 0.95, top_k 64.

### TTS: `sulabhkatiyar/indic-tiny-tts-tamil`, ONNX, CPU

Pinned commit `17681b67fe591d4594a9d2da2efe116ce49575fd`.

- Female voice, 24 kHz, 22.5M parameters, about 91 MB of ONNX files, not gated. Needs only `onnxruntime` and `numpy`.
- Reads English words inside Tamil. Its opt-in `romanised: "auto"` mode reads Tanglish as Tamil and English as English, word by word. The class has a `set_frontend()` override for this.
- Its card claims about 7x real time on one x86 thread and lower error than the Piper Tamil voice (2.05% vs 2.49% character error on FLORES). These are the author's own numbers.
- Licences: weights CC-BY-4.0 (credit the model and the Rasa dataset), code MIT, romanised tables CC BY-SA 4.0.
- Its card calls the style "a calm reading voice", so expect limited emotion.

| Alternative | Why not default |
|---|---|
| Piper `tinisoft/piper-ta_IN-rasa_female-medium` | **Fallback.** 63.5 MB, ungated, CC-BY-4.0. But the `piper-tts` package is GPL-3.0, and code-mixing is undocumented |
| `zhagaramlabs/kuyil-5m` | Second fallback. Tiny, female, reads Latin-script English; 16 kHz and a literary style |
| Indic Parler-TTS | Gated (needs the user's HF login), 0.9B parameters, would compete for the GPU |
| `GTKING/yonko-tts-0.6b-ta-en-tanglish-emo` | Ungated and trained for emotional Tanglish. Best later upgrade to try, but it is a 0.6B model based on Qwen3-TTS; speed and quality unverified |
| `Oomni/mithi-v2-flash` | Needs PyTorch and spaCy; about 3 s on 4 server threads for 7 s of speech |
| `facebook/mms-tts-tam` | CC-BY-NC, and better options exist |
| edge-tts | Online |

### STT: faster-whisper, two models, CPU int8

| Mode | Model | Size |
|---|---|---|
| Tamil / Tanglish (default) | `mohankumars26/whisper-tamil-medium-ct2` @ `d924de7965242165af8621e6e5bf8515aed7169a` | 775 MB |
| English | `Systran/faster-whisper-small` @ `536b0662742c02347bc0e980a01041f333bce120` | 484 MB |

- The first is an int8 conversion of `vasista22/whisper-tamil-medium` (Apache-2.0), whose author reports 6.97% word error on FLEURS Tamil. One paper reports Whisper large-v3 at 53% on Common Voice Tamil. The datasets differ, but the gap is large enough to prefer the Tamil fine-tune.
- **Known weakness:** it is Tamil-only by design, so English words will probably come out in Tamil letters, and pure English may come out badly. That is why the mic has a visible **Tamil/Tanglish | English** switch. The LLM is told that Tamil-script English in voice messages is normal.
- No automatic language detection in v1: a wrong guess is worse than a visible switch.
- `Badri0510/Thedal-AED-Tamil-Tanglish-English-INT4-ConvINT8-ONNX` is trained for this exact mix, but its licence is research-only and noncommercial, and it reports 37% Tanglish word error. Not used.
- SraVaani-1.0 is gated.

**Windows CUDA:** faster-whisper on GPU needs the CUDA 12 cuBLAS and cuDNN 9 DLLs. The current `nvidia-cublas-cu12` release has no Windows wheel, and the cuDNN Windows wheel alone is about 700 MB. CPU STT avoids all of this. `ctranslate2` 4.9.4 has a Windows wheel for Python 3.12.

### Memory budget (targets to verify, not measurements)

| Component | Where | Budget |
|---|---|---|
| Gemma 4 E4B QAT, `num_ctx` 8192 | GPU | at most 7.0 GB of 8,188 MiB |
| Windows, browser | mostly Intel iGPU | leave 1 GB free (dGPU showed 0 MiB used when idle, checked here) |
| Tamil STT | RAM | about 1.5 GB |
| English STT, loaded on first use | RAM | about 1 GB |
| TTS | RAM | about 0.5 GB |

- Ollama `keep_alive: "30m"`. One LLM request at a time: chat always beats background work.
- STT 8 threads, TTS 4 threads (i7-13620H, 10 cores / 16 threads, checked here). In push-to-talk, STT finishes before the LLM starts.
- If Ollama reports the model is not fully on the GPU: lower `num_ctx` to 4096, then use E2B.
- Latency targets: transcript within 4 s for a 5 s clip; first spoken sentence within 4 s after that, warm. If STT misses its target, set `beam_size=1` first, then consider GPU STT.

## 3. Product decisions

- **One continuous conversation**, like a messaging app. No threads.
- **Memory:** all messages are stored. Prompt = fixed rules + persona + up to 60 facts (pinned first, then newest) + the last 30 messages, trimmed oldest-first to a character budget. No vector database: one person's facts fit in the prompt.
- **Fact and mood extraction** runs after each reply as one background LLM call with a JSON schema. A new message cancels it; the skipped message is picked up next time.
- **Mood** means the *user's* mood, 1 to 5 plus a label. It is an estimate, and the UI must say so.
- **Spoken replies go sentence by sentence.** The chat stream announces each finished sentence and the browser fetches its audio. The same endpoint powers "replay".
- **Voice recordings are never written to disk.**
- **Persona:** "Nila", age 25, warm, playful, a good listener. Editable; age below 18 is rejected.
- **Fixed rules (not editable):** adult character; affectionate but non-explicit; admits to being an AI when sincerely asked; never guilt-trips the user for leaving or discourages real relationships; on self-harm, responds with care and points to local emergency help or someone trusted; never claims to have done real-world actions.
- **Not in v1:** avatar, wake word, hands-free mode, multiple users, reminders, message search, cloud anything, phone access.

## 4. File layout

```
start.cmd                 one-command start
pyproject.toml  uv.lock   README.md  LICENSE (MIT)  THIRD_PARTY.md
docs/plan.md  docs/design.md  docs/model-check.md
companion/
  __main__.py    startup checks, browser open, uvicorn
  app.py         routes, security middleware, app factory
  config.py      paths, port, model pins
  db.py          schema and all SQL
  prompt.py      fixed rules, persona, context building
  llm.py         Ollama client (stream, structured, health)
  chat.py        chat turn: stream, sentences, save
  sentences.py   sentence splitter
  memory.py      background fact and mood extraction
  stt.py  tts.py speech wrappers
  setup_models.py  pinned downloads
  static/        index.html, app.css, api.js, talk.js, voice.js, dashboard.js, fonts/
tests/
data/  models/            both gitignored
```

## 5. Global constraints

- Bind `127.0.0.1` only. Port 8765; no option to bind elsewhere.
- Runtime dependencies: `fastapi`, `uvicorn`, `httpx`, `faster-whisper`, `onnxruntime`, `numpy`, `huggingface-hub`. Dev: `pytest`. Anything else needs a reason in the commit message.
- Reject any request whose `Host` is not `127.0.0.1:8765` or `localhost:8765`. On non-GET requests, reject an `Origin` that is present and not one of those two with `http://`. No CORS headers.
- CSP: `default-src 'self'; media-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'`. No inline scripts, no CDN, fonts self-hosted.
- Render chat, facts and persona with `textContent`, never `innerHTML`. All SQL parameterised.
- After setup, the app contacts only local Ollama. Set `HF_HUB_OFFLINE=1` outside `setup_models.py`.
- Never commit anything from `data/` or `models/`. Never log message text.
- Always quote paths: the project folder contains a space.
- Timestamps stored as UTC ISO 8601; dashboard days use the laptop's local time.

## 6. API contract

JSON unless stated. Errors are always `{"error": {"code": "...", "message": "plain sentence"}}`. Codes: `bad_request` 400, `forbidden` 403, `not_found` 404, `busy` 409, `too_large` 413, `invalid` 422, `ollama_down` 503, `model_missing` 503, `voice_unavailable` 503.

**Shapes**

```
Message  {id, role: "user"|"assistant", content, source: "text"|"voice",
          interrupted: bool, created_at}
Fact     {id, text, category: "about"|"likes"|"dislikes"|"people"|"plans"|"other",
          pinned: bool, origin: "auto"|"manual", created_at, updated_at}
Persona  {name, age, personality, speaking_style, backstory, calls_user}
Settings {model, language_style: "mirror"|"tamil"|"tanglish"|"english",
          speak_replies: bool, voice_speed: 0.7-1.3,
          mic_language: "ta"|"en", remember_facts: bool}
```

| Method and path | Body or query | Returns |
|---|---|---|
| GET `/api/health` | | see below |
| GET `/api/messages` | `?before=<id>&limit=50` (max 100) | `{messages: [oldest first], has_more}` |
| DELETE `/api/messages/{id}` | | 204 |
| DELETE `/api/messages` | `{confirm: "DELETE"}` | 204; facts are kept |
| POST `/api/chat` | `{text (1-4000), source}` | NDJSON stream |
| POST `/api/transcribe?language=ta\|en` | raw audio, `audio/webm` or `audio/ogg`, max 10 MB / 60 s | `{text, duration_s, took_ms}`; `text: ""` means no speech |
| POST `/api/speak` | `{text (1-600)}` | `audio/wav`; 204 if nothing speakable (emoji only) |
| GET `/api/facts` | | `{facts}` |
| POST `/api/facts` | `{text (1-300), category, pinned?}` | 201 Fact |
| PATCH `/api/facts/{id}` | any of `text, category, pinned` | Fact |
| DELETE `/api/facts/{id}` | | 204 |
| GET, PUT `/api/persona` | Persona | Persona |
| POST `/api/persona/reset` | | default Persona |
| GET `/api/settings`, PATCH | any Settings fields | Settings |
| GET `/api/models` | | `{models: [{name, size_bytes}]}` installed in Ollama |
| GET `/api/stats` | `?days=7\|30\|90` | see below |

**Chat stream**, one JSON object per line:

```
{"type":"start","user_message_id":41}
{"type":"token","text":"ஹாய்"}
{"type":"sentence","index":0,"text":"ஹாய், எப்படி இருக்க?"}
{"type":"done","message":Message,"first_token_ms":420,"tokens_per_s":31.5}
{"type":"error","code":"ollama_down","message":"..."}
```

- Ends with exactly one `done` or `error`. To stop her, the browser aborts the request; the partial reply is saved with `interrupted: true`.
- A second chat while one is running returns 409 `busy`.

**Health**

```
{ollama: {ok, version, model, model_installed, loaded, gpu_percent, vram_bytes},
 stt: {state}, tts: {state},
 database: {ok, size_bytes}, memory_queue: 0}
state: "not_loaded"|"loading"|"ready"|"missing"|"error"
```

**Stats** (`daily` has one entry per day, zero-filled)

```
{totals: {messages, user_messages, voice_messages, days_talked, current_streak, facts},
 daily: [{date, messages, voice_messages, mood_avg: number|null}],
 hours: [24 integers],
 moods: [{label, count}],
 speed: {avg_first_token_ms, avg_tokens_per_s}}
```

Mood labels: `happy, calm, excited, tired, sad, anxious, angry, neutral`.

## 7. Tables

```
messages(id, role, content, source, interrupted, created_at,
         first_token_ms, tokens_per_s, mood_score, mood_label, extracted)
facts(id, text, category, pinned, origin, created_at, updated_at)
kv(key PRIMARY KEY, value JSON)     -- persona, settings
```

WAL mode, `PRAGMA user_version = 1`.

## 8. Tasks

Test command throughout: `uv run pytest -q`. Tests use fakes for Ollama, STT and TTS and need no models. `(T)` marks a step where the failing test comes first.

### Phase 1: prove the risky parts

**Task 1: Project skeleton and security shell**
Files: `pyproject.toml`, `uv.lock`, `config.py`, `app.py`, `__main__.py`, `tests/test_security.py`, `docs/plan.md`, `LICENSE`
Produces: `create_app(db_path, llm, stt, tts) -> FastAPI`
- [ ] `requires-python = ">=3.12,<3.13"`; `uv python install 3.12` (only 3.14 is present). `av` 19.1 needs 3.12 or newer.
- [ ] (T) `Host: evil.com` gives 403; `Host: 127.0.0.1:8765` gives 200; POST with `Origin: https://evil.com` gives 403; matching origin passes; CSP header present.
- [ ] Add `*.ogg`, `*.onnx`, `*.sqlite*` to the existing `.gitignore`.
- [ ] Verify: tests pass; `netstat -ano` shows 8765 on `127.0.0.1` only; `git check-ignore data/x.db models/x` lists both.
- [ ] Commit: `feat: add local server with host and origin checks`

**Task 2: Model downloads and bake-off** (highest risk, so it comes early)
Files: `setup_models.py`, `THIRD_PARTY.md`, `docs/model-check.md`
- [ ] Download each model at its pinned commit into `models/`, checking the SHA-256 of these large files:
  - Tamil STT `model.bin`: `f30ea4b61ae9cde23ae51a951e3114a8a38be63c9c9ff9ca4d23ef841477b4d5`
  - English STT `model.bin`: `3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671`
  - TTS `text_encoder.onnx`: `913df02b6f584c6725ee74c955d7c55544ae5aab62bf66e3f8eb422612f41b67`
  - TTS `flow_decoder.onnx`: `0cd773b1069dae3a79b9925026a9529a2bb2c4277f219ff76d469a7fcab1eabe`
  - TTS `vocoder.onnx`: `44d36238a761750447038895ab194e2378f6f4ba2c2d089a4766fa52810ef353`
- [ ] Before running the TTS package, search all its `.py` files for `subprocess`, `eval`, `exec`, `socket`, `requests`, `urllib`, `os.system`, `pickle`. Stop if anything is unexplained.
- [ ] Confirm `romanised: "auto"` works on the ONNX class through `set_frontend()`. If not, set it in the local `config.json`.
- [ ] LLM: 12 fixed prompts (4 Tamil script, 4 Tanglish, 4 English, including one sad and one playful) on E4B and 12B. Record replies, first-token time, tokens/s and `/api/ps` GPU share.
- [ ] Rule: use 12B only if its Tamil is clearly better **and** it gives at least 12 tokens/s. Otherwise E4B.
- [ ] TTS: write 6 WAVs to `data/samples/` (Tamil, Tanglish, mixed, English, numbers, a question). Record synthesis time over audio length.
- [ ] STT: feed those WAVs back in as a smoke test. This is synthetic speech, so it does not prove accuracy on the user's voice; say so in the document.
- [ ] Give the user the sample paths and ask them to listen.
- [ ] Commit: `feat: add pinned model setup and record model checks`

> **Checkpoint A:** the LLM fits in memory, the voice is intelligible, STT meets 4 s. If one fails, use its fallback from section 2 before building further.

### Phase 2: text chat (works without voice)

**Task 3: Database**
Files: `db.py`, `tests/test_db.py`
- [ ] (T) Messages page backwards with correct `has_more`; fact create, edit, delete; persona and settings defaults and round trip; data survives reopening the file.
- [ ] Commit: `feat: store messages, facts and settings`

**Task 4: Persona and prompt**
Files: `prompt.py`, persona and settings routes, `tests/test_prompt.py`
Produces: `build_messages(persona, facts, history, settings, now) -> list[dict]`
- [ ] (T) Fixed rules appear whatever the persona says; age 17 gives 422; pinned facts come first and at most 60 are used; oldest messages are dropped first; the newest user message always stays.
- [ ] Put facts inside a marked block described as notes, not instructions.
- [ ] Language rule: mirror the user's language and script; short spoken-style sentences; no markdown, no stage directions.
- [ ] Commit: `feat: add editable persona and prompt builder`

**Task 5: Sentence splitter**
Files: `sentences.py`, `tests/test_sentences.py`
Produces: `SentenceSplitter.feed(text) -> list[str]`, `.flush() -> list[str]`
- [ ] (T) Splits on `. ! ? … ।` and newline; does not split `3.5`, `Dr.` or `...` mid-run; works when one character arrives at a time; joins pieces under 12 characters to the next; breaks at a comma or space past 200 characters; `flush` returns the remainder.
- [ ] Commit: `feat: split streamed replies into sentences`

**Task 6: Streaming chat**
Files: `llm.py`, `chat.py`, routes, `tests/test_chat.py`
Produces: `LLM.stream_chat(...)`, `LLM.structured(messages, schema)`, `LLM.health()`
- [ ] (T) Event order matches section 6; both messages saved; client disconnect saves `interrupted: true`; Ollama down gives an `error` event and keeps the user's message; second concurrent chat gives 409.
- [ ] Verify for real: `curl -N` with a Tanglish message streams a sensible reply.
- [ ] Commit: `feat: stream replies from ollama`

**Task 7: Talk page (text)**, after the design phase
Files: `index.html`, `app.css`, `api.js`, `talk.js`
- [ ] Load history, scroll back for more, send with Enter, Shift+Enter for a new line, stop button, visible states for Ollama down and model missing.
- [ ] Enter must not send while a Tamil keyboard (IME) is composing: check `event.isComposing`.
- [ ] Verify in the browser at 1440 and 390 px; console has no errors; reload keeps history; `<img src=x onerror=alert(1)>` shows as text.
- [ ] Commit: `feat: add chat page`

> **Checkpoint B:** a real 10-turn Tamil/Tanglish/English chat works and survives a restart.

### Phase 3: voice

**Task 8: Spoken replies**
Files: `tts.py`, `/api/speak`, `voice.js`, `tests/test_speech_api.py`
Produces: `TTS.synthesize(text, speed) -> bytes` (WAV)
- [ ] (T) Returns 24 kHz mono WAV; emoji-only text gives 204; 601 characters gives 422; missing model gives `voice_unavailable`.
- [ ] Strip emoji and markdown marks before synthesis. Run in a worker thread behind a lock.
- [ ] Browser: fetch at most 2 sentences ahead, play strictly in `index` order, skip a failed sentence instead of stalling. Stop clears the queue and aborts the chat.
- [ ] Verify: speech starts before the text reply finishes; a mixed Tanglish sentence is intelligible.
- [ ] Commit: `feat: speak replies sentence by sentence`

**Task 9: Push-to-talk**
Files: `stt.py`, `/api/transcribe`, `voice.js`, `talk.js`, tests
Produces: `STT.transcribe(audio: bytes, language) -> Transcript`
- [ ] (T) Oversized gives 413; undecodable audio gives 400; silence gives `text: ""`; over 60 s gives 422; no file is created on disk.
- [ ] Use `vad_filter=True` and `condition_on_previous_text=False` to reduce invented text on silence. The browser sends WebM/Opus and faster-whisper decodes it from memory; ffmpeg is not needed.
- [ ] Hold the button or the Space key (only when no input is focused); also click-to-toggle for accessibility. Pressing it while she speaks interrupts her. Clips under 300 ms are ignored.
- [ ] Show the transcript as the user's message, with an option to edit and resend.
- [ ] Release the microphone after every recording. Show a clear message if permission is denied.
- [ ] Verify with the user's real voice in both modes; record the result in `docs/model-check.md`.
- [ ] Commit: `feat: add push-to-talk`

**Task 10: Voice visualiser**
Files: `voice.js`, `app.css`
- [ ] Driven by a Web Audio `AnalyserNode` from the real mic and playback audio, not a fake loop. States: idle, listening, thinking, speaking. Honour `prefers-reduced-motion`.
- [ ] Commit: `feat: add voice visualiser`

> **Checkpoint C:** hold, speak Tamil, release, hear a spoken reply. Measure against the section 2 latency targets.

### Phase 4: memory and dashboard

**Task 11: Automatic memory and mood**
Files: `memory.py`, `tests/test_memory.py`
- [ ] Schema: `{mood_score 1-5, mood_label, new_facts: [{text, category}] (max 3)}`. Extract only from what the **user** said, never from her replies.
- [ ] (T) Facts saved; exact and case-only duplicates ignored; invalid JSON is skipped without crashing; a new chat cancels extraction and it resumes later; `remember_facts: false` still records mood but adds no facts; a deleted fact is not re-added from an already processed message.
- [ ] Verify: say "enakku filter coffee romba pidikkum", restart, ask what drink I like.
- [ ] Commit: `feat: remember facts and mood from chats`

**Task 12: Stats and health API**
Files: `db.py`, routes, `tests/test_stats.py`
- [ ] (T) Empty database returns zeros and `null` moods; missing days are filled; a 23:30 local message counts on the local day; the streak still stands if today has no message yet but yesterday does.
- [ ] Commit: `feat: add stats and health endpoints`

**Task 13: Dashboard overview**
Files: `dashboard.js`, `app.css`, `index.html`
- [ ] Totals, messages per day, mood over time with gaps where there is no data, hours of day, health panel. Hand-written SVG, 7/30/90 day switch, text equivalent for each chart. Load the `dataviz` skill first.
- [ ] Commit: `feat: add dashboard overview`

**Task 14: Memory, persona and settings screens**
Files: `dashboard.js`, `app.css`
- [ ] Memory: list, filter by category, add, edit, pin, delete. Persona form with reset. Settings with the model list from Ollama. "Delete all messages" requires typing DELETE.
- [ ] Verify: edit a fact and her next reply uses it; delete it and she no longer has it in the prompt.
- [ ] Commit in two parts: `feat: add memory editor`, then `feat: add persona and settings screens`

### Phase 5: finish

**Task 15: One-command start**
Files: `start.cmd`, `__main__.py`
- [ ] `start.cmd`: `cd /d "%~dp0"`, check `uv`, then `uv run python -m companion`.
- [ ] On start: check Ollama and try starting it if down; list missing models with sizes and ask Y/N before downloading; open the browser once the server answers. If 8765 is already our app, just open it; if it is another program, say so and exit.
- [ ] A missing voice model must not block text chat.
- [ ] Verify from a fresh clone in a folder with a space in its name.
- [ ] Commit: `feat: add one-command start`

**Task 16: README, licences, final check**
- [ ] README: what it is, hardware, install, start, privacy, where data lives and how to wipe it, changing models, troubleshooting, limits, model credits. Screenshots must use made-up chats.
- [ ] `git ls-files` shows no data, audio or model files; search the full history for personal text.
- [ ] Turn Wi-Fi off and run a full voice turn, to prove it is local.
- [ ] Run `coding-kit:security-and-hardening` and a code review; fix real findings.
- [ ] Commit: `docs: add setup and usage guide`

**Order:** 1, 2, then 3 to 6. The design phase can run alongside 1 to 6 because section 6 is fixed. Task 12 can run alongside 8 to 10. Everything else is sequential. Implement in one session per phase; separate agents per task would mostly re-read the same few files.

## 9. Design phase brief

Use the design kit; output `docs/design.md` with tokens and component states. Two views: **Talk** (default) and **Dashboard** (Overview, Memory, Persona, Settings).

- **Identity:** name, chat and voice visualiser only. No face, silhouette or avatar. Avoid the pink-hearts and purple-glow look.
- **Type:** Tamil script needs more line height and wider buttons than Latin. Choose a self-hosted, openly licensed font pair with real Tamil glyphs, and test mixed lines such as "இன்னைக்கு office-la semma work".
- **Talk states:** first run, empty, history loading, streaming, thinking, speaking, interrupted, listening, transcribing, "didn't catch that", mic denied, Ollama down, model missing, voice unavailable (text still works).
- **Visualiser:** four states, plus a reduced-motion version.
- **Mic control:** hold and toggle, with the Tamil/Tanglish | English switch beside it.
- **Dashboard:** empty and populated versions of each chart; mood labelled as an estimate; memory rows in view, edit and delete-confirm states; health in plain words.
- **Layout:** desktop first at 1440, usable at 390 px. Light and dark. Full keyboard use, visible focus, WCAG AA contrast.
- **Copy:** English interface; Tamil appears in conversation content.

## 10. Review focus (most likely to bite; each is pinned to a task)

1. Pure English spoken in Tamil mode gives garbage text: visible switch and edit-and-resend (Task 9).
2. Silence or a fan makes Whisper invent words: silence test and VAD (Task 9).
3. Interrupting mid-sentence leaves old audio playing: stop clears queue and request (Task 8).
4. Enter sends half-typed Tamil: `isComposing` check (Task 7).
5. A wrong "fact" gets remembered and repeated: user-only extraction, easy edit and delete (Tasks 11, 14).

## 11. Risks and fallbacks

| Risk | Impact | Fallback |
|---|---|---|
| E4B's Tamil is stiff or wrong | High | 12B; then set replies to Tanglish; then Qwen3.5 9B |
| Voice sounds flat | High | Adjust speed; Piper female; later try yonko in a separate optional setup |
| STT misreads Tanglish | High | Edit and resend; then compare `faster-whisper-large-v3-turbo` |
| CPU STT too slow | Medium | `beam_size=1`; then GPU STT with manually installed CUDA DLLs |
| Model exceeds VRAM | Medium | `num_ctx` 4096; then E2B |
| Small community model repos vanish | Medium | Commits are pinned and local copies kept; Piper and Systran are alternatives |
| Private data reaches the public repo | High | Gitignore, no audio on disk, check in Task 16 |
| Another local program reads the API | Low | Accepted: any program running as the user could read the database file anyway |

## 12. Sources

- [Gemma 4 tags](https://ollama.com/library/gemma4/tags), [Qwen3.5 tags](https://ollama.com/library/qwen3.5/tags), [Tamil models on Ollama](https://ollama.com/search?q=tamil), [Indic LLM paper](https://arxiv.org/html/2610.26006), [Ollama chat API](https://docs.ollama.com/api/chat)
- TTS: [indic-tiny-tts-tamil](https://huggingface.co/sulabhkatiyar/indic-tiny-tts-tamil), [Piper Tamil female](https://huggingface.co/tinisoft/piper-ta_IN-rasa_female-medium), [Kuyil](https://huggingface.co/zhagaramlabs/kuyil-5m), [Indic Parler-TTS](https://huggingface.co/ai4bharat/indic-parler-tts), [Mithi](https://huggingface.co/Oomni/mithi-v2-flash), [yonko](https://huggingface.co/GTKING/yonko-tts-0.6b-ta-en-tanglish-emo)
- STT: [whisper-tamil-medium](https://huggingface.co/vasista22/whisper-tamil-medium), [its int8 conversion](https://huggingface.co/mohankumars26/whisper-tamil-medium-ct2), [faster-whisper-small](https://huggingface.co/Systran/faster-whisper-small), [Thedal](https://huggingface.co/Badri0510/Thedal-AED-Tamil-Tanglish-English-INT4-ConvINT8-ONNX), [SraVaani](https://huggingface.co/ARTPARK-IISc/SraVaani-1.0), [Whisper large-v3 Tamil figures (Dolphin paper)](https://arxiv.org/pdf/2503.20212), [faster-whisper](https://pypi.org/project/faster-whisper/)
