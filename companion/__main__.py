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


def open_when_ready():
    for _ in range(100):
        with socket.socket() as s:
            if s.connect_ex((HOST, PORT)) == 0:
                webbrowser.open(URL)
                return
        time.sleep(0.2)


def main():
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
    # from here on the app only talks to the local Ollama
    os.environ["HF_HUB_OFFLINE"] = "1"

    import uvicorn

    from .app import create_app
    from .llm import Ollama
    from .speech import STT, TTS

    app = create_app(db, Ollama(), STT(), TTS())
    threading.Thread(target=open_when_ready, daemon=True).start()
    print(f"Open {URL}  (press Ctrl+C to stop)")
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
