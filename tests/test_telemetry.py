# SPDX-License-Identifier: MPL-2.0
import json
import sqlite3
from dataclasses import replace

import pytest

from corinthos.engine.execution_context import ExecutionContext
from corinthos.engine.telemetry import Telemetry


def context(tmp_path, **changes):
    return replace(ExecutionContext("project", "run", str(tmp_path)), **changes)


def span(telemetry, ctx, start, end, kind="group"):
    telemetry.event(ctx, "operation.started", operation_kind=kind, started_ns=start)
    telemetry.event(ctx, "operation.finished", status="completed", ended_ns=end)


def test_usage_deduplicates_delivery_but_counts_real_retries(tmp_path):
    ctx = context(tmp_path)
    with Telemetry(tmp_path / "app.sqlite") as telemetry:
        args = dict(
            request_id="request",
            provider="fixture",
            model="model",
            input_tokens=10,
            output_tokens=5,
            cached_tokens=4,
            reasoning_tokens=2,
        )
        telemetry.usage(ctx, **args)
        telemetry.usage(ctx, **args)
        telemetry.usage(ctx, **{**args, "request_id": "retry"})
        telemetry.usage(
            ctx, request_id="opaque", provider="fixture", model="model", source="unknown"
        )
        report = telemetry.report("run", project_id="project")
    assert report["usage"]["reported"]["input_tokens"] == 20
    assert report["usage"]["reported"]["output_tokens"] == 10
    assert report["usage"]["reported"]["total_tokens"] == 30
    assert report["usage"]["unknown_calls"] == 1
    assert report["usage"]["call_count"] == 3


def test_cumulative_summaries_and_estimates_stay_separate(tmp_path):
    ctx = context(tmp_path)
    with Telemetry(tmp_path / "app.sqlite") as telemetry:
        telemetry.usage(
            ctx,
            request_id="call",
            provider="fixture",
            model="model",
            input_tokens=0,
            output_tokens=0,
        )
        telemetry.usage(
            ctx,
            request_id="estimate",
            provider="fixture",
            model="model",
            input_tokens=1000,
            output_tokens=200,
            source="estimated",
        )
        telemetry.usage(
            ctx,
            request_id="session-1",
            provider="fixture",
            model="model",
            input_tokens=5000,
            output_tokens=1000,
            scope="session",
        )
        telemetry.usage(
            ctx,
            request_id="run-summary",
            provider="fixture",
            model="model",
            input_tokens=6000,
            output_tokens=2000,
            scope="run",
        )
        report = telemetry.report("run", budget=100)
    assert report["usage"]["reported"]["total_tokens"] == 0
    assert report["usage"]["estimated"]["total_tokens"] == 1200
    assert len(report["usage"]["summaries"]) == 2
    assert report["budget"]["reported_percent"] == 0
    assert report["budget"]["estimated_percent"] == 1200


def test_overlapping_children_use_union_for_own_time(tmp_path):
    root = context(tmp_path)
    first = root.child(group_id="one", agent_run_id="first")
    second = root.child(group_id="two", agent_run_id="second")
    with Telemetry(tmp_path / "app.sqlite") as telemetry:
        span(telemetry, root, 0, 10_000_000_000, "workflow")
        span(telemetry, first, 0, 8_000_000_000)
        span(telemetry, second, 3_000_000_000, 8_000_000_000)
        report = telemetry.report("run")
    root_row = next(row for row in report["operations"] if row["operation_id"] == root.operation_id)
    assert report["elapsed_seconds"] == 10
    assert report["work_seconds"] == 13
    assert root_row["own_seconds"] == 2


def test_unknown_usage_is_nullable_and_budget_requires_denominator(tmp_path):
    with Telemetry(tmp_path / "app.sqlite") as telemetry:
        telemetry.usage(
            context(tmp_path), request_id="unknown", provider="opaque", model=None, source="unknown"
        )
        report = telemetry.report("run")
        assert report["usage"]["reported"]["total_tokens"] is None
        assert report["budget"] is None
        assert telemetry.report("run", budget=0)["budget"] is None


