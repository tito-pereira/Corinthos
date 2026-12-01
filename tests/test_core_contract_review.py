# SPDX-License-Identifier: MPL-2.0
import subprocess
import sys
from pathlib import Path

import pytest

from corinthos.core_tooling import ToolingError
from corinthos.engine.integration import IntegrationQueue, create_group, run_pipeline
from corinthos.engine.store import EngineStore
from corinthos.engine.workflow import CoreEngine
from corinthos.errors import ConflictError
from corinthos.projects import ProjectCatalog


def git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def project(tmp_path, code=False):
    source = tmp_path / "source"
    source.mkdir()
    git(source, "init", "--initial-branch", "main")
    git(source, "config", "user.name", "Test")
    git(source, "config", "user.email", "test@example.invalid")
    (source / "README.md").write_text("# New project\n")
    if code:
        (source / "sample.py").write_text("VALUE = 1\n")
    git(source, "add", ".")
    git(source, "commit", "-m", "Initial source")
    catalog = ProjectCatalog(tmp_path / "corinthos")
    managed = catalog.create("Example", repository=source)
    store = EngineStore(managed["root"])
    idea = store.add("idea", title="Build the first feature", description="Owner's original goal")
    return source, catalog, store, idea


def test_no_code_context_is_attested_and_refreshes_when_code_appears(tmp_path):
    source, _, store, idea = project(tmp_path)
    with CoreEngine(store.root) as engine:
        request = engine.context("add-group", idea_id=idea["id"])
        assert request["graph"]["snapshot"]["no_code"] is True
        assert request["action_receipts"]["graph.query"]["status"] == "no-code"
        engine._validate_request(request)
        (source / "sample.py").write_text("def sample():\n    pass\n")
        with pytest.raises(ToolingError, match="stale"):
            engine._validate_request(request)
        fresh = engine.context("add-group", idea_id=idea["id"])
        assert not fresh["graph"]["snapshot"].get("no_code")
        assert fresh["action_receipts"]["graph.query"]["kind"] == "command-executed"


def test_group_planning_is_bound_and_persists_managed_worktrees_once(tmp_path):
    source, _, store, idea = project(tmp_path, code=True)
    with CoreEngine(store.root) as engine:
        with pytest.raises(ValueError, match="idea"):
            engine.context("add-group")
        request = engine.context("add-group", idea_id=idea["id"])
        assert request["idea"]["id"] == idea["id"]
        assert request["existing_groups"] == []
        assert "groups" in request["response_schema"]
        response = {
            "status": "success",
            "report": "Independent boundaries",
            "groups": [{"title": "First feature"}],
        }
        engine.result(request["request_id"], response)
        engine.result(request["request_id"], response)
    groups = store.list("group")
    assert len(groups) == 1
    assert groups[0]["idea_id"] == idea["id"]
    worktree = Path(groups[0]["worktree"])
    assert worktree.is_relative_to(store.root / "agents/worktrees")
    assert git(worktree, "rev-parse", "HEAD") == git(source, "rev-parse", "HEAD")


@pytest.mark.parametrize("legacy", [False, True])
def test_query_receipts_accept_current_and_retained_launch_flags(tmp_path, legacy):
    _, _, store, idea = project(tmp_path, code=True)
    with CoreEngine(store.root) as engine:
        request = engine.context("add-group", idea_id=idea["id"])
        argv = request["action_receipts"]["graph.query"]["argv"]
        assert argv[1:6] == ["-I", "-B", "-m", "graphify", "query"]
        if legacy:
            argv.remove("-B")
        engine._validate_request(request)
        argv[argv.index("graphify") + 1] = "path"
        with pytest.raises(ToolingError, match="stale"):
            engine._validate_request(request)


def test_stale_manual_planning_result_does_not_add_tasks(tmp_path):
    source, _, store, idea = project(tmp_path, code=True)
    group = create_group(store.root, idea["id"], "Feature")
    with CoreEngine(store.root) as engine:
        request = engine.context("create-steps-list", group_id=group["id"])
        Path(group["worktree"], "sample.py").write_text("VALUE = 2\n")
        response = {
            "status": "success",
            "report": "Old plan",
            "tasks": [{"title": "Task", "description": "Goal", "acceptance": "Proof"}],
        }
        with pytest.raises(ToolingError, match="stale"):
            engine.result(request["request_id"], response)
    assert store.list("task", group_id=group["id"]) == []


