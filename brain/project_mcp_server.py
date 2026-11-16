"""Read-only, repository-scoped MCP tools for Diya's own project code."""
from __future__ import annotations

import ast
import logging
import re
from pathlib import Path

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from brain.config import PROJECT_ROOT

_ALLOWED_SUFFIXES = {
    ".py", ".dart", ".js", ".ts", ".html", ".css", ".yaml", ".yml",
    ".toml", ".md", ".bat", ".ps1", ".json", ".lock", ".xml",
    ".gradle", ".kt", ".java", ".h", ".hpp", ".c", ".cc", ".cpp",
}
_ALLOWED_ROOT_FILES = {
    "README.md", "pyproject.toml", "uv.lock", "compose.yaml", "run_diya.bat",
    ".env.example",
}
_ALLOWED_RELATIVE_FILES = {
    "flutter_frontend/pubspec.yaml", "flutter_frontend/pubspec.lock",
}
_ALLOWED_DIRS = {
    "brain", "scripts", "docs", "tests", "flutter_frontend/lib",
    "flutter_frontend/packages",
}
_INVENTORY_SUFFIXES = _ALLOWED_SUFFIXES - {".lock"}
_IGNORED_PARTS = {
    ".git", ".venv", ".env", "node_modules", "build", "dist", "__pycache__",
    ".pytest_cache", ".pytest-tmp", ".pytest-verify-20261022", "data", "storage",
    "sie-main",
}
_mcp = MCPServer(
    "diya-project-inspector",
    title="Diya Project Inspector",
    description="Read-only search and file reading for Diya's source code and project docs.",
    instructions=(
        "Use project_search and project_read to inspect the actual Diya source before "
        "answering questions about implementation, file locations, or code changes. "
        "Use project_chat_flow for questions about which files handle chat requests or "
        "how a chat request travels through the API, engine, and front end. Cite only "
        "paths and line numbers returned by these tools; never infer a file path from its name. "
        "This server is read-only and intentionally excludes personal data, runtime "
        "storage, environment secrets, dependencies, and build output."
    ),
    version="0.1.0",
)


def _within_scope(path: Path) -> bool:
    try:
        relative = path.resolve().relative_to(PROJECT_ROOT.resolve())
    except (OSError, ValueError):
        return False
    parts = relative.parts
    if not parts or any(part.casefold() in _IGNORED_PARTS for part in parts):
        return False
    if relative.as_posix() in _ALLOWED_RELATIVE_FILES:
        return True
    if relative.parent == Path("."):
        return relative.name in _ALLOWED_ROOT_FILES
    return any(
        relative == Path(directory) or Path(directory) in relative.parents
        for directory in _ALLOWED_DIRS
    ) and path.suffix.casefold() in _ALLOWED_SUFFIXES


def _resolve_project_file(relative_path: str) -> Path:
    candidate = (PROJECT_ROOT / relative_path).resolve()
    if not _within_scope(candidate) or not candidate.is_file():
        raise ToolError(
            "That path is outside the read-only source scope or is not an allowed file. "
            "Use project_search to find source files under brain, scripts, docs, tests, "
            "or flutter_frontend/lib."
        )
    return candidate


def _source_files():
    for directory in sorted(_ALLOWED_DIRS):
        base = PROJECT_ROOT / directory
        if not base.is_dir():
            continue
        for path in base.rglob("*"):
            if (path.is_file() and path.suffix.casefold() in _ALLOWED_SUFFIXES
                    and _within_scope(path)):
                try:
                    if path.stat().st_size <= 1_000_000:
                        yield path
                except OSError:
                    continue
    for name in sorted(_ALLOWED_ROOT_FILES):
        path = PROJECT_ROOT / name
        if path.is_file() and _within_scope(path):
            yield path


