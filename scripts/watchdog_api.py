"""Keep Diya's API available after unexpected process exits."""

from __future__ import annotations

import subprocess
import sys
import time
import ipaddress
from datetime import datetime

from brain.config import get_settings


def log(message: str) -> None:
    timestamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
    print(f"[{timestamp}] {message}", flush=True)


def main() -> int:
    try:
        loopback_only = ipaddress.ip_address(get_settings().api_host).is_loopback
    except ValueError:
        loopback_only = False
    if not loopback_only:
        log("Refusing to start: BRAIN_API_HOST must be a loopback address for HTTP Basic Auth.")
        return 1
    delay = 2
    while True:
        started = time.monotonic()
        log("Starting Diya API.")
        process = subprocess.Popen([sys.executable, "-m", "brain.api"])
        try:
            exit_code = process.wait()
        except KeyboardInterrupt:
            log("Watchdog stopped by user; stopping Diya API.")
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            return 0

        if exit_code == 0:
            log("Diya API stopped normally; watchdog exiting.")
            return 0

        uptime = time.monotonic() - started
        if uptime >= 600:
            delay = 2
        log(f"Diya API exited with code {exit_code}; restarting in {delay} seconds.")
        time.sleep(delay)
        delay = min(delay * 2, 60)


if __name__ == "__main__":
    raise SystemExit(main())
