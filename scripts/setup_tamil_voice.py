"""Download a Tamil Piper voice and its metadata into local model storage."""
import argparse
import shutil

from brain.config import PROJECT_ROOT


VOICES = {
    "female": "tinisoft/piper-ta_IN-rasa_female-medium",
    "male": "tinisoft/piper-ta_IN-rasa_male-medium",
}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Download a Tamil Piper voice (CC-BY-4.0) for offline use")
    parser.add_argument("--voice", choices=VOICES, default="female")
    args = parser.parse_args()
    try:
        from huggingface_hub import hf_hub_download
    except ImportError as exc:
        parser.error(
            "huggingface_hub is required. Run uv sync --extra voice-assets first.")
        raise exc

    repo = VOICES[args.voice]
    stem = repo.rsplit("/", 1)[-1].removeprefix("piper-")
    output_dir = PROJECT_ROOT / "storage" / "models" / "piper"
    output_dir.mkdir(parents=True, exist_ok=True)
    for filename in (f"{stem}.onnx", f"{stem}.onnx.json"):
        source = hf_hub_download(repo_id=repo, filename=filename)
        destination = output_dir / filename
        shutil.copy2(source, destination)
        if destination.stat().st_size == 0:
            raise SystemExit(f"Downloaded an empty voice file: {destination}")
        print(f"Ready: {destination} ({destination.stat().st_size:,} bytes)")
    print(f"Set BRAIN_PIPER_TAMIL_VOICE={stem} in .env and restart Diya.")
    print("Voice license: CC-BY-4.0. See docs/voice-models.md for attribution.")


if __name__ == "__main__":
    main()