def test_queue_rejects_relink_before_any_old_repository_commit(tmp_path):
    source, catalog, store, idea = project(tmp_path, code=True)
    group = create_group(store.root, idea["id"], "Feature")
    queue = IntegrationQueue(store.root)
    snapshots = queue.preflight([group["id"]])
    other = tmp_path / "other"
    other.mkdir()
    catalog.relink(store.project_id, other)
    Path(group["worktree"], "sample.py").write_text("VALUE = 2\n")
    before = git(Path(group["worktree"]), "rev-parse", "HEAD")
    with pytest.raises(ValueError, match="registration changed"):
        queue.commit_groups(snapshots)
    assert git(Path(group["worktree"]), "rev-parse", "HEAD") == before


def test_pipeline_owns_registration_through_commit_and_integration(
    tmp_path, monkeypatch, eligible_provider
):
    _, catalog, store, idea = project(tmp_path, code=True)
    group = create_group(store.root, idea["id"], "Feature")
    other = tmp_path / "other"
    other.mkdir()
    checked = []

    def commit(self, snapshots):
        with pytest.raises(ConflictError):
            catalog.relink(store.project_id, other)
        checked.append("commit")

    def integrate(self, *args, **kwargs):
        with pytest.raises(ConflictError):
            catalog.relink(store.project_id, other)
        checked.append("integration")
        return {"status": "success"}

    def run(self, *args, **kwargs):
        from corinthos.engine.execution_context import ExecutionContext, new_id

        context = ExecutionContext(store.project_id, new_id(), str(store.source_root))
        store.new_run(context)
        return {"run_id": context.run_id, "status": "success"}

    monkeypatch.setattr(CoreEngine, "run_groups", run)
    monkeypatch.setattr(IntegrationQueue, "commit_groups", commit)
    monkeypatch.setattr(IntegrationQueue, "integrate", integrate)
    assert run_pipeline(store.root, [group["id"]], [sys.executable])["status"] == "success"
    assert checked == ["commit", "integration"]


def test_partial_group_allocation_retries_without_duplicate_worktrees(tmp_path, monkeypatch):
    from corinthos.engine import integration

    _, _, store, idea = project(tmp_path, code=True)
    original = integration._group_worktree
    calls = []

    def interrupted(*args, **kwargs):
        calls.append(args[1])
        if len(calls) == 2:
            raise OSError("Injected allocation interruption")
        return original(*args, **kwargs)

    with CoreEngine(store.root) as engine:
        request = engine.context("add-group", idea_id=idea["id"])
        response = {
            "status": "success",
            "report": "Independent",
            "groups": [{"title": "First"}, {"title": "Second"}],
        }
        monkeypatch.setattr(integration, "_group_worktree", interrupted)
        with pytest.raises(OSError, match="interruption"):
            engine.result(request["request_id"], response)
        assert store.list("group") == []
        monkeypatch.setattr(integration, "_group_worktree", original)
        engine.result(request["request_id"], response)
    groups = store.list("group")
    assert len(groups) == 2
    assert len(list((store.root / "agents/worktrees").iterdir())) == 2
    assert groups[0]["id"] == calls[0]


def test_readme_only_project_can_execute_first_implementation(tmp_path, eligible_provider):
    _, _, store, idea = project(tmp_path)
    group = create_group(store.root, idea["id"], "First feature")
    provider = tmp_path / "provider.py"
    provider.write_text(
        "import json,sys\nfrom pathlib import Path\nr=json.load(sys.stdin)\n"
        "result={'status':'success','report':'Checked '+r['stage']}\n"
        "if r['stage']=='create-steps-list': result['tasks']=[{'title':'First code','description':'Implement the first feature','acceptance':'Returns one'}]\n"
        "if r['stage']=='implement-feature': Path('feature.py').write_text('def first():\\n    return 1\\n')\n"
        "print(json.dumps(result))\n"
    )
    with CoreEngine(store.root) as engine:
        result = engine.run_groups([group["id"]], [sys.executable, str(provider)])
    assert result["status"] == "success"
    assert Path(group["worktree"], "feature.py").exists()
    assert store.list("task", group_id=group["id"])[0]["status"] == "accepted"
