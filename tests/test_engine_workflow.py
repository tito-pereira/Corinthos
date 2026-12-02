# SPDX-License-Identifier: MPL-2.0
import hashlib
import json
import sys
import time
from concurrent.futures import CancelledError, ThreadPoolExecutor

import pytest

from corinthos.core_tooling import ToolingError
from corinthos.engine.store import EngineStore
from corinthos.engine.workflow import CoreEngine
from corinthos.errors import ConflictError


def test_real_langgraph_loop_uses_guidance_graphify_and_reports_usage(tmp_path, eligible_provider):
    project = tmp_path / "project"
    project.mkdir()
    (project / "sample.py").write_text("def sample():\n    return 1\n", encoding="utf-8")
    provider = tmp_path / "provider.py"
    provider.write_text(
        "import json,sys\nr=json.load(sys.stdin)\n"
        "assert 'Ponytail' in r['instructions']\n"
        "assert 'graph.query' in r['action_receipts']\n"
        "stage=r['stage']; n=r['attempt']['number']\n"
        "fix=stage in ('review-feature','guide-feature') and n==1\n"
        "print(json.dumps({'status':'changes-needed' if fix else 'success',"
        "'report':'checked '+stage,'instructions':'Fix the concrete defect' if fix else '',"
        "'usage':{'source':'reported','scope':'call','request_id':stage+'-'+str(n),'input_tokens':10,'output_tokens':5}}))\n",
        encoding="utf-8",
    )
    store = EngineStore.initialize(project)
    idea = store.add("idea", title="Idea")
    group = store.add("group", idea_id=idea["id"], title="Group", worktree=str(project))
    task = store.add("task", group_id=group["id"], title="sample", description="Improve sample")
    with CoreEngine(project) as engine:
        result = engine.run_groups([group["id"]], [sys.executable, str(provider)])
        report = engine.performance(result["run_id"])
    assert result["status"] == "success"
    assert store.get("task", task["id"])["status"] == "accepted"
    assert len(store.attempts(task["id"])) == 2
    assert report["usage"]["reported"]["total_tokens"] == 105
    assert report["usage"]["call_count"] == 7
    assert report["elapsed_seconds"] > 0
    assert len(report["agents"]) == 7
    assert "Attempt 2" in store.export_task(task["id"])["review-report.md"].read_text()
    with store.connect() as db:
        contexts = [json.loads(row[0]) for row in db.execute("SELECT payload FROM engine_requests")]
        metered = [
            json.loads(row[0])["request_id"]
            for row in db.execute("SELECT payload FROM telemetry_events WHERE kind='usage'")
        ]
    assert len(contexts) == 7
    assert all(context["action_receipts"]["ponytail.load"]["load_id"] for context in contexts)
    assert set(metered) == {
        "provider-sha256:"
        + hashlib.sha256(
            (context["stage"] + "-" + str(context["attempt"]["number"])).encode()
        ).hexdigest()
        for context in contexts
    }


def _project(tmp_path):
    (tmp_path / "sample.py").write_text("def sample():\n    return 1\n", encoding="utf-8")
    store = EngineStore.initialize(tmp_path)
    idea = store.add("idea", title="Goal")
    group = store.add("group", title="Group", idea_id=idea["id"], worktree=str(tmp_path))
    task = store.add("task", title="sample", description="Improve sample", group_id=group["id"])
    return store, group, task


def test_missing_guidance_delivery_stops_actual_workflow_before_provider(
    tmp_path, monkeypatch, eligible_provider
):
    _, group, _ = _project(tmp_path)
    calls = []
    with CoreEngine(tmp_path) as engine:
        original = engine.context

        def missing(*args, **kwargs):
            value = original(*args, **kwargs)
            value["instructions"] = "Only task instructions, no loaded Ponytail"
            return value

        monkeypatch.setattr(engine, "context", missing)
        monkeypatch.setattr(
            "corinthos.engine.provider.CommandProvider.run", lambda *a, **k: calls.append(1)
        )
        with pytest.raises(ToolingError, match="Ponytail"):
            engine.run_groups([group["id"]], [sys.executable])
    assert calls == []


def test_borrowed_action_evidence_and_stale_graph_are_rejected(tmp_path):
    _, _, task = _project(tmp_path)
    with CoreEngine(tmp_path) as engine:
        value = engine.context("implement-feature", task_id=task["id"])
        value["action_receipts"]["ponytail.load"]["binding"]["request_id"] = "another-worker"
        with pytest.raises(ToolingError, match="another request"):
            engine._validate_request(value)
        fresh = engine.context("implement-feature", task_id=task["id"])
        (tmp_path / "sample.py").write_text("def renamed():\n    return 2\n", encoding="utf-8")
        with pytest.raises(ToolingError, match="stale"):
            engine._validate_request(fresh)


def test_manual_result_replay_is_idempotent_and_guide_cannot_skip_review(tmp_path):
    store, _, task = _project(tmp_path)
    with CoreEngine(tmp_path) as engine:
        request = engine.context("implement-feature", task_id=task["id"])
        result = {"status": "success", "report": "Implemented"}
        assert engine.result(request["request_id"], result) == result
        assert engine.result(request["request_id"], result) == result
        assert len(store.reports(request["attempt"]["id"])) == 1
        guide = engine.context("guide-feature", task_id=task["id"])
        with pytest.raises(ValueError, match="review"):
            engine.result(guide["request_id"], {"status": "success", "report": "All good"})
        assert store.get("task", task["id"])["status"] == "pending"


def test_live_execution_is_not_interrupted_by_admission_or_recovery(tmp_path, eligible_provider):
    store, group, task = _project(tmp_path)
    provider = tmp_path / "wait_provider.py"
    marker = tmp_path / "started.txt"
    provider.write_text(
        "import json,sys,time\nfrom pathlib import Path\nr=json.load(sys.stdin)\n"
        "if r['stage']=='implement-feature':\n"
        "    Path('started.txt').write_text('started')\n    time.sleep(30)\n"
        "print(json.dumps({'status':'success','report':'ready'}))\n",
        encoding="utf-8",
    )
    with CoreEngine(tmp_path) as engine, ThreadPoolExecutor(max_workers=1) as worker:
        future = worker.submit(engine.run_groups, [group["id"]], [sys.executable, str(provider)])
        deadline = time.monotonic() + 15
        while not marker.exists() and time.monotonic() < deadline:
            if future.done():
                future.result()
            time.sleep(0.05)
        assert marker.exists()
        with store.connect() as db:
            run_id = db.execute("SELECT id FROM engine_runs WHERE status='running'").fetchone()[0]
        with pytest.raises(ConflictError):
            engine.run_groups([group["id"]], [sys.executable, str(provider)])
        with pytest.raises(ConflictError):
            engine.recover(run_id)
        assert store.get("group", group["id"])["status"] == "running"
        assert store.get("task", task["id"])["status"] == "running"
        engine.cancel(run_id)
        with pytest.raises(CancelledError):
            future.result(timeout=5)
        assert store.run(run_id)["status"] == "cancelled"
        assert engine.recover(run_id)["status"] == "cancelled"
