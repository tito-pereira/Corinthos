# SPDX-License-Identifier: MPL-2.0
"""Bounded local observations; collection never owns workflow outcomes."""

import json
import math
import os
import queue
import re
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from corinthos.engine.execution_context import ExecutionContext, new_id
from corinthos.engine.usage import TOKEN_FIELDS, normalize_usage, summarize_usage

_IDENTITIES = (
    "project_id",
    "run_id",
    "group_id",
    "task_id",
    "attempt_id",
    "agent_run_id",
    "operation_id",
    "parent_operation_id",
    "execution_owner",
    "owner_epoch",
)
_KINDS = {
    "operation.started",
    "operation.finished",
    "operation.interrupted",
    "wait.started",
    "wait.finished",
    "usage",
}
_FIELDS = {
    "operation_kind",
    "name",
    "status",
    "started_ns",
    "ended_ns",
    "duration_ns",
    "clock_domain",
    "error_category",
    "request_id",
    "provider",
    "model",
    "source",
    "scope",
    "session_id",
    "input_tokens",
    "output_tokens",
    "cached_tokens",
    "reasoning_tokens",
}
_USAGE_FIELDS = {"request_id", "provider", "model", "source", "scope", "session_id", *TOKEN_FIELDS}
_SCHEMA = """
CREATE TABLE IF NOT EXISTS telemetry_events (
 event_id TEXT PRIMARY KEY, collector_id TEXT NOT NULL, kind TEXT NOT NULL,
 project_id TEXT NOT NULL, run_id TEXT NOT NULL, group_id TEXT, task_id TEXT,
 attempt_id TEXT, agent_run_id TEXT, operation_id TEXT NOT NULL,
 parent_operation_id TEXT, execution_owner TEXT NOT NULL, owner_epoch TEXT NOT NULL,
 wall_time REAL NOT NULL, monotonic_ns INTEGER NOT NULL, payload TEXT NOT NULL,
 identity TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS telemetry_events_run ON telemetry_events(project_id, run_id);
CREATE TABLE IF NOT EXISTS telemetry_collectors (
 collector_id TEXT PRIMARY KEY, opened_at REAL NOT NULL, closed_at REAL,
 dropped INTEGER NOT NULL DEFAULT 0, storage_errors INTEGER NOT NULL DEFAULT 0,
 rejected INTEGER NOT NULL DEFAULT 0, conflicts INTEGER NOT NULL DEFAULT 0
);
"""


def _union_length(intervals):
    end = None
    total = 0
    for left, right in sorted(intervals):
        if end is None or left > end:
            total += right - left
        else:
            total += max(0, right - end)
        end = right if end is None else max(end, right)
    return total


