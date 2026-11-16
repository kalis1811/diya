"""Download a multilingual Faster-Whisper model for local offline use."""
from __future__ import annotations

import argparse
from pathlib import Path

from brain.config import PROJECT_ROOT

MODELS = {
    "tiny": "Systran/faster-whisper-tiny",
    "base": "Systran/faster-whisper-base",
    "small": "Systran/faster-whisper-small",
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=sorted(MODELS), default="small")
    args = parser.parse_args()
    try:
        from huggingface_hub import snapshot_download
    except ImportError:
        print("Install the optional recognizer first: uv sync --extra whisper")
        return 1

    target = PROJECT_ROOT / "storage" / "models" / "whisper" / args.model
    target.mkdir(parents=True, exist_ok=True)
    try:
        snapshot_download(repo_id=MODELS[args.model], local_dir=str(target))
    except Exception as exc:
        print(f"Could not download {MODELS[args.model]}: {type(exc).__name__}: {exc}")
        return 1
    if not (target / "model.bin").is_file():
        print(f"The downloaded model is incomplete: {target / 'model.bin'} is missing")
        return 1
    print(f"Ready for offline use: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
