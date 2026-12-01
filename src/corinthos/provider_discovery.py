# SPDX-License-Identifier: MPL-2.0
"""Locate native vendor clients and public npm entrypoints without running shims."""

import hashlib
import json
import os
import shutil
from pathlib import Path

from corinthos.filesystem import plain_path
from corinthos.provider_settings import PROVIDERS

_PACKAGES = {
    "codex": ("@openai/codex",),
    "claude": ("@anthropic-ai/claude-code",),
    "gemini": ("@google/gemini-cli",),
    "grok": ("@xai-org/grok", "@xai/grok"),
}


def _native(path):
    return path.is_file() and (
        path.suffix.lower() == ".exe" if os.name == "nt" else os.access(path, os.X_OK)
    )


def _command(entrypoint):
    path = Path(entrypoint).absolute().resolve(strict=True)
    plain_path(path, file=True)
    if path.suffix.lower() in {".cmd", ".bat", ".ps1", ".sh"}:
        raise ValueError("Select a native provider executable or its public JavaScript entrypoint.")
    if path.suffix.lower() in {".js", ".mjs", ".cjs"}:
        node = shutil.which("node.exe" if os.name == "nt" else "node")
        if not node:
            raise ValueError("This provider needs an installed native Node.js runtime.")
        node = Path(node).resolve(strict=True)
        plain_path(node, file=True)
        if not _native(node):
            raise ValueError("This provider needs a native Node.js executable.")
        return path, [str(node), str(path)]
    if not _native(path):
        raise ValueError("Select a native provider executable.")
    return path, [str(path)]


def _candidate_paths(provider):
    current = Path.cwd().resolve()
    roots = []
    for value in os.environ.get("PATH", "").split(os.pathsep)[:256]:
        path = Path(value.strip('"'))
        if not path.is_absolute():
            continue
        try:
            path = path.resolve()
        except OSError:
            continue
        if path == current or current in path.parents:
            continue
        if path not in roots:
            roots.append(path)
    home = Path.home()
    roots.extend([home / ".local/bin", home / f".{provider}/bin"])
    if os.name == "nt":
        for key in ("APPDATA", "LOCALAPPDATA"):
            value = os.environ.get(key)
            if value and Path(value).is_absolute():
                roots.append(Path(value) / ("npm" if key == "APPDATA" else f"Programs/{provider}"))
    for directory in roots:
        yield directory / (provider + (".exe" if os.name == "nt" else ""))
        for package in _PACKAGES[provider]:
            base = directory / "node_modules" / package
            if provider == "codex":
                yield (
                    base
                    / "node_modules/@openai/codex-win32-x64/vendor/x86_64-pc-windows-msvc/bin/codex.exe"
                )
                yield base / "vendor/x86_64-pc-windows-msvc/bin/codex.exe"
            manifest = base / "package.json"
            if manifest.is_file():
                try:
                    plain_path(manifest, file=True)
                    if manifest.stat().st_size <= 65536:
                        value = json.loads(manifest.read_text(encoding="utf-8"))
                        entry = value.get("bin", {})
                        entry = entry.get(provider) if isinstance(entry, dict) else entry
                        if isinstance(entry, str) and len(entry) <= 512:
                            target = (base / entry).resolve()
                            if target.is_relative_to(base.resolve()):
                                yield target
                except (OSError, ValueError, TypeError):
                    pass
            if provider == "gemini":
                yield base / "dist/index.js"
            if provider == "claude":
                yield base / "cli.js"
    if provider == "codex":
        extensions = home / ".vscode/extensions"
        if extensions.is_dir():
            for entry in sorted(extensions.glob("openai.chatgpt-*"), reverse=True)[:32]:
                yield entry / "bin/windows-x86_64/codex.exe"


def discover(provider, manual_path=None):
    if provider not in PROVIDERS:
        raise ValueError("Select Claude, Codex, Gemini or Grok.")
    candidates = [Path(manual_path)] if manual_path else _candidate_paths(provider)
    for candidate in candidates:
        try:
            path, command = _command(candidate)
            identities = []
            for name in command:
                info = Path(name).stat()
                identities.append((name, info.st_size, info.st_mtime_ns, info.st_ino))
            return {
                "provider": provider,
                "installed": True,
                "entrypoint": str(path),
                "command": command,
                "identity": hashlib.sha256(json.dumps(identities).encode()).hexdigest(),
                "error": None,
            }
        except (OSError, ValueError):
            if manual_path:
                raise
    return {
        "provider": provider,
        "installed": False,
        "entrypoint": None,
        "command": None,
        "identity": None,
        "error": "Install this provider or use Select Path.",
    }