class Telemetry:
    def __init__(self, database, queue_size=1024):
        if type(queue_size) is not int or queue_size < 1:
            raise ValueError("Telemetry queue capacity must be positive.")
        self.database = Path(database)
        self.collector_id = new_id()
        self.clock_domain = f"{os.getpid()}:{self.collector_id}"
        self._queue = queue.Queue(maxsize=queue_size)
        self._lock = threading.Lock()
        self._counters = dict(dropped=0, storage_errors=0, rejected=0, conflicts=0)
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._closed = False
        self._thread = threading.Thread(
            target=self._collect, daemon=True, name="corinthos-observations"
        )
        self._thread.start()
        self._ready.wait(0.25)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _count(self, category):
        with self._lock:
            self._counters[category] += 1

    def health(self):
        with self._lock:
            result = dict(self._counters)
        result.update(queued=self._queue.qsize(), closed=self._closed)
        result["pending"] = self._queue.unfinished_tasks
        result["complete"] = not result["pending"] and not any(
            result[key] for key in self._counters
        )
        result["healthy"] = result["complete"]
        return result

    def event(self, context, kind, **fields):
        event_id = fields.pop("event_id", None) or new_id()
        try:
            if kind not in _KINDS or fields.keys() - _FIELDS:
                raise ValueError("Unsupported telemetry fields.")
            if kind == "usage":
                normalized = normalize_usage(
                    **{field: value for field, value in fields.items() if field in _USAGE_FIELDS}
                )
                fields.update(normalized)
            elif fields.keys() & _USAGE_FIELDS:
                raise ValueError("Usage metadata requires a usage observation.")
            if not isinstance(event_id, str) or not 1 <= len(event_id) <= 1024:
                raise ValueError("Invalid observation identity.")
            for field in ("started_ns", "ended_ns", "duration_ns"):
                if field in fields and (type(fields[field]) is not int or fields[field] < 0):
                    raise ValueError("Invalid duration.")
            for field in ("operation_kind", "name", "status", "error_category"):
                if (
                    field in fields
                    and fields[field] is not None
                    and not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", fields[field])
                ):
                    raise ValueError("Invalid observation classification.")
            if "status" in fields and fields["status"] not in {
                "running",
                "completed",
                "failed",
                "cancelled",
                "interrupted",
                "unknown",
                "blocked",
                "waiting",
                "skipped",
            }:
                raise ValueError("Unsupported observation status.")
            if "error_category" in fields and fields["error_category"] not in {
                "storage",
                "unavailable",
                "invalid",
                "timeout",
                "cancelled",
                "provider",
                "unknown",
            }:
                raise ValueError("Unsupported error classification.")
            identities = {field: getattr(context, field) for field in _IDENTITIES}
            fields.setdefault("clock_domain", self.clock_domain)
            if not isinstance(fields["clock_domain"], str) or len(fields["clock_domain"]) > 256:
                raise ValueError("Invalid source clock domain.")
            payload = json.dumps(fields, sort_keys=True, separators=(",", ":"))
            semantic = {key: value for key, value in fields.items() if key != "clock_domain"}
            identity = json.dumps(
                [kind, identities, semantic], sort_keys=True, separators=(",", ":")
            )
            item = (
                event_id,
                self.collector_id,
                kind,
                *identities.values(),
                time.time(),
                time.monotonic_ns(),
                payload,
                identity,
            )
            if self._closed:
                self._count("dropped")
                return False
            self._queue.put_nowait(item)
            return True
        except queue.Full:
            self._count("dropped")
        except (ValueError, TypeError, AttributeError):
            self._count("rejected")
        return False

    @contextmanager
    def operation(self, context, kind, name=None):
        child = context.child()
        started = time.monotonic_ns()
        fields = dict(operation_kind=kind, started_ns=started)
        if name is not None:
            fields["name"] = name
        self.event(
            child, "operation.started", event_id=f"operation:{child.operation_id}:start", **fields
        )
        status = "completed"
        try:
            yield child
        except BaseException as error:
            status = (
                "cancelled"
                if (
                    isinstance(error, KeyboardInterrupt) or "cancel" in type(error).__name__.lower()
                )
                else "failed"
            )
            raise
        finally:
            ended = time.monotonic_ns()
            self.event(
                child,
                "operation.finished",
                event_id=f"operation:{child.operation_id}:end",
                status=status,
                ended_ns=ended,
                duration_ns=max(0, ended - started),
            )

    def usage(
        self,
        context,
        *,
        request_id,
        provider,
        model=None,
        input_tokens=None,
        output_tokens=None,
        source="reported",
        scope="call",
        session_id=None,
        cached_tokens=None,
        reasoning_tokens=None,
    ):
        try:
            fields = normalize_usage(
                request_id=request_id,
                provider=provider,
                model=model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                source=source,
                scope=scope,
                session_id=session_id,
                cached_tokens=cached_tokens,
                reasoning_tokens=reasoning_tokens,
            )
        except (ValueError, TypeError):
            self._count("rejected")
            return False
        identity = f"usage:{context.project_id}:{context.run_id}:{provider}:{scope}:{request_id}"
        return self.event(context, "usage", event_id=identity, **fields)

    def flush(self, timeout=2):
        self._ready.wait(min(timeout, 0.25))
        with self._queue.all_tasks_done:
            return self._queue.all_tasks_done.wait_for(
                lambda: self._queue.unfinished_tasks == 0, timeout=timeout
            )

    def close(self):
        if self._closed:
            return
        self.flush()
        self._closed = True
        self._stop.set()
        self._thread.join(timeout=2)

    def _connect(self):
        self.database.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.database, timeout=0.05, isolation_level=None)
        try:
            connection.executescript(_SCHEMA)
            connection.execute(
                "INSERT OR IGNORE INTO telemetry_collectors(collector_id, opened_at) VALUES (?, ?)",
                (self.collector_id, time.time()),
            )
        except BaseException:
            connection.close()
            raise
        return connection

    def _collect(self):
        connection = None
        try:
            try:
                connection = self._connect()
            except (sqlite3.Error, OSError):
                self._count("storage_errors")
            finally:
                self._ready.set()
            while not self._stop.is_set() or not self._queue.empty():
                try:
                    item = self._queue.get(timeout=0.05)
                except queue.Empty:
                    continue
                try:
                    if connection is None:
                        connection = self._connect()
                    connection.execute(
                        "INSERT OR IGNORE INTO telemetry_events VALUES ("
                        + ",".join(["?"] * 17)
                        + ")",
                        item,
                    )
                    previous = connection.execute(
                        "SELECT identity FROM telemetry_events WHERE event_id = ?", (item[0],)
                    ).fetchone()
                    if previous[0] != item[-1]:
                        self._count("conflicts")
                except (sqlite3.Error, OSError):
                    self._count("storage_errors")
                    self._count("dropped")
                finally:
                    self._queue.task_done()
            if connection is not None:
                values = self.health()
                connection.execute(
                    "UPDATE telemetry_collectors SET closed_at=?, dropped=?, storage_errors=?, "
                    "rejected=?, conflicts=? WHERE collector_id=?",
                    (
                        time.time(),
                        values["dropped"],
                        values["storage_errors"],
                        values["rejected"],
                        values["conflicts"],
                        self.collector_id,
                    ),
                )
        except (sqlite3.Error, OSError):
            self._count("storage_errors")
        finally:
            if connection is not None:
                connection.close()

    def _read(self, run_id, project_id):
        with sqlite3.connect(self.database, timeout=0.05) as connection:
            connection.row_factory = sqlite3.Row
            projects = connection.execute(
                "SELECT DISTINCT project_id FROM telemetry_events WHERE run_id=?", (run_id,)
            ).fetchall()
            if (
                project_id is not None
                and projects
                and project_id not in {row[0] for row in projects}
            ):
                raise ValueError("The run belongs to another project.")
            if project_id is None and len(projects) > 1:
                raise ValueError("Supply the project binding for this run.")
            query = "SELECT * FROM telemetry_events WHERE run_id=?"
            params = [run_id]
            if project_id is not None:
                query += " AND project_id=?"
                params.append(project_id)
            rows = [
                dict(row)
                for row in connection.execute(query + " ORDER BY wall_time, rowid", params)
            ]
            sessions = {row["collector_id"] for row in rows}
            pending = 0
            historical = dict(dropped=0, storage_errors=0, rejected=0, conflicts=0)
            for row in connection.execute("SELECT * FROM telemetry_collectors"):
                if row["collector_id"] in sessions and row["collector_id"] != self.collector_id:
                    pending += row["closed_at"] is None
                    for field in historical:
                        historical[field] += row[field]
            return rows, historical, pending

    def report(self, run_id, project_id=None, budget=None):
        self.flush()
        try:
            rows, historical, pending = self._read(run_id, project_id)
        except (sqlite3.Error, OSError):
            self._count("storage_errors")
            rows, historical, pending = [], {}, 0
        health = self.health()
        for field, value in historical.items():
            health[field] += value
        health["unclosed_collectors"] = pending
        health["complete"] = (
            not pending
            and not health["pending"]
            and not any(health[field] for field in self._counters)
        )
        health["healthy"] = health["complete"]
        operations, usages = self._operations(rows)
        usage = summarize_usage(usages)
        by_id = {row["operation_id"]: row for row in operations}
        by_parent = {}
        for operation in operations:
            by_parent.setdefault(operation["parent_operation_id"], []).append(operation)
        for operation in operations:
            children = by_parent.get(operation["operation_id"], [])
            own = operation["duration_seconds"]
            if own is not None and children:
                if any(
                    row["started_ns"] is None
                    or row["ended_ns"] is None
                    or row["clock_domain"] != operation["clock_domain"]
                    for row in children
                ):
                    own = None
                else:
                    intervals = [
                        (
                            max(operation["started_ns"], row["started_ns"]),
                            min(operation["ended_ns"], row["ended_ns"]),
                        )
                        for row in children
                    ]
                    own = max(
                        0,
                        own
                        - _union_length((left, right) for left, right in intervals if right >= left)
                        / 1_000_000_000,
                    )
            operation["own_seconds"] = own
        roots = [row for row in operations if row["parent_operation_id"] not in by_id]
        complete_roots = [row for row in roots if row["duration_seconds"] is not None]
        elapsed = None
        if (
            complete_roots
            and len(complete_roots) == len(roots)
            and len({row["clock_domain"] for row in complete_roots}) == 1
        ):
            elapsed = (
                max(row["ended_ns"] for row in complete_roots)
                - min(row["started_ns"] for row in complete_roots)
            ) / 1_000_000_000
        work_rows = [row for row in operations if row["parent_operation_id"] in by_id] or roots
        work = sum(row["own_seconds"] for row in work_rows if row["own_seconds"] is not None)
        agents = []
        agent_ids = {row["agent_run_id"] for row in [*operations, *usages] if row["agent_run_id"]}
        for agent_id in sorted(agent_ids):
            selected = [row for row in operations if row["agent_run_id"] == agent_id]
            agent_usage = [row for row in usages if row.get("agent_run_id") == agent_id]
            descendant_ids = {row["operation_id"] for row in selected}
            while True:
                expanded = descendant_ids | {
                    row["operation_id"]
                    for row in operations
                    if row["parent_operation_id"] in descendant_ids
                }
                if expanded == descendant_ids:
                    break
                descendant_ids = expanded
            inclusive = [
                row
                for row in usages
                if row["agent_run_id"] == agent_id or row["operation_id"] in descendant_ids
            ]
            own_usage = summarize_usage(agent_usage)
            agents.append(
                {
                    "agent_run_id": agent_id,
                    "work_seconds": sum(row["own_seconds"] or 0 for row in selected),
                    "usage": own_usage,
                    "own_usage": own_usage,
                    "inclusive_usage": summarize_usage(inclusive),
                }
            )
        percentages = None
        if (
            isinstance(budget, (int, float))
            and not isinstance(budget, bool)
            and math.isfinite(budget)
            and budget > 0
        ):
            percentages = {"tokens": budget}
            for source in ("reported", "estimated"):
                total = usage[source]["total_tokens"]
                percentages[f"{source}_percent"] = None if total is None else total / budget * 100
        complete = (
            bool(rows)
            and health["complete"]
            and all(
                row["status"] not in {"running", "interrupted"}
                and row["duration_seconds"] is not None
                for row in operations
            )
        )
        by_kind = {}
        for operation in operations:
            category = by_kind.setdefault(operation["kind"], {"seconds": 0, "unknown": 0})
            if operation["own_seconds"] is None:
                category["unknown"] += 1
            else:
                category["seconds"] += operation["own_seconds"]
        return {
            "run_id": run_id,
            "project_id": project_id or (rows[0]["project_id"] if rows else None),
            "elapsed_seconds": elapsed,
            "work_seconds": work,
            "operations": sorted(
                operations, key=lambda row: row["duration_seconds"] or 0, reverse=True
            ),
            "agents": agents,
            "usage": usage,
            "budget": percentages,
            "health": health,
            "by_kind": by_kind,
            "coverage": {
                "complete": complete,
                "usage_complete": usage["complete"],
                "historical_tail": "unknown" if pending else "observed",
            },
            "observation_cutoff": time.time(),
        }

    def _operations(self, rows):
        operations = {}
        usages = []
        for row in rows:
            payload = json.loads(row["payload"])
            if row["kind"] == "usage":
                usages.append(
                    {
                        **payload,
                        "agent_run_id": row["agent_run_id"],
                        "operation_id": row["operation_id"],
                    }
                )
                continue
            operation = operations.setdefault(
                row["operation_id"], {field: row[field] for field in _IDENTITIES}
            )
            operation.setdefault("status", "running")
            operation.setdefault("started_at", None)
            operation.setdefault("started_ns", None)
            operation.setdefault("ended_at", None)
            operation.setdefault("ended_ns", None)
            operation.setdefault("clock_domain", payload["clock_domain"])
            operation.setdefault("kind", payload.get("operation_kind", row["kind"]))
            operation.setdefault("name", payload.get("name"))
            operation.setdefault("duration_seconds", None)
            operation.setdefault("end_clock_domain", None)
            if row["kind"] in {"operation.started", "wait.started"}:
                operation["started_at"] = row["wall_time"]
                operation["started_ns"] = payload.get("started_ns", row["monotonic_ns"])
                operation["clock_domain"] = payload["clock_domain"]
                operation["kind"] = payload.get("operation_kind", row["kind"])
                operation["name"] = payload.get("name")
            elif row["kind"] in {"operation.finished", "wait.finished"}:
                operation["status"] = payload.get("status", "completed")
                operation["ended_ns"] = payload.get("ended_ns", row["monotonic_ns"])
                operation["ended_at"] = row["wall_time"]
                operation["end_clock_domain"] = payload["clock_domain"]
            elif row["kind"] == "operation.interrupted":
                operation["status"] = "interrupted"
            if (
                operation["started_ns"] is not None
                and operation["ended_ns"] is not None
                and operation["clock_domain"] == operation["end_clock_domain"]
            ):
                operation["duration_seconds"] = (
                    max(0, operation["ended_ns"] - operation["started_ns"]) / 1_000_000_000
                )
        return list(operations.values()), usages

    def recover(self, execution_owner, owner_epoch, confirmed_dead=False):
        if not confirmed_dead:
            return 0
        self.flush()
        try:
            with sqlite3.connect(self.database, timeout=0.05) as connection:
                connection.row_factory = sqlite3.Row
                rows = [
                    dict(row)
                    for row in connection.execute(
                        "SELECT * FROM telemetry_events WHERE execution_owner=? AND owner_epoch=? "
                        "ORDER BY wall_time, rowid",
                        (execution_owner, owner_epoch),
                    )
                ]
            operations, _ = self._operations(rows)
            count = 0
            for operation in operations:
                if operation["status"] == "running":
                    ctx = ExecutionContext(
                        worktree="", **{field: operation[field] for field in _IDENTITIES}
                    )
                    count += self.event(
                        ctx,
                        "operation.interrupted",
                        event_id=f"operation:{ctx.operation_id}:interrupted",
                        status="interrupted",
                        clock_domain=operation["clock_domain"],
                    )
            self.flush()
            return count
        except (sqlite3.Error, OSError):
            self._count("storage_errors")
            return 0
