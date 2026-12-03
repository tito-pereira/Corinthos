# SPDX-License-Identifier: MPL-2.0
"""Shared bounded read operations for terminal and retained desktop clients."""

import json

from corinthos.engine.store import EngineStore
from corinthos.engine.telemetry import Telemetry


def execute(
    root,
    group_ids,
    provider,
    *,
    cancelled=lambda: False,
    on_started=None,
    native_context=None,
    provider_binding=None,
):
    from corinthos.engine.provider import provider_for
    from corinthos.engine.workflow import CoreEngine
    from corinthos.provider_service import ensure_dispatch
    from corinthos.providers import command_for

    if native_context is not None:
        from corinthos.native_provider import NativeProvider

        ensure_dispatch(provider, native_context["binding"], cancelled=cancelled)
        command = NativeProvider.from_capture(native_context)
    else:
        command = provider_for(command_for(provider), name=provider, binding=provider_binding)

    if EngineStore(root).managed:
        from corinthos.engine.integration import run_pipeline

        return run_pipeline(
            root,
            group_ids,
            command,
            provider_name=provider,
            cancelled=cancelled,
            on_started=on_started,
        )
    with CoreEngine(root) as engine:
        return engine.run_groups(
            group_ids,
            command,
            provider_name=provider,
            cancelled=cancelled,
            on_started=on_started,
        )


def cancel(root, run_id):
    from corinthos.engine.workflow import CoreEngine

    with CoreEngine(root) as engine:
        return engine.cancel(run_id)


def integrations(root, cursor=0):
    from corinthos.engine.integration import IntegrationQueue

    queue = IntegrationQueue(root)
    candidates, ordinals, total = queue.candidate_page(cursor)
    value = {
        "project_id": queue.store.project_id,
        "mode": queue.policy["mode"],
        "generation": queue.policy["generation"],
        "candidates": candidates,
        "total": total,
        "next_cursor": 2**63 - 1,
    }
    value = _bounded(value, {"candidates": value["candidates"]})
    count = len(value["candidates"])
    value["next_cursor"] = ordinals[count - 1] if count and count < len(ordinals) else None
    return value


def authorize_integrations(root, candidate_ids, *, cancelled=lambda: False):
    from corinthos.engine.integration import IntegrationQueue

    queue = IntegrationQueue(root, cancelled=cancelled)
    result = queue.authorize(candidate_ids)
    result["groups"] = [queue.summary(record) for record in result["groups"]]
    return _bounded(result, {"groups": result["groups"]})


def reconcile_integrations(root, candidate_ids=None, *, cancelled=lambda: False):
    from corinthos.engine.integration import IntegrationQueue

    queue = IntegrationQueue(root, cancelled=cancelled)
    result = queue.reconcile(candidate_ids)
    result["groups"] = [queue.summary(record) for record in result["groups"]]
    return _bounded(result, {"groups": result["groups"]})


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
        "decisions": store.list("decision"),
        "groups": store.list("group"),
        "tasks": store.list("task"),
        "runs": runs,
    }
    return _bounded(
        value, {name: value[name] for name in ("ideas", "decisions", "groups", "tasks", "runs")}
    )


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
