"""Run local security tools with fixed argv and parse their output.

Tools are never auto-installed and rules are never downloaded silently: a
missing tool or missing rule file is reported back as a result, not bypassed.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from collections.abc import Callable

TOOL_NAMES = ("nmap", "semgrep", "trivy", "yara", "zap")
_HOST_TOOLS = {"nmap"}
_SEVERITY_MAP = {
    "ERROR": "HIGH", "WARNING": "MEDIUM", "INFO": "LOW",
    "CRITICAL": "CRITICAL", "HIGH": "HIGH", "MEDIUM": "MEDIUM",
    "LOW": "LOW", "UNKNOWN": "INFO",
}
_NMAP_LINE = re.compile(r"^(\d+)/(tcp|udp)\s+open", re.IGNORECASE)


def _default_runner(argv: list[str], timeout: int):
    return subprocess.run(
        argv, capture_output=True, text=True, errors="replace", timeout=timeout,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _empty(tool: str, status: str, detail: str = "") -> dict:
    return {"tool": tool, "status": status, "detail": detail, "findings": []}


def parse_nmap(text: str) -> list[dict]:
    findings = []
    for line in str(text or "").splitlines():
        match = _NMAP_LINE.match(line.strip())
        if not match:
            continue
        findings.append({"port": int(match.group(1)),
                         "protocol": match.group(2).casefold(),
                         "state": "open", "severity": "INFO",
                         "title": f"{match.group(1)}/{match.group(2)} open"})
    return findings


def parse_semgrep(payload: str) -> list[dict]:
    data = json.loads(payload)
    findings = []
    for row in data.get("results") or []:
        extra = row.get("extra") or {}
        severity = _SEVERITY_MAP.get(str(extra.get("severity") or "").upper(), "MEDIUM")
        findings.append({
            "rule": str(row.get("check_id") or ""),
            "path": str(row.get("path") or ""),
            "line": int((row.get("start") or {}).get("line") or 0),
            "message": str(extra.get("message") or "")[:300],
            "severity": severity,
        })
    return findings


def parse_trivy(payload: str) -> list[dict]:
    data = json.loads(payload)
    findings = []
    for result in data.get("Results") or []:
        for row in result.get("Vulnerabilities") or []:
            findings.append({
                "id": str(row.get("VulnerabilityID") or ""),
                "package": str(row.get("PkgName") or ""),
                "severity": _SEVERITY_MAP.get(
                    str(row.get("Severity") or "").upper(), "MEDIUM"),
                "installed": str(row.get("InstalledVersion") or ""),
                "fixed": str(row.get("FixedVersion") or ""),
            })
    return findings


def parse_yara(text: str) -> list[dict]:
    findings = []
    for line in str(text or "").splitlines():
        parts = line.strip().split(maxsplit=1)
        if len(parts) != 2:
            continue
        findings.append({"rule": parts[0], "path": parts[1],
                         "severity": "HIGH", "verified": True})
    return findings


def run_tool(tool: str, target: str, *, config: str | None = None,
             runner: Callable | None = None, timeout: int = 120) -> dict:
    name = str(tool or "").strip().casefold()
    if name not in TOOL_NAMES:
        raise ValueError(f"Unknown assessment tool: {tool}")
    if name == "zap":
        return _empty(name, "error",
                      "OWASP ZAP requires a running ZAP instance and is not "
                      "available as a local command in this build; use the ZAP "
                      "API or zap-cli separately")
    if name in {"semgrep", "yara"} and not config:
        return _empty(name, "error",
                      f"{name} requires a local rules path (config); rules are "
                      "never downloaded automatically")
    # An injected runner means the caller supplies execution (tests, remote
    # ZAP gateways), so PATH lookup only applies to real subprocess runs.
    executable = shutil.which(name) if runner is None else name
    if executable is None:
        return _empty(name, "missing",
                      f"{name} is not installed or not on PATH; install it and rerun")
    if name == "nmap":
        argv = [executable, "-sT", "--top-ports", "64", "-T3", target]
    elif name == "semgrep":
        argv = [executable, "--json", "--quiet", "--config", str(config), target]
    elif name == "trivy":
        argv = [executable, "fs", "--format", "json", "--quiet", target]
    else:  # yara
        argv = [executable, "-r", str(config), target]
    run = runner or _default_runner
    try:
        completed = run(argv, timeout)
    except subprocess.TimeoutExpired:
        return _empty(name, "error", f"{name} timed out after {timeout} seconds")
    except FileNotFoundError:
        return _empty(name, "missing",
                      f"{name} disappeared from PATH; install it and rerun")
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()[:300]
        return _empty(name, "error", f"{name} failed: {detail}")
    try:
        if name == "nmap":
            findings = parse_nmap(completed.stdout)
        elif name == "semgrep":
            findings = parse_semgrep(completed.stdout)
        elif name == "trivy":
            findings = parse_trivy(completed.stdout)
        else:
            findings = parse_yara(completed.stdout)
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        return _empty(name, "error", f"Could not parse {name} output: {exc}")
    detail = ""
    if name == "trivy":
        detail = "trivy may download its vulnerability database on first run"
    return {"tool": name, "status": "ok", "detail": detail, "findings": findings}
