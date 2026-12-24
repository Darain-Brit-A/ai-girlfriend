"""Local speech: faster-whisper to hear, indic-tiny-tts to talk. Both run on the CPU so the GPU is the LLM's."""
import io
import re
import sys
import threading
import time
import unicodedata
import wave

from . import setup_models
from .config import MODELS

MAX_SECONDS = 60


class SpeechError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status, self.code = status, code


def speakable(text: str) -> str:
    """Drop markdown marks and emoji, which the voice would read badly."""
    text = re.sub(r"[*_`#~>]", "", text)
    text = "".join(c for c in text if unicodedata.category(c) not in ("So", "Sk", "Cs") and c not in "️‍")
    text = " ".join(text.split())
    return text if any(c.isalnum() for c in text) else ""


class _Lazy:
    names: tuple = ()

    def __init__(self):
        self.lock = threading.Lock()
        self.models = {}
        self.failed = set()

    def _state(self, name):
        if name in self.models:
            return "ready"
        if name in setup_models.missing():
            return "missing"
        return "error" if name in self.failed else "not_loaded"

    def _load(self, name):
        if name not in self.models:
            if name in setup_models.missing():
                raise SpeechError(503, "voice_unavailable", "Voice models are not downloaded yet. Typing still works.")
            try:
                self.models[name] = self._create(name)
            except Exception as exc:
                self.failed.add(name)
                print(f"Could not load {name}: {type(exc).__name__}: {exc}", file=sys.stderr)
                raise SpeechError(503, "voice_unavailable", "The voice model failed to load.") from exc
        return self.models[name]


class STT(_Lazy):
    def state(self, language):
        return self._state(f"stt-{language}")

    def _create(self, name):
        from faster_whisper import WhisperModel

        return WhisperModel(str(MODELS / name), device="cpu", compute_type="int8", cpu_threads=8, local_files_only=True)

    def transcribe(self, audio: bytes, language: str) -> dict:
        from faster_whisper import decode_audio

        started = time.perf_counter()
        try:
            samples = decode_audio(io.BytesIO(audio))  # in memory only; recordings never touch the disk
        except Exception as exc:
            raise SpeechError(400, "bad_request", "Could not read that recording.") from exc
        duration = len(samples) / 16000
        if duration > MAX_SECONDS:
            raise SpeechError(422, "invalid", "Recordings can be at most 60 seconds.")
        with self.lock:
            model = self._load(f"stt-{language}")
            segments, _ = model.transcribe(samples, language=language, vad_filter=True, beam_size=1,
                                           condition_on_previous_text=False, without_timestamps=True)
            text = " ".join(s.text.strip() for s in segments).strip()
        return {"text": text, "duration_s": round(duration, 1), "took_ms": int((time.perf_counter() - started) * 1000)}


class TTS(_Lazy):
    def state(self):
        return self._state("tts")

    def _create(self, name):
        folder = MODELS / name
        sys.path.insert(0, str(folder))  # the voice ships its own runtime, pinned to one commit
        from indic_tiny_tts import TinyTTSOnnx

        voice = TinyTTSOnnx(folder, threads=4)
        # "auto" reads Tanglish words as Tamil and leaves English words as English
        voice.set_frontend({**voice.config["frontend"], "romanised": "auto"})
        return voice

    def synthesize(self, text: str, speed: float) -> bytes | None:
        import numpy as np

        text = speakable(text)
        if not text:
            return None
        with self.lock:
            voice = self._load("tts")
            samples = voice.synthesize(text, speed=speed)
        if not len(samples):
            return None
        out = io.BytesIO()
        with wave.open(out, "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(voice.sample_rate)
            f.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
        return out.getvalue()
