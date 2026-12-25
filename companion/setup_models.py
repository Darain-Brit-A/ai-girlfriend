"""Download the pinned voice models: python -m companion.setup_models"""
from huggingface_hub import snapshot_download

from .config import MODELS, VOICE_MODELS


def missing() -> list[str]:
    """Models that are absent, or were downloaded at another commit than the one pinned now."""
    out = []
    for name, (_, commit, _) in VOICE_MODELS.items():
        marker = MODELS / name / ".complete"
        if not marker.exists() or marker.read_text().strip() != commit:
            out.append(name)
    return out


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
