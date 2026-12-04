# SPDX-License-Identifier: MPL-2.0
"""Run pinned Graphify commands against isolated, complete source generations."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

from corinthos.core_tooling.guidance import ToolingError
from corinthos.filesystem import atomic_json, file_lock, plain_path, read_json
from corinthos.process_control import start_process

GRAPHIFY_VERSION = "0.9.102"
_IGNORED = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "target",
    "dist",
    "build",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".cache",
    ".corinthos",
    "context_agents",
    "task_agents",
    "graphify-out",
}
_ENVIRONMENT = {
    "PATH",
    "PATHEXT",
    "SYSTEMROOT",
    "WINDIR",
    "TEMP",
    "TMP",
    "USERPROFILE",
    "HOMEDRIVE",
    "HOMEPATH",
    "LOCALAPPDATA",
    "APPDATA",
    "PROGRAMDATA",
}
_SOURCE_EXCLUDES = [name + "/" for name in sorted(_IGNORED)] + [
    ".test-tmp*/",
    ".test-temp*/",
]


def _digest(path):
    with Path(path).open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def _ignored(name):
    return name in _IGNORED or name.startswith((".test-tmp", ".test-temp"))


def _walk_error(error):
    raise error


def _check_sql_parser(sql_files, code_files):
    if not sql_files:
        return
    try:
        import tree_sitter_sql
        from tree_sitter import Language, Parser

        Parser(Language(tree_sitter_sql.language()))
    except (ImportError, OSError, ValueError, TypeError, AttributeError) as error:
        raise ToolingError(
            f"SQL parser unavailable for {sql_files} SQL file(s) in {code_files} code file(s): "
            f"tree_sitter_sql could not be loaded or initialized ({str(error)[:300]}). "
            "Repair or update the Corinthos installation to restore SQL support. "
            "No partial graph was published."
        ) from error


def _revision(root):
    git = root / ".git"
    try:
        if git.is_file():
            pointer = git.read_text(encoding="utf-8").strip()
            if not pointer.startswith("gitdir: "):
                return None
            git = (root / pointer[8:]).resolve()
        head = (git / "HEAD").read_text(encoding="utf-8").strip()
        if re.fullmatch(r"[a-fA-F0-9]{40,64}", head):
            return head
        ref = head.removeprefix("ref: ")
        if not ref.startswith("refs/") or ".." in Path(ref).parts:
            return None
        common = git
        if (git / "commondir").is_file():
            common = (git / (git / "commondir").read_text().strip()).resolve()
        for directory in (git, common):
            if (directory / ref).is_file():
                value = (directory / ref).read_text().strip()
                return value if re.fullmatch(r"[a-fA-F0-9]{40,64}", value) else None
        for line in (common / "packed-refs").read_text().splitlines():
            if line.endswith(" " + ref):
                return line.split()[0]
    except OSError:
        pass
    return None


class GraphService:
    def __init__(
        self, project_id, worktree, cache_root, observer=None, *, timeout=120, cancel_event=None
    ):
        if not isinstance(project_id, str) or not project_id or len(project_id) > 256:
            raise ToolingError("Supply a bounded project identity.")
        self.project_id = project_id
        worktree = Path(worktree).absolute()
        cache_root = Path(cache_root).absolute()
        plain_path(worktree)
        plain_path(cache_root)
        self.worktree = worktree.resolve()
        self.cache_root = cache_root.resolve()
        plain_path(self.worktree)
        plain_path(self.cache_root)
        if not self.worktree.is_dir():
            raise ToolingError("Graph source worktree does not exist.")
        if self.cache_root.is_relative_to(self.worktree):
            relative = self.cache_root.relative_to(self.worktree)
            if not relative.parts or not _ignored(relative.parts[0]):
                raise ToolingError("The graph cache must be outside indexed source content.")
        identity = f"{project_id}\0{os.path.normcase(str(self.worktree))}"
        self.directory = self.cache_root / hashlib.sha256(identity.encode()).hexdigest()
        self.current_file = self.directory / "current.json"
        self.observer = observer
        self.timeout = timeout
        self.cancel_event = cancel_event

    def _fingerprint(self):
        plain_path(self.worktree)
        plain_path(self.cache_root)
        digest = hashlib.sha256()
        revision = _revision(self.worktree)
        digest.update(
            json.dumps(
                {
                    "revision": revision,
                    "producer": GRAPHIFY_VERSION,
                    "code_only": True,
                    "excludes": _SOURCE_EXCLUDES,
                },
                sort_keys=True,
            ).encode()
        )
        for current, directories, names in os.walk(self.worktree):
            directories[:] = sorted(name for name in directories if not _ignored(name))
            for name in sorted(names):
                path = Path(current) / name
                if _ignored(name) or path.suffix in {".pyc", ".pyo"}:
                    continue
                plain_path(path, file=True)
                digest.update(path.relative_to(self.worktree).as_posix().encode())
                digest.update(bytes.fromhex(_digest(path)))
        return digest.hexdigest(), revision

    @staticmethod
    def _graph(path):
        try:
            plain_path(path, file=True)
            if path.stat().st_size > 128 * 1024 * 1024:
                raise ToolingError("Graphify output exceeds the graph artifact limit.")
            value = json.loads(path.read_text(encoding="utf-8"))
            metadata = value.get("graph", {})
            if (
                not isinstance(value.get("nodes"), list)
                or not isinstance(value.get("links", value.get("edges")), list)
                or metadata.get("schema_version") != 1
                or metadata.get("graphify_version") != GRAPHIFY_VERSION
            ):
                raise ToolingError("Graphify output has an unsupported graph schema or version.")
            return value
        except (OSError, ValueError, AttributeError, TypeError) as error:
            raise ToolingError("Graphify did not produce a valid graph artifact.") from error

    def _run(self, arguments, output):
        plain_path(self.worktree)
        plain_path(self.cache_root)
        if self.cancel_event is not None and self.cancel_event.is_set():
            raise ToolingError("Graphify command was cancelled.")
        try:
            if version("graphifyy") != GRAPHIFY_VERSION:
                raise ToolingError("The pinned Graphify runtime is unavailable.")
        except PackageNotFoundError as error:
            raise ToolingError("The pinned Graphify runtime is unavailable.") from error
        command = [sys.executable, "-I", "-B", "-m", "graphify", *map(str, arguments)]
        environment = {
            name: value for name, value in os.environ.items() if name.upper() in _ENVIRONMENT
        }
        environment.update(
            GRAPHIFY_OUT=str(output),
            GRAPHIFY_BACKEND="none",
            GRAPHIFY_QUERY_LOG_DISABLE="1",
            PYTHONDONTWRITEBYTECODE="1",
        )
        run = self.directory / "commands" / uuid4().hex
        run.mkdir(parents=True)
        stdout_path, stderr_path = run / "stdout.txt", run / "stderr.txt"
        started = monotonic()
        managed = None
        try:
            with stdout_path.open("wb") as stdout, stderr_path.open("wb") as stderr:
                managed = start_process(
                    command,
                    cwd=self.worktree,
                    env=environment,
                    stdin=subprocess.DEVNULL,
                    stdout=stdout,
                    stderr=stderr,
                )
                while managed.process.poll() is None:
                    if self.cancel_event is not None and self.cancel_event.is_set():
                        raise ToolingError("Graphify command was cancelled.")
                    if monotonic() - started > self.timeout:
                        raise ToolingError("Graphify command timed out.")
                    if stdout_path.stat().st_size + stderr_path.stat().st_size > 2 * 1024 * 1024:
                        raise ToolingError("Graphify command output exceeded its limit.")
                    sleep(0.05)
                code = managed.returncode
        except OSError as error:
            raise ToolingError("Cannot start the pinned Graphify process.") from error
        finally:
            if managed is not None and not managed.finish():
                raise ToolingError("Graphify process cleanup could not be confirmed.")
        text = stdout_path.read_text(encoding="utf-8", errors="replace")
        no_matches = (
            code == 4
            and arguments
            and arguments[0] == "query"
            and text.strip() == "No matching nodes found."
        )
        if code and not no_matches:
            detail = stderr_path.read_text(encoding="utf-8", errors="replace")[:1000]
            raise ToolingError(f"Graphify command failed with exit {code}: {detail}")
        if arguments and arguments[0] in {"extract", "update"}:
            warnings = [
                line.strip()
                for line in stderr_path.read_text(encoding="utf-8", errors="replace").splitlines()
                if "contributed nothing to the graph" in line
                and any(cause in line for cause in ("dependency", "failed to load", "extractor"))
            ]
            if warnings:
                raise ToolingError(
                    "Graphify extraction has incomplete language coverage: "
                    + " ".join(warnings)[:1400]
                    + " No partial graph was published."
                )
        return text, {
            "kind": "command-executed",
            "tool": "graphify",
            "version": GRAPHIFY_VERSION,
            "command_id": run.name,
            "argv": command,
            "cwd": str(self.worktree),
            "exit_code": code,
            "status": "no-matches" if no_matches else "succeeded",
            "duration_seconds": monotonic() - started,
            "stdout_path": str(stdout_path),
            "stderr_path": str(stderr_path),
            "project_id": self.project_id,
            "worktree": str(self.worktree),
        }

    def ensure(self):
        if self.cancel_event is not None and self.cancel_event.is_set():
            raise ToolingError("Graphify command was cancelled.")
        try:
            if version("graphifyy") != GRAPHIFY_VERSION:
                raise ToolingError("The pinned Graphify runtime is unavailable.")
        except PackageNotFoundError as error:
            raise ToolingError("The pinned Graphify runtime is unavailable.") from error
        self.directory.mkdir(parents=True, exist_ok=True)
        with file_lock(self.directory / "write.lock"):
            before, revision = self._fingerprint()
            current = read_json(self.current_file, None)
            if current and current.get("fingerprint") == before:
                path = Path(current["graph_path"])
                if path.is_relative_to(self.directory) and path.is_file():
                    self._graph(path)
                    if _digest(path) == current.get("graph_sha256"):
                        return {**current, "index_status": "reused-index"}
            generation = uuid4().hex
            stage = self.directory / (".staging-" + generation)
            previous = Path(current["graph_path"]) if current else None
            from graphify.detect import FileType, classify_file

            code_files, sql_files = 0, 0
            for directory, folders, names in os.walk(self.worktree, onerror=_walk_error):
                folders[:] = [name for name in folders if not _ignored(name)]
                for name in names:
                    path = Path(directory) / name
                    if not _ignored(name) and classify_file(path) == FileType.CODE:
                        code_files += 1
                        sql_files += path.suffix.casefold() == ".sql"
            _check_sql_parser(sql_files, code_files)
            no_code = not code_files
            if (
                not no_code
                and previous is not None
                and not current.get("no_code")
                and previous.is_relative_to(self.directory)
                and current.get("graphify_version") == GRAPHIFY_VERSION
                and current.get("schema_version") == 1
                and previous.is_file()
                and _digest(previous) == current.get("graph_sha256")
            ):
                for artifact in previous.parent.rglob("*"):
                    plain_path(artifact, file=artifact.is_file())
                shutil.copytree(previous.parent, stage)
                arguments = ["update", str(self.worktree)]
            else:
                stage.mkdir()
                arguments = ["extract", str(self.worktree), "--code-only", "--out", str(stage)]
                for pattern in _SOURCE_EXCLUDES:
                    arguments.extend(("--exclude", pattern))
            if no_code:
                atomic_json(
                    stage / "graph.json",
                    {
                        "graph": {"schema_version": 1, "graphify_version": GRAPHIFY_VERSION},
                        "nodes": [],
                        "links": [],
                    },
                )
                receipt = {
                    "kind": "source-inventory",
                    "status": "no-code",
                    "tool": "graphify-classifier",
                    "version": GRAPHIFY_VERSION,
                    "fingerprint": before,
                    "worktree": str(self.worktree),
                }
            else:
                _, receipt = self._run(arguments, stage)
            graph = stage / "graph.json"
            self._graph(graph)
            after, _ = self._fingerprint()
            if before != after:
                raise ToolingError("Source changed during graph extraction; output remains stale.")
            destination = self.directory / "generations" / generation
            destination.parent.mkdir(exist_ok=True)
            snapshot = {
                "project_id": self.project_id,
                "worktree": str(self.worktree),
                "source_revision": revision,
                "fingerprint": before,
                "generation": generation,
                "graph_path": str(destination / "graph.json"),
                "graph_sha256": _digest(graph),
                "graphify_version": GRAPHIFY_VERSION,
                "schema_version": 1,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "build_receipt": receipt,
                "index_status": "built",
                "no_code": no_code,
                "code_coverage": {"code_files": code_files, "sql_files": sql_files},
            }
            atomic_json(stage / "generation.json", snapshot)
            stage.rename(destination)
            atomic_json(self.current_file, snapshot)
            return snapshot

    def _read(self, arguments, *, max_chars=64000):
        snapshot = self.ensure()
        if snapshot.get("no_code"):
            return {
                "text": "No Graphify-classified code is present. No code graph was extracted; use the owner's project context to plan the initial implementation.",
                "truncated": False,
                "receipt": {
                    "kind": "not-applicable",
                    "status": "no-code",
                    "generation": snapshot["generation"],
                    "fingerprint": snapshot["fingerprint"],
                    "worktree": str(self.worktree),
                },
                "snapshot": snapshot,
            }
        path = Path(snapshot["graph_path"])
        with file_lock(self.directory / ("query-" + snapshot["generation"] + ".lock")):
            before = _digest(path)
            text, receipt = self._run([*arguments, "--graph", str(path)], path.parent)
            if receipt["status"] == "no-matches":
                text += "\n\n" + self._overview(self._graph(path))
            if before != _digest(path):
                raise ToolingError("Graph data changed during a retrieval command.")
            if self._fingerprint()[0] != snapshot["fingerprint"]:
                raise ToolingError("Source changed during graph retrieval; context is stale.")
        receipt.update(
            generation=snapshot["generation"],
            fingerprint=snapshot["fingerprint"],
            graph_sha256=before,
        )
        return {
            "text": text[:max_chars],
            "truncated": len(text) > max_chars,
            "receipt": receipt,
            "snapshot": snapshot,
        }

    @staticmethod
    def _overview(graph):
        sources = {}
        for node in graph["nodes"]:
            if not isinstance(node, dict):
                continue
            source, label = node.get("source_file"), node.get("label") or node.get("id")
            if isinstance(source, str) and source and isinstance(label, str):
                sources.setdefault(source, set()).add(label)
        rows = [
            "Structural overview (source-derived data, not query matches):",
            f"{len(graph['nodes'])} nodes, "
            f"{len(graph.get('links', graph.get('edges', [])))} relationships, "
            f"{len(sources)} source files.",
            "File sample: at most 20 files and 4 symbols per file. Use targeted source reads "
            "for details not included here.",
        ]
        for source, labels in sorted(sources.items())[:20]:
            rows.append(
                json.dumps(
                    {
                        "source_file": source[:512],
                        "symbols": [label[:160] for label in sorted(labels)[:4]],
                    },
                    ensure_ascii=False,
                )
            )
        return "\n".join(rows)

    @staticmethod
    def _text(value):
        if not isinstance(value, str) or not value or len(value) > 8192 or "\0" in value:
            raise ToolingError("Supply a bounded graph query or symbol.")
        return value

    def query(self, question, budget=1500, depth=2):
        if type(budget) is not int or not 1 <= budget <= 64000:
            raise ToolingError("Graph query budget must be a positive bounded integer.")
        if type(depth) is not int or not 1 <= depth <= 6:
            raise ToolingError("Graph query depth must be between 1 and 6.")
        return self._read(
            ["query", self._text(question), "--budget", str(budget), "--depth", str(depth)],
            max_chars=min(64000, budget * 16),
        )

    def path(self, source, target, *, directed=None):
        arguments = ["path", self._text(source), self._text(target)]
        if directed is not None:
            arguments.append("--directed" if directed else "--undirected")
        return self._read(arguments)

    def explain(self, node):
        return self._read(["explain", self._text(node)])
