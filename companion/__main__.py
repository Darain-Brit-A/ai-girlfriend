import os
import shutil
import socket
import subprocess
import threading
import time
import webbrowser

import httpx

from . import setup_models
from .config import DATA, DB_PATH, HOST, MODELS, OLLAMA_URL, PORT, VOICE_MODELS

URL = f"http://{HOST}:{PORT}"


def ollama_up() -> bool:
    try:
        return httpx.get(f"{OLLAMA_URL}/api/version", timeout=2, trust_env=False).is_success
    except httpx.HTTPError:
        return False


def ask(question: str) -> bool:
    try:
        return input(f"{question} [y/N] ").strip().lower() == "y"
    except EOFError:
        return False


def prepare(model: str):
    if not ollama_up():
        if shutil.which("ollama"):
            subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for _ in range(20):
                time.sleep(0.5)
                if ollama_up():
                    break
        if not ollama_up():
            print("Ollama is not running. Install it from https://ollama.com and start it. The app will still open.")
    if ollama_up():
        names = [m["name"] for m in httpx.get(f"{OLLAMA_URL}/api/tags", timeout=5, trust_env=False).json()["models"]]
        if model not in names and ask(f"The chat model {model} (several GB) is missing. Download it now?"):
            subprocess.run(["ollama", "pull", model], check=False)
    missing = setup_models.missing()
    if missing:
        sizes = ", ".join(f"{n} {VOICE_MODELS[n][2]}" for n in missing)
        if ask(f"Voice models are missing ({sizes}). Download them now?"):
            for name in missing:
                setup_models.download(name)


def warm_up(settings, stt, tts):
    """Run each model once so the first turn is not late; the first transcription took minutes here."""
    missing = setup_models.missing()
    language = settings["mic_language"]
    if "tts" not in missing:
        try:
            sample = tts.synthesize("வணக்கம், எப்படி இருக்க?", 1.0)
            if f"stt-{language}" not in missing:
                stt.transcribe(sample, language)  # loading alone is not enough, it has to decode once
        except Exception as exc:  # voice is optional; the chat model must still load
            print(f"Voice warm-up failed: {exc}")
    try:
        # an empty chat only loads the model; num_ctx must match llm.py or Ollama reloads it
        httpx.post(f"{OLLAMA_URL}/api/chat", timeout=600, trust_env=False,
                   json={"model": settings["model"], "messages": [], "keep_alive": "30m", "options": {"num_ctx": 8192}})
    except httpx.HTTPError:
        pass
    print("Ready to talk.")


def open_when_ready():
    for _ in range(100):
        with socket.socket() as s:
            if s.connect_ex((HOST, PORT)) == 0:
                webbrowser.open(URL)
                return
        time.sleep(0.2)


def full_speed():
    """Windows throttles background processes (EcoQoS), which made speech about 40x slower here."""
    if os.name != "nt":
        return
    import ctypes
    from ctypes import wintypes

    class PowerThrottling(ctypes.Structure):
        _fields_ = [("version", wintypes.ULONG), ("control_mask", wintypes.ULONG), ("state_mask", wintypes.ULONG)]

    kernel32 = ctypes.windll.kernel32
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    state = PowerThrottling(1, 1, 0)  # control execution speed: throttling off
    kernel32.SetProcessInformation(kernel32.GetCurrentProcess(), 4, ctypes.byref(state), ctypes.sizeof(state))


def main():
    full_speed()
    with socket.socket() as s:
        busy = s.connect_ex((HOST, PORT)) == 0
    if busy:
        try:
            ours = "ollama" in httpx.get(f"{URL}/api/health", timeout=10, trust_env=False).json()
        except (httpx.HTTPError, ValueError):
            ours = False
        if ours:
            webbrowser.open(URL)
            return
        raise SystemExit(f"Port {PORT} is used by another program.")

    DATA.mkdir(exist_ok=True)
    MODELS.mkdir(exist_ok=True)

    from .db import DB

    db = DB(DB_PATH)
    prepare(db.get("settings")["model"])
    import uvicorn

    from .app import create_app
    from .llm import Ollama
    from .speech import STT, TTS

    stt, tts = STT(), TTS()
    threading.Thread(target=warm_up, args=(db.get("settings"), stt, tts), daemon=True).start()
    app = create_app(db, Ollama(), stt, tts)
    threading.Thread(target=open_when_ready, daemon=True).start()
    print(f"Open {URL}  (press Ctrl+C to stop)")
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