def test_observation_ids_reject_conflicting_payloads_without_duplicate_charge(tmp_path):
    ctx = context(tmp_path)
    with Telemetry(tmp_path / "app.sqlite") as telemetry:
        telemetry.usage(ctx, request_id="same", provider="fixture", model="m", input_tokens=10)
        telemetry.usage(ctx, request_id="same", provider="fixture", model="m", input_tokens=99)
        report = telemetry.report("run")
        assert report["usage"]["reported"]["input_tokens"] == 10
        assert report["health"]["conflicts"] == 1
        assert report["coverage"]["complete"] is False


def test_raw_payloads_and_error_messages_are_never_persisted(tmp_path):
    database = tmp_path / "app.sqlite"
    secret = "secret-prompt-and-api-key"
    with Telemetry(database) as telemetry:
        assert telemetry.event(context(tmp_path), "operation.started", prompt=secret) is False
        with pytest.raises(RuntimeError):
            with telemetry.operation(context(tmp_path), "provider"):
                raise RuntimeError(secret)
        telemetry.flush()
        assert telemetry.health()["rejected"] == 1
    assert secret.encode() not in database.read_bytes()
    with sqlite3.connect(database) as connection:
        payloads = connection.execute("SELECT payload FROM telemetry_events").fetchall()
    assert all(secret not in row[0] for row in payloads)


def test_storage_failure_preserves_operation_and_live_health(tmp_path):
    database = tmp_path / "directory"
    database.mkdir()
    with Telemetry(database) as telemetry:
        with telemetry.operation(context(tmp_path), "tool") as operation:
            assert operation.parent_operation_id is not None
        telemetry.flush()
        assert telemetry.health()["storage_errors"] > 0
        assert telemetry.report("run")["coverage"]["complete"] is False


def test_queue_overflow_is_bounded_and_visible(tmp_path):
    # Holding SQLite's writer lock stops this collector without stopping producers.
    database = tmp_path / "app.sqlite"
    telemetry = Telemetry(database, queue_size=1)
    telemetry.flush()
    lock = sqlite3.connect(database, timeout=0.1)
    lock.execute("BEGIN IMMEDIATE")
    try:
        for index in range(100):
            telemetry.event(context(tmp_path), "wait.started", event_id=f"wait-{index}")
        assert telemetry.health()["dropped"] > 0
    finally:
        lock.rollback()
        lock.close()
        telemetry.close()


def test_recovery_only_interrupts_confirmed_owner_epoch(tmp_path):
    database = tmp_path / "app.sqlite"
    old = context(tmp_path)
    live = context(tmp_path, execution_owner="other")
    with Telemetry(database) as telemetry:
        telemetry.event(old, "operation.started", operation_kind="provider")
        telemetry.event(live, "operation.started", operation_kind="tool")
        assert telemetry.recover(old.execution_owner, old.owner_epoch) == 0
        assert telemetry.recover(old.execution_owner, old.owner_epoch, confirmed_dead=True) == 1
        report = telemetry.report("run")
    by_id = {row["operation_id"]: row for row in report["operations"]}
    assert by_id[old.operation_id]["status"] == "interrupted"
    assert by_id[old.operation_id]["ended_at"] is None
    assert by_id[live.operation_id]["status"] == "running"


def test_reports_reject_cross_project_and_preserve_agent_binding(tmp_path):
    with Telemetry(tmp_path / "app.sqlite") as telemetry:
        ctx = context(tmp_path, agent_run_id="agent", task_id="task", attempt_id="attempt")
        span(telemetry, ctx, 0, 1_000_000_000)
        with pytest.raises(ValueError, match="project"):
            telemetry.report("run", project_id="different")
        report = telemetry.report("run", project_id="project")
    assert report["agents"][0]["agent_run_id"] == "agent"
    assert report["operations"][0]["task_id"] == "task"
    json.dumps(report)


