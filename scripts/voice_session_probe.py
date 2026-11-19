"""Measure one streaming voice turn over WS /voice/session.

Streams a 16 kHz mono PCM16 WAV (plus appended silence so the server's
endpointer closes the turn) and prints the ``final`` event timings, which are
recorded in docs/voice-latency.md.

Example (cmd.exe):
    uv run python scripts\\voice_session_probe.py --wav question.wav
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import wave
from pathlib import Path

import httpx
from websockets.asyncio.client import connect

FRAME_SAMPLES = 320  # 20 ms at 16 kHz
SAMPLE_RATE = 16000


def load_pcm(path: Path) -> bytes:
    with wave.open(str(path), "rb") as wav:
        if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (
            1, 2, SAMPLE_RATE,
        ):
            raise SystemExit(
                f"{path} must be 16 kHz mono 16-bit PCM; got "
                f"{wav.getframerate()} Hz, {wav.getnchannels()} channel(s), "
                f"{wav.getsampwidth() * 8}-bit."
            )
        return wav.readframes(wav.getnframes())


async def run(base: str, user: str, password: str, pcm: bytes) -> dict:
    auth = httpx.BasicAuth(user, password)
    async with httpx.AsyncClient(auth=auth, timeout=15) as client:
        response = await client.post(f"{base}/voice/session/token")
        response.raise_for_status()
        token = response.json()["token"]
    url = base.replace("http://", "ws://").replace("https://", "wss://")
    final: dict = {}
    started = time.perf_counter()

    async with connect(f"{url}/voice/session?token={token}", max_size=None) as ws:
        await ws.send(json.dumps({
            "type": "hello", "language": "en",
            "wake": False, "hands_free": False,
        }))
        turn_started = False

        async def receive() -> dict:
            nonlocal turn_started
            while True:
                raw = await ws.recv()
                if isinstance(raw, bytes):
                    continue
                event = json.loads(raw)
                kind = event.get("type")
                if kind == "ready":
                    print("ready")
                elif kind == "status":
                    print(f"status: {event.get('text')}")
                    if event.get("text") in {"listening", "wake_listening"}:
                        turn_started = True
                elif kind == "transcript":
                    print(f"transcript: {event.get('text')!r}")
                elif kind == "audio":
                    print(f"audio chunk after {time.perf_counter() - started:.2f}s")
                elif kind == "final":
                    return event
                elif kind in {"error", "speech_error"}:
                    raise SystemExit(f"{kind}: {event.get('detail')}")

        receiver = asyncio.create_task(receive())
        speak = pcm + bytes(2 * SAMPLE_RATE * 2)  # 2 s of silence
        for offset in range(0, len(speak), FRAME_SAMPLES * 2):
            while not turn_started:
                await asyncio.sleep(0.01)
            await ws.send(speak[offset:offset + FRAME_SAMPLES * 2])
            await asyncio.sleep(FRAME_SAMPLES / SAMPLE_RATE)
        final = await asyncio.wait_for(receiver, timeout=120)
    print(json.dumps(final, indent=2))
    return final


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wav", required=True, type=Path)
    parser.add_argument("--base", default="http://127.0.0.1:8400")
    parser.add_argument("--user", default="admin")
    parser.add_argument("--password", required=True)
    args = parser.parse_args()
    pcm = load_pcm(args.wav)
    try:
        asyncio.run(run(args.base.rstrip("/"), args.user, args.password, pcm))
    except (OSError, httpx.HTTPError, ValueError) as error:
        print(f"probe failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