def build_project_inventory(max_files: int = 40) -> dict:
    """Scan allowed Diya source files and list their key components and symbols.

    Use for requests to self-scan the codebase, report what files/features it has,
    or recommend a next improvement based on the current implementation.
    """
    if not 1 <= max_files <= 60:
        raise ToolError("max_files must be from 1 to 60.")

    preferred = [
        "README.md", "pyproject.toml", "brain/api.py", "brain/engine.py",
        "brain/persona.py", "brain/project_mcp_server.py",
        "brain/sequential_thinking.py", "brain/ollama_client.py",
        "brain/ingest.py", "brain/storage.py", "brain/memory.py",
        "brain/reminders.py", "brain/caretaker.py", "brain/integrations.py",
        "brain/static/app.js", "brain/static/index.html",
        "flutter_frontend/lib/main.dart",
        "flutter_frontend/lib/src/state/chat_controller.dart",
        "flutter_frontend/lib/api_client.dart",
    ]
    candidates = [path for path in _source_files()
                  if path.suffix.casefold() in _INVENTORY_SUFFIXES]
    by_relative = {path.relative_to(PROJECT_ROOT).as_posix(): path
                   for path in candidates}
    ordered = [by_relative[name] for name in preferred if name in by_relative]
    preferred_set = set(preferred)
    ordered.extend(path for name, path in sorted(by_relative.items())
                   if name not in preferred_set)
    inventory = []
    for path in ordered[:max_files]:
        relative = path.relative_to(PROJECT_ROOT).as_posix()
        try:
            source = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        summary, symbols = _summarize_source(path, source)
        inventory.append({
            "path": relative,
            "kind": path.suffix.casefold().lstrip("."),
            "lines": len(source.splitlines()),
            "summary": summary,
            "components": symbols,
        })
    return {
        "scope": "Read-only source and documentation scope; secrets, personal data, runtime storage, dependencies, and build output are excluded.",
        "file_count": len(ordered),
        "files_returned": len(inventory),
        "truncated": len(ordered) > len(inventory),
        "files": inventory,
    }


@_mcp.tool()
async def project_inventory(max_files: int = 40) -> dict:
    """MCP wrapper for Diya's read-only source inventory."""
    return build_project_inventory(max_files)


def _summarize_source(path: Path, source: str) -> tuple[str, list[str]]:
    """Extract short, factual module summaries and top-level symbols."""
    symbols: list[str] = []
    summary = ""
    if path.suffix.casefold() == ".py":
        try:
            tree = ast.parse(source)
        except SyntaxError:
            tree = None
        if tree is not None:
            doc = ast.get_docstring(tree) or ""
            summary = re.split(r"(?<=[.!?])\s+", doc.strip(), maxsplit=1)[0][:150]
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    symbols.append(node.name)
    if not summary:
        for line in source.splitlines()[:8]:
            cleaned = re.sub(r"^\s*(?:#|//|/\*+|\*|<!--)\s*", "", line).strip()
            if cleaned and not cleaned.startswith(("import ", "from ", "package ")):
                summary = cleaned[:150]
                break
    if not symbols:
        patterns = (
            r"^\s*(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)",
            r"^\s*(?:async\s+)?function\s+([A-Za-z_$][\w$]*)",
            r"^\s*(?:Future(?:<[^>]+>)?|void|String|int|bool|Widget|Map<[^>]+>)\s+([A-Za-z_$][\w$]*)\s*\(",
            r"^\s*(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?\(",
        )
        for line in source.splitlines():
            for expression in patterns:
                found = re.search(expression, line)
                if found:
                    symbols.append(found.group(1))
                    break
    return summary, list(dict.fromkeys(symbols))[:6]


def search_project(query: str, max_results: int = 8) -> dict:
    """Search Diya source and project docs; returns matching relative paths and lines."""
    query = query.strip()
    if not query or len(query) > 200:
        raise ToolError("Search query must contain 1–200 characters.")
    if not 1 <= max_results <= 20:
        raise ToolError("max_results must be from 1 to 20.")

    terms = [term.casefold() for term in re.findall(r"[\w./-]+", query) if len(term) > 1]
    matches = []
    for path in _source_files():
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        path_matches = []
        score = sum(path.name.casefold().count(term) for term in terms)
        for number, line in enumerate(lines, 1):
            folded = line.casefold()
            hits = sum(folded.count(term) for term in terms)
            if hits:
                score += hits
                path_matches.append({"line": number, "text": line[:400]})
                if len(path_matches) >= 3:
                    break
        if path_matches:
            matches.append({
                "path": path.relative_to(PROJECT_ROOT).as_posix(),
                "matches": path_matches,
                "relevance": score,
            })
    matches.sort(key=lambda item: (-item["relevance"], item["path"]))
    matches = matches[:max_results]
    return {"query": query, "matches": matches, "match_count": len(matches)}


