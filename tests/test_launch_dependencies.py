from pathlib import Path


def test_windows_launcher_keeps_cuda_pytorch_extra_enabled():
    launcher = Path(__file__).resolve().parents[1] / "run_diya.bat"
    contents = launcher.read_text(encoding="utf-8")

    sync_commands = [line.strip() for line in contents.splitlines()
                     if line.strip().lower().startswith("uv sync")]

    assert len(sync_commands) == 2
    assert all("--extra pytorch-cu128" in command for command in sync_commands)
    assert "uv sync --extra whisper --extra pytorch-cu128" in sync_commands