def test_nested_agents_have_distinct_own_and_inclusive_usage(tmp_path):
    parent = context(tmp_path, agent_run_id="parent")
    child = parent.child(agent_run_id="child")
    with Telemetry(tmp_path / "app.sqlite") as telemetry:
        span(telemetry, parent, 0, 3_000_000_000, "provider")
        span(telemetry, child, 1_000_000_000, 2_000_000_000, "provider")
        telemetry.usage(parent, request_id="parent-call", provider="fixture", input_tokens=10)
        telemetry.usage(child, request_id="child-call", provider="fixture", input_tokens=20)
        report = telemetry.report("run")
    agents = {row["agent_run_id"]: row for row in report["agents"]}
    assert agents["parent"]["own_usage"]["reported"]["input_tokens"] == 10
    assert agents["parent"]["inclusive_usage"]["reported"]["input_tokens"] == 30
    assert report["usage"]["reported"]["input_tokens"] == 30


def test_malformed_known_metadata_field_cannot_capture_a_payload(tmp_path):
    database = tmp_path / "app.sqlite"
    secret = "secret-inside-structured-provider-payload"
    with Telemetry(database) as telemetry:
        assert (
            telemetry.event(context(tmp_path), "operation.started", model={"raw": secret}) is False
        )
        assert (
            telemetry.event(
                context(tmp_path),
                "usage",
                request_id="bad",
                provider="fixture",
                input_tokens=secret,
            )
            is False
        )
    assert secret.encode() not in database.read_bytes()


def test_replayed_call_survives_collector_restart_without_charge_or_conflict(tmp_path):
    database = tmp_path / "app.sqlite"
    ctx = context(tmp_path)
    fields = dict(request_id="delivered-once", provider="fixture", input_tokens=5)
    with Telemetry(database) as telemetry:
        telemetry.usage(ctx, **fields)
    with Telemetry(database) as telemetry:
        telemetry.usage(ctx, **fields)
        report = telemetry.report("run")
    assert report["usage"]["reported"]["input_tokens"] == 5
    assert report["health"]["conflicts"] == 0


def test_cancelled_operation_is_retained_and_empty_coverage_is_not_complete(tmp_path):
    from asyncio import CancelledError

    with Telemetry(tmp_path / "app.sqlite") as telemetry:
        assert telemetry.report("absent")["coverage"]["complete"] is False
        with pytest.raises(CancelledError):
            with telemetry.operation(context(tmp_path), "provider"):
                raise CancelledError()
        assert telemetry.report("run")["operations"][0]["status"] == "cancelled"


def test_unclosed_historical_tail_stays_unknown(tmp_path):
    database = tmp_path / "app.sqlite"
    with Telemetry(database) as telemetry:
        span(telemetry, context(tmp_path), 0, 1_000_000_000)
    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE telemetry_collectors SET closed_at=NULL")
    with Telemetry(database) as telemetry:
        report = telemetry.report("run")
    assert report["coverage"]["historical_tail"] == "unknown"
    assert report["coverage"]["complete"] is False


def test_missing_start_or_incomparable_clocks_do_not_invent_durations(tmp_path):
    with Telemetry(tmp_path / "app.sqlite") as telemetry:
        orphan = context(tmp_path)
        telemetry.event(orphan, "operation.finished", ended_ns=2_000_000_000, status="completed")
        different_clocks = context(tmp_path)
        telemetry.event(
            different_clocks, "operation.started", started_ns=100, clock_domain="remote-start"
        )
        telemetry.event(
            different_clocks,
            "operation.finished",
            ended_ns=3_000_000_000,
            status="completed",
            clock_domain="different-end",
        )
        report = telemetry.report("run")
    assert all(row["duration_seconds"] is None for row in report["operations"])
    assert report["elapsed_seconds"] is None