@_mcp.tool()
async def project_search(query: str, max_results: int = 8) -> dict:
    """MCP wrapper for read-only source search."""
    return search_project(query, max_results)


def read_project_file(path: str, start_line: int = 1, end_line: int = 180) -> dict:
    """Read numbered lines from an allowed Diya source or documentation file."""
    if not 1 <= start_line <= 1_000_000:
        raise ToolError("start_line must be a positive line number.")
    if end_line < start_line or end_line - start_line > 300:
        raise ToolError("Read at most 301 lines at a time and keep end_line >= start_line.")
    file_path = _resolve_project_file(path)
    try:
        lines = file_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        raise ToolError("Could not read that project file.") from exc
    selected = [f"{number}: {line}" for number, line in
                enumerate(lines[start_line - 1:end_line], start_line)]
    return {
        "path": file_path.relative_to(PROJECT_ROOT).as_posix(),
        "start_line": start_line,
        "end_line": min(end_line, len(lines)),
        "total_lines": len(lines),
        "content": "\n".join(selected),
    }


@_mcp.tool()
async def project_read(path: str, start_line: int = 1, end_line: int = 180) -> dict:
    """MCP wrapper for reading numbered lines from allowed source files."""
    return read_project_file(path, start_line, end_line)


def inspect_project_chat_flow() -> dict:
    """Inspect the verified Flutter-to-Ollama streaming request path."""
    patterns = {
        "flutter_frontend/lib/src/state/chat_controller.dart": (
            "Flutter chat controller", [
                r'^\s*Future<void> send\(String question\)', r'client\.queryStream\(',
            ]),
        "flutter_frontend/lib/api_client.dart": (
            "Flutter HTTP client", [r"http\.Request\('POST', _uri\('/query/stream'\)"]),
        "brain/api.py": ("FastAPI streaming endpoint", [
            r'@app\.post\("/query/stream"\)', r'^\s*def query_stream\(req:',
            r'stream_engine\.query_stream\(req\.question',
        ]),
        "brain/engine.py": ("Chat engine", [
            r'^\s*def query_stream\(', r'chat_with_sequential_thinking\(',
            r'self\._client\.chat_stream\(',
        ]),
        "brain/sequential_thinking.py": ("Source-grounded project answer path", [
            r'^def _chat_with_project_chat_flow\(',
            r'^\s*return client\.chat\(working, keep_alive=keep_alive\)',
        ]),
        "brain/ollama_client.py": ("Ollama HTTP client", [
            r'r = c\.post\(f"\{self\._base\}/api/chat", json=payload\)',
            r'with c\.stream\("POST", f"\{self\._base\}/api/chat"',
        ]),
    }
    evidence = []
    for relative_path, (stage, expressions) in patterns.items():
        file_path = _resolve_project_file(relative_path)
        compiled = [re.compile(expression) for expression in expressions]
        try:
            lines = file_path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError as exc:
            raise ToolError(f"Could not inspect {relative_path}.") from exc
        for line_number, line in enumerate(lines, 1):
            if any(pattern.search(line) for pattern in compiled):
                evidence.append({
                    "stage": stage,
                    "path": relative_path,
                    "line": line_number,
                    "code": line.strip()[:300],
                })
    return {
        "purpose": "Verified Flutter chat streaming route from the controller through FastAPI and the engine to Ollama.",
        "evidence": evidence,
    }


@_mcp.tool()
async def project_chat_flow() -> dict:
    """MCP wrapper for inspecting verified chat request entry points."""
    return inspect_project_chat_flow()


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    _mcp.run()


if __name__ == "__main__":
    main()
