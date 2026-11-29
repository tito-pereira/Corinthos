# SPDX-License-Identifier: MPL-2.0
"""Shared bounded read operations for terminal and retained desktop clients."""

import json

from corinthos.engine.store import EngineStore
from corinthos.engine.telemetry import Telemetry


def _bounded(value, sequences):
    counts = {name: len(rows) for name, rows in sequences.items()}
    for rows in sequences.values():
        del rows[25:]
    value["detail_counts"] = counts
    value["details_truncated"] = any(
        len(sequences[name]) != count for name, count in counts.items()
    )
    while len(json.dumps(value, ensure_ascii=True)) > 50_000:
        candidates = [
            (len(json.dumps(rows, ensure_ascii=True)), rows) for rows in sequences.values() if rows
        ]
        if not candidates:
            raise ValueError("Report summary exceeds the supported transport size.")
        max(candidates, key=lambda item: item[0])[1].pop()
        value["details_truncated"] = True
    return value


def status(root):
    store = EngineStore(root)
    with store.connect() as db:
        runs = [
            dict(row)
            for row in db.execute(
                "SELECT id,status,created_at,finished_at FROM engine_runs ORDER BY rowid DESC"
            )
        ]
    value = {
        "project_id": store.project_id,
        "root": str(store.root),
        "ideas": store.list("idea"),
        "groups": store.list("group"),
        "tasks": store.list("task"),
        "runs": runs,
    }
    return _bounded(value, {name: value[name] for name in ("ideas", "groups", "tasks", "runs")})


def report(root, run_id, budget=None):
    store = EngineStore(root)
    store.run(run_id)
    with Telemetry(store.database) as collector:
        value = collector.report(run_id, project_id=store.project_id, budget=budget)
    return _bounded(
        value,
        {
            "operations": value["operations"],
            "agents": value["agents"],
            "usage_summaries": value["usage"]["summaries"],
        },
    )
