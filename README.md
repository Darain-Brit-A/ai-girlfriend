# AI Girlfriend

A companion you can talk and type to in Tamil, Tanglish and English, with a dashboard. It runs on your own computer: after setup it only talks to your local Ollama.

She is an adult character (default name Nila), warm and non-explicit, and says she is an AI when you sincerely ask.

## What you get

- Streaming chat and push-to-talk voice (hold the mic button or the Space key)
- Spoken replies, sentence by sentence, in a female Tamil voice
- Memory of facts about you that you can read, edit, pin and delete
- Dashboard: messages, mood estimate, talking hours, health, persona and settings

## Requirements

Windows 11, [Ollama](https://ollama.com), [uv](https://docs.astral.sh/uv/), about 8 GB of downloads. Built for an 8 GB NVIDIA GPU and 32 GB RAM; speech runs on the CPU.

## Start

```powershell
.\start.cmd
```

The first run installs Python packages, then asks before downloading the chat model (`gemma4:e4b-it-qat`) and the voice models. It opens http://127.0.0.1:8765. Models warm up in the background and the window prints `Ready to talk.`; this can take a few minutes, and a voice message sent before then waits for it.

A voice message takes about 5 seconds to transcribe on the CPU.

## Your data

Everything personal is in `data/companion.db`; delete that file to forget everything. Voice recordings are never written to disk. `data/` and `models/` are ignored by git. The server listens on 127.0.0.1 only and rejects other hosts and origins. Any program running under your Windows account can read the database.

## Changing things

- Persona, language style, voice speed, chat model: in the dashboard.
- Out of GPU memory: `ollama pull gemma4:e2b-it-qat`, then pick it in Settings.

## Limits

- Speech recognition has a Tamil / Tanglish mode and an English mode; pick the matching one. In Tamil mode English words may be written in Tamil letters.
- The voice is a calm reading voice with little emotion.
- Mood is the model's guess, not a diagnosis.

## Development

```powershell
uv run pytest -q
```

Design notes: [docs/plan.md](docs/plan.md), [docs/design.md](docs/design.md). Model credits: [THIRD_PARTY.md](THIRD_PARTY.md). Code licence: MIT.
