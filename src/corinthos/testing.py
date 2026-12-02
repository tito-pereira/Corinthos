# SPDX-License-Identifier: MPL-2.0
"""Managed test definitions, explicit CI export and real bounded check execution."""

import re
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import CancelledError
from pathlib import Path, PurePosixPath

from corinthos.engine.execution_context import new_id
from corinthos.engine.store import EngineStore, now
from corinthos.filesystem import atomic_json, plain_path, read_json
from corinthos.process_control import start_process
from corinthos.providers import validate_command


def _configuration(root):
    store = EngineStore(root)
    return store, store.root / "testing/checks.json"


def checks(root):
    _, path = _configuration(root)
    value = read_json(path, {"checks": []})
    rows = value.get("checks") if isinstance(value, dict) else None
    if not isinstance(rows, list) or len(rows) > 100:
        raise ValueError("Supply a bounded testing/checks.json checks list.")
    seen = set()
    for row in rows:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("name"), str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", row["name"])
        ):
            raise ValueError("Each check needs a bounded name and native command vector.")
        if row["name"] in seen:
            raise ValueError("Testing check names must be unique.")
        seen.add(row["name"])
        validate_command(row.get("command"))
    return rows


def set_check(root, name, command):
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", name):
        raise ValueError("Use a short check name containing letters, digits, dash or underscore.")
    validate_command(command)
    _, path = _configuration(root)
    rows = [row for row in checks(root) if row["name"] != name]
    rows.append({"name": name, "command": command})
    atomic_json(path, {"checks": rows})
    return {"checks": rows}


def remove_check(root, name):
    _, path = _configuration(root)
    rows = [row for row in checks(root) if row["name"] != name]
    atomic_json(path, {"checks": rows})
    return {"checks": rows}


def run_checks(root, *, worktree=None, cancelled=lambda: False, timeout=3600, owner_fd=None):
    store, _ = _configuration(root)
    source = Path(worktree) if worktree else store.source_root
    plain_path(source)
    allowed = {
        store.source_root.resolve(),
        *(Path(row["worktree"]).resolve() for row in store.list("group")),
    }
    with store.connect() as db:
        if db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='engine_integrations'"
        ).fetchone():
            allowed.update(
                Path(row[0]).resolve()
                for row in db.execute(
                    "SELECT worktree FROM engine_integrations WHERE worktree != ''"
                )
            )
    if source.resolve() not in allowed:
        raise ValueError(
            "Checks must run against the registered repository or a bound group worktree."
        )
    rows = checks(root)
    result = {"status": "blocked", "worktree": str(source), "checks": [], "created_at": now()}
    if not rows:
        result["reason"] = "No checks configured in testing/checks.json."
        return result
    if not isinstance(timeout, (int, float)) or not 0 < timeout <= 86400:
        raise ValueError("Use a bounded positive check timeout.")
    output_root = store.root / "agents/testing" if store.managed else store.base / "testing"
    output_root.mkdir(parents=True, exist_ok=True)
    result["status"] = "success"
    for row in rows:
        command = validate_command(row["command"])
        started = time.monotonic()
        with tempfile.TemporaryFile() as output:
            managed = start_process(
                command,
                cwd=source,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                owner_fd=owner_fd,
            )
            try:
                while managed.process.poll() is None:
                    if cancelled():
                        raise CancelledError("Project validation cancelled.")
                    if time.monotonic() - started > timeout:
                        raise TimeoutError("Project validation timed out.")
                    if output.tell() > 2_000_000:
                        raise ValueError("Project validation output exceeds the supported limit.")
                    time.sleep(0.02)
            finally:
                if not managed.finish():
                    raise RuntimeError("Validation descendants could not be confirmed stopped.")
            output.seek(0)
            data = output.read(2_000_001)
            if len(data) > 2_000_000:
                raise ValueError("Project validation output exceeds the supported limit.")
        log = output_root / (new_id() + ".log")
        log.write_bytes(data)
        result["checks"].append(
            {
                "name": row["name"],
                "command": command,
                "returncode": managed.returncode,
                "log": str(log),
                "elapsed_seconds": time.monotonic() - started,
            }
        )
        if managed.returncode != 0:
            result["status"] = "changes-needed"
    return result


def sync_ci(root, paths):
    store, _ = _configuration(root)
    if not store.repository:
        raise ValueError("Register a repository before exporting CI definitions.")
    if not isinstance(paths, list) or not paths or len(paths) > 100:
        raise ValueError("Select the managed testing files to synchronize explicitly.")
    copies = []
    for name in paths:
        if not isinstance(name, str):
            raise ValueError("Select relative CI definition paths.")
        relative = PurePosixPath(name)
        if (
            relative.is_absolute()
            or ".." in relative.parts
            or "\\" in name
            or ":" in name
            or not name.startswith((".github/workflows/", "tests/corinthos/"))
        ):
            raise ValueError(
                "Export only relative .github/workflows/ or tests/corinthos/ definitions."
            )
        source, target = store.root / "testing" / name, store.source_root / name
        plain_path(source, file=True)
        plain_path(target, file=True)
        if not source.is_file() or source.stat().st_size > 1_000_000:
            raise ValueError("Select an existing bounded testing definition.")
        if target.exists() and target.read_bytes() != source.read_bytes():
            raise ValueError(
                "Existing repository definition differs; preserve it and resolve explicitly."
            )
        copies.append((name, source, target))
    for _, source, target in copies:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    return {"paths": [name for name, _, _ in copies]}
