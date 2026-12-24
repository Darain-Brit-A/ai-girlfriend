"""Download the pinned voice models: python -m companion.setup_models"""
from huggingface_hub import snapshot_download

from .config import MODELS, VOICE_MODELS


def missing() -> list[str]:
    return [name for name in VOICE_MODELS if not (MODELS / name / ".complete").exists()]


def download(name: str) -> None:
    repo, commit, _ = VOICE_MODELS[name]
    target = MODELS / name
    snapshot_download(repo, revision=commit, local_dir=target)
    (target / ".complete").write_text(commit)


if __name__ == "__main__":
    for name in missing():
        print(f"Downloading {name} ({VOICE_MODELS[name][2]})")
        download(name)
    print("Voice models are ready.")
