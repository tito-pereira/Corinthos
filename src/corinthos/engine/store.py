# SPDX-License-Identifier: MPL-2.0
"""Application records and generated Markdown views; checkpoints live separately."""

import json
import os
import sqlite3
from contextlib import closing, contextmanager, nullcontext
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from corinthos.engine.execution_context import new_id
from corinthos.filesystem import file_lock, plain_path

_TABLES = {name: "engine_" + name + "s" for name in ("idea", "group", "task", "decision")}
_FIELDS = {
    "idea": {"title", "description"},
    "decision": {"title", "description"},
    "group": {"title", "idea_id", "worktree", "status"},
    "task": {"title", "description", "acceptance", "group_id", "status"},
}
_SCHEMA = """
CREATE TABLE IF NOT EXISTS engine_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS engine_ideas (
 id TEXT PRIMARY KEY, title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS engine_decisions (
 id TEXT PRIMARY KEY, title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS engine_groups (
 id TEXT PRIMARY KEY, idea_id TEXT NOT NULL REFERENCES engine_ideas(id),
 title TEXT NOT NULL, worktree TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending');
CREATE TABLE IF NOT EXISTS engine_tasks (
 id TEXT PRIMARY KEY, group_id TEXT NOT NULL REFERENCES engine_groups(id),
 title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', acceptance TEXT NOT NULL DEFAULT '',
 position INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'pending');
CREATE TABLE IF NOT EXISTS engine_attempts (
 id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES engine_tasks(id), number INTEGER NOT NULL,
 instructions TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', UNIQUE(task_id, number));
CREATE TABLE IF NOT EXISTS engine_reports (
 id TEXT PRIMARY KEY, attempt_id TEXT NOT NULL REFERENCES engine_attempts(id),
 kind TEXT NOT NULL, body TEXT NOT NULL, outcome TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS engine_runs (
 id TEXT PRIMARY KEY, status TEXT NOT NULL, context TEXT NOT NULL,
 created_at TEXT NOT NULL, finished_at TEXT);
CREATE TABLE IF NOT EXISTS engine_requests (
 id TEXT PRIMARY KEY, stage TEXT NOT NULL, task_id TEXT, attempt_id TEXT, run_id TEXT,
 payload TEXT NOT NULL, status TEXT NOT NULL, response TEXT, created_at TEXT NOT NULL);
"""


def now():
    return datetime.now(UTC).isoformat()


