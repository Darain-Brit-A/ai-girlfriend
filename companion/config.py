from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
MODELS = ROOT / "models"
STATIC = Path(__file__).parent / "static"
DB_PATH = DATA / "companion.db"

HOST, PORT = "127.0.0.1", 8765
ALLOWED_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_MODEL = "gemma4:e4b-it-qat"

# name -> (Hugging Face repo, pinned commit, approximate size)
VOICE_MODELS = {
    "stt-ta": ("mohankumars26/whisper-tamil-medium-ct2", "d924de7965242165af8621e6e5bf8515aed7169a", "775 MB"),
    "stt-en": ("Systran/faster-whisper-small", "536b0662742c02347bc0e980a01041f333bce120", "484 MB"),
    "tts": ("sulabhkatiyar/indic-tiny-tts-tamil", "17681b67fe591d4594a9d2da2efe116ce49575fd", "91 MB"),
}
