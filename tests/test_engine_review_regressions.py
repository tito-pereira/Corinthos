# SPDX-License-Identifier: MPL-2.0
import hashlib
import json
import sys
from contextlib import contextmanager

import pytest

from corinthos.core_tooling import ToolingError
from corinthos.engine.execution_context import ExecutionContext
from corinthos.engine.store import EngineStore
from corinthos.engine.workflow import CoreEngine
from corinthos.errors import IntegrityError


def setup_project(root):
    (root / "example.py").write_text("def example():\n    return 1\n", encoding="utf-8")
    store = EngineStore.initialize(root)
    idea = store.add("idea", title="Owner goal", description="Keep the intended goal")
    group = store.add("group", idea_id=idea["id"], title="Group", worktree=str(root))
    return store, idea, group


def test_planning_context_and_atomic_idempotent_task_import(tmp_path):
    store, idea, group = setup_project(tmp_path)
    first = store.add("task", group_id=group["id"], title="Existing", description="Keep it")
    with CoreEngine(tmp_path) as engine:
        request = engine.context("create-steps-list", group_id=group["id"])
        assert request["idea"] == idea
        assert request["existing_tasks"][0]["id"] == first["id"]
        assert "tasks" in request["response_schema"]
        response = {
            "status": "success",
            "report": "Two ordered tasks",
            "tasks": [
                {"title": "One", "description": "First behavior", "acceptance": "First check"},
                {"title": "Two", "description": "Second behavior", "acceptance": "Second check"},
            ],
        }
        engine.result(request["request_id"], response)
        engine.result(request["request_id"], response)
        tasks = store.list("task", group_id=group["id"])
        assert [task["title"] for task in tasks] == ["Existing", "One", "Two"]
        assert [task["position"] for task in tasks] == [1, 2, 3]
        invalid = engine.context("create-steps-list", group_id=group["id"])
        response["tasks"][1]["acceptance"] = ""
        with pytest.raises(ValueError, match="nonempty"):
            engine.result(invalid["request_id"], response)
        assert len(store.list("task")) == 3
        assert engine._request(invalid["request_id"])["status"] == "prepared"


def test_dispatch_refuses_a_changed_worktree(tmp_path, monkeypatch):
    store, _, group = setup_project(tmp_path)
    task = store.add("task", group_id=group["id"], title="example")
    attempt = store.attempt(task["id"])

    class Provider:
        def run(self, *_args, **_kwargs):
            pytest.fail("A mismatched worker must never launch")

    with CoreEngine(tmp_path) as engine:
        monkeypatch.setattr(
            engine, "context", lambda *_a, **_k: {"worktree": str(tmp_path / "other")}
        )
        with pytest.raises(ToolingError, match="worktree changed"):
            engine._phase(
                "implement-feature",
                {"task_index": 0, "attempt_id": attempt["id"]},
                group,
                ExecutionContext(store.project_id, "run", str(tmp_path)),
                Provider(),
            )


def test_dispatch_rechecks_ordinary_path_after_context_validation(tmp_path, monkeypatch):
    store, _, group = setup_project(tmp_path)
    task = store.add("task", group_id=group["id"], title="example", description="Keep behavior")
    with CoreEngine(tmp_path) as engine:
        prepared = engine.context("implement-feature", task_id=task["id"])
        monkeypatch.setattr(engine, "context", lambda *_a, **_k: prepared)
        monkeypatch.setattr(engine, "_validate_request", lambda _value: None)

        def replaced_path(_path, **_kwargs):
            raise IntegrityError("Working directory replaced with a link")

        monkeypatch.setattr("corinthos.engine.workflow.plain_path", replaced_path)

        class Provider:
            name = "test"

            def run(self, *_a, **_k):
                pytest.fail("An unsafe working directory must not launch a provider")

        with pytest.raises(IntegrityError, match="replaced"):
            engine._phase(
                "implement-feature",
                {"task_index": 0, "attempt_id": prepared["attempt"]["id"]},
                group,
                ExecutionContext(store.project_id, "run", str(tmp_path)),
                Provider(),
            )
        assert engine._request(prepared["request_id"])["status"] == "failed"


def test_cancel_cannot_replace_a_concurrent_terminal_state(tmp_path, monkeypatch):
    store, _, _ = setup_project(tmp_path)
    identity = ExecutionContext(store.project_id, "run", str(tmp_path))
    store.new_run(identity)
    with CoreEngine(tmp_path) as engine:
        original_connect = engine.store.connect

        @contextmanager
        def complete_before_cancel_transaction():
            store.finish_run(identity.run_id, "success")
            with original_connect() as db:
                yield db

        monkeypatch.setattr(engine.store, "connect", complete_before_cancel_transaction)
        with pytest.raises(ValueError, match="active"):
            engine.cancel(identity.run_id)
    assert store.run(identity.run_id)["status"] == "success"


def test_blocked_specification_must_succeed_on_rerun_and_usage_text_is_private(
    tmp_path, eligible_provider
):
    store, _, group = setup_project(tmp_path)
    task = store.add("task", group_id=group["id"], title="example", description="Preserve behavior")
    provider = tmp_path / "provider.py"
    canary = "credential-private-canary-never-in-telemetry"
    provider.write_text(
        "import json,sys\nfrom pathlib import Path\nr=json.load(sys.stdin)\n"
        "with Path('calls.txt').open('a') as f: f.write(r['stage']+'\\n')\n"
        "blocked=r['stage']=='create-feature' and not Path('approved.txt').exists()\n"
        "if blocked: Path('approved.txt').write_text('next specification may succeed')\n"
        "print(json.dumps({'status':'blocked' if blocked else 'success','report':'phase report',"
        f"'usage':{{'scope':'call','source':'reported','model':{canary!r},'session_id':{canary!r},"
        f"'request_id':{canary!r}+'-'+r['stage'],'input_tokens':1,'output_tokens':1}}}}))\n",
        encoding="utf-8",
    )
    with CoreEngine(tmp_path) as engine:
        assert (
            engine.run_groups([group["id"]], [sys.executable, str(provider)])["status"] == "blocked"
        )
        second = engine.run_groups([group["id"]], [sys.executable, str(provider)])
        assert second["status"] == "success"
        report = engine.performance(second["run_id"])
    assert (tmp_path / "calls.txt").read_text().splitlines() == [
        "create-feature",
        "create-feature",
        "implement-feature",
        "review-feature",
        "guide-feature",
    ]
    assert store.get("task", task["id"])["status"] == "accepted"
    with store.connect() as db:
        events = [
            row[0] for row in db.execute("SELECT payload FROM telemetry_events WHERE kind='usage'")
        ]
    assert canary not in json.dumps(events)
    assert canary not in json.dumps(report)
    assert any(
        "provider-sha256:" + hashlib.sha256((canary + "-implement-feature").encode()).hexdigest()
        in event
        for event in events
    )