class EngineStore:
    def __init__(self, root):
        plain_path(root)
        self.root = Path(os.path.abspath(root))
        plain_path(self.root)
        if not self.root.is_dir():
            raise ValueError("Select an existing project directory.")
        managed = self.root / "agents/state/application.sqlite3"
        self.managed = managed.is_file()
        self.base = self.root / (
            "agents/state" if self.managed else "context_agents/corinthos/engine"
        )
        self.database = self.base / "application.sqlite3"
        plain_path(self.database, file=True)
        if not self.database.is_file():
            raise ValueError(
                "Initialize this engine project first: corinthos engine init --root PATH"
            )
        with self.connect() as db:
            metadata = dict(db.execute("SELECT key, value FROM engine_meta"))
        if metadata.get("schema") != "1" or os.path.normcase(metadata.get("root", "")) != (
            os.path.normcase(str(self.root))
        ):
            raise ValueError("Engine state belongs to another root or schema; it was preserved.")
        self.project_id = metadata["project_id"]
        self.repository = Path(metadata["repository"]) if metadata.get("repository") else None
        if self.managed and self.repository:
            from corinthos.projects import validate_source

            self.repository = validate_source(self.repository, self.root.parents[1])
        self.source_root = self.repository or (
            self.root / "repo" if (self.root / "repo").is_dir() else self.root
        )
        self.cache = self.root / "agents/cache" if self.managed else self.base / "graphs"

    @classmethod
    def initialize(cls, root, *, managed=False, project_id=None):
        from corinthos.projects import validate_source

        validate_source(root)
        plain_path(root)
        root = Path(os.path.abspath(root))
        plain_path(root)
        if not root.is_dir():
            raise ValueError("Select an existing project directory.")
        managed = managed or (root / "agents/state/application.sqlite3").is_file()
        base = root / ("agents/state" if managed else "context_agents/corinthos/engine")
        plain_path(base)
        database = base / "application.sqlite3"
        plain_path(database, file=True)
        if database.exists():
            return cls(root)
        if project_id is not None:
            UUID(str(project_id))
            project_id = str(project_id)
        else:
            project_id = new_id()
        marker = root / "context_agents/corinthos/state.json"
        if marker.is_file() and not managed:
            plain_path(marker, file=True)
            value = json.loads(marker.read_text(encoding="utf-8"))
            if os.path.normcase(value.get("root", "")) != os.path.normcase(str(root)):
                raise ValueError("Existing project metadata belongs to another directory.")
            try:
                project_id = str(UUID(value["project_id"]))
            except (KeyError, TypeError, ValueError, AttributeError) as error:
                raise ValueError(
                    "Existing project identity is incompatible and was preserved."
                ) from error
            if value.get("workspace_format") != 1:
                raise ValueError("Existing project metadata has an incompatible format.")
        base.mkdir(parents=True, exist_ok=True)
        ignore = base / ".gitignore"
        if not ignore.exists():
            ignore.write_text("*\n", encoding="utf-8")
        with closing(sqlite3.connect(database)) as db, db:
            db.executescript(_SCHEMA)
            db.executemany(
                "INSERT OR IGNORE INTO engine_meta VALUES (?, ?)",
                [
                    ("schema", "1"),
                    ("root", str(root)),
                    ("project_id", project_id),
                    ("layout", "managed" if managed else "legacy"),
                ],
            )
        return cls(root)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.database, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def list(self, kind, **filters):
        table = _TABLES[kind]
        if filters.keys() - (_FIELDS[kind] | {"id"}):
            raise ValueError("Unsupported record filter.")
        where = " AND ".join(f"{key} = ?" for key in filters)
        order = "position, rowid" if kind == "task" else "rowid"
        sql = f"SELECT * FROM {table}" + (f" WHERE {where}" if where else "")
        with self.connect() as db:
            return [
                dict(row) for row in db.execute(sql + f" ORDER BY {order}", tuple(filters.values()))
            ]

    def get(self, kind, record_id):
        rows = self.list(kind, id=record_id)
        if not rows:
            raise ValueError(f"Unknown {kind} identifier.")
        return rows[0]

    def add(self, kind, **fields):
        with file_lock(self.base / "run.lock", blocking=False):
            return self._add(kind, **fields)

    def _worktree(self, value):
        if not value.strip():
            raise ValueError("A group needs an existing working directory.")
        if not Path(value).is_dir():
            raise ValueError("A group needs an existing working directory.")
        plain_path(value)
        worktree = Path(os.path.abspath(value))
        if self.managed:
            from corinthos.projects import validate_source

            validate_source(worktree, self.root.parents[1])
        if not worktree.is_dir():
            raise ValueError("A group needs an existing working directory.")
        plain_path(worktree)
        return str(worktree)

    def _add(self, kind, **fields):
        if fields.keys() - _FIELDS[kind] or not str(fields.get("title", "")).strip():
            raise ValueError("Supply a title and supported record fields.")
        if any(not isinstance(value, str) or len(value) > 1_000_000 for value in fields.values()):
            raise ValueError("Record values must be bounded text.")
        if kind == "group":
            self.get("idea", fields.get("idea_id"))
            fields["worktree"] = self._worktree(fields.get("worktree", ""))
        if kind == "task":
            self.get("group", fields.get("group_id"))
        fields = {"id": new_id(), **fields}
        with self.connect() as db:
            if kind == "task":
                fields["position"] = db.execute(
                    "SELECT COALESCE(MAX(position), 0)+1 FROM engine_tasks WHERE group_id=?",
                    (fields["group_id"],),
                ).fetchone()[0]
            keys = ",".join(fields)
            db.execute(
                f"INSERT INTO {_TABLES[kind]} ({keys}) VALUES ({','.join('?' for _ in fields)})",
                tuple(fields.values()),
            )
        return self.get(kind, fields["id"])

    def update(self, kind, record_id, **fields):
        lock = (
            nullcontext()
            if fields.keys() == {"status"}
            else (file_lock(self.base / "run.lock", blocking=False))
        )
        with lock:
            return self._update(kind, record_id, **fields)

    def _update(self, kind, record_id, **fields):
        self.get(kind, record_id)
        if not fields or fields.keys() - _FIELDS[kind]:
            raise ValueError("Supply supported update fields.")
        if any(not isinstance(value, str) or len(value) > 1_000_000 for value in fields.values()):
            raise ValueError("Record values must be bounded text.")
        if kind == "group" and "worktree" in fields:
            fields["worktree"] = self._worktree(fields["worktree"])
        with self.connect() as db:
            db.execute(
                f"UPDATE {_TABLES[kind]} SET {','.join(key + '=?' for key in fields)} WHERE id=?",
                (*fields.values(), record_id),
            )
        return self.get(kind, record_id)

    def remove(self, kind, record_id):
        with file_lock(self.base / "run.lock", blocking=False):
            return self._remove(kind, record_id)

    def _remove(self, kind, record_id):
        self.get(kind, record_id)
        try:
            with self.connect() as db:
                db.execute(f"DELETE FROM {_TABLES[kind]} WHERE id=?", (record_id,))
        except sqlite3.IntegrityError as error:
            raise ValueError(
                "Dependent records retain this history; remove unused records only."
            ) from error
        return {"removed": record_id}

    def attempts(self, task_id):
        with self.connect() as db:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT * FROM engine_attempts WHERE task_id=? ORDER BY number", (task_id,)
                )
            ]

    def attempt(self, task_id, instructions=None):
        task = self.get("task", task_id)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            number = db.execute(
                "SELECT COALESCE(MAX(number),0)+1 FROM engine_attempts WHERE task_id=?", (task_id,)
            ).fetchone()[0]
            identifier = new_id()
            db.execute(
                "INSERT INTO engine_attempts(id,task_id,number,instructions) VALUES(?,?,?,?)",
                (identifier, task_id, number, instructions or task["description"]),
            )
            created = dict(
                db.execute("SELECT * FROM engine_attempts WHERE id=?", (identifier,)).fetchone()
            )
        return created

    def report(self, attempt_id, kind, body, outcome):
        if kind not in {"implementation", "review", "guide", "specification"}:
            raise ValueError("Unsupported report kind.")
        if not isinstance(body, str) or len(body) > 1_000_000:
            raise ValueError("A report must be bounded Markdown text.")
        with self.connect() as db:
            db.execute(
                "INSERT INTO engine_reports VALUES(?,?,?,?,?,?)",
                (new_id(), attempt_id, kind, body, outcome, now()),
            )

    def reports(self, attempt_id):
        with self.connect() as db:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT * FROM engine_reports WHERE attempt_id=? ORDER BY rowid", (attempt_id,)
                )
            ]

    def new_run(self, context, *, purpose="execution"):
        if purpose not in {"execution", "analysis"}:
            raise ValueError("Select a supported engine run purpose.")
        metadata = context.metadata()
        if purpose == "analysis":
            metadata["purpose"] = purpose
        with self.connect() as db:
            db.execute(
                "INSERT INTO engine_runs VALUES(?,?,?,?,NULL)",
                (
                    context.run_id,
                    "running",
                    json.dumps(metadata),
                    now(),
                ),
            )

    def finish_run(self, run_id, status):
        with self.connect() as db:
            db.execute(
                "UPDATE engine_runs SET status=?,finished_at=? WHERE id=?", (status, now(), run_id)
            )

    def run(self, run_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM engine_runs WHERE id=?", (run_id,)).fetchone()
        if not row:
            raise ValueError("Unknown engine run.")
        return dict(row)

    def export_task(self, task_id):
        task = self.get("task", task_id)
        bodies = {
            name: f"# {task['title']}\n"
            for name in ("task-description.md", "implement-report.md", "review-report.md")
        }
        bodies["task-description.md"] += (
            f"\nOriginal goal:\n{task['description']}\n\nAcceptance:\n{task['acceptance']}\n"
        )
        for attempt in self.attempts(task_id):
            heading = f"\n## Attempt {attempt['number']}\n"
            bodies["task-description.md"] += heading + attempt["instructions"] + "\n"
            for report in self.reports(attempt["id"]):
                name = {"implementation": "implement-report.md", "review": "review-report.md"}.get(
                    report["kind"]
                )
                if name:
                    bodies[name] += heading + report["body"] + f"\nOutcome: {report['outcome']}\n"
        directory = self.base / "exports" / task_id
        plain_path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        paths = {}
        for name, body in bodies.items():
            path = directory / name
            plain_path(path, file=True)
            path.write_text(body, encoding="utf-8")
            paths[name] = path
        return paths
