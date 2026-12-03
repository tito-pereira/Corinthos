# SPDX-License-Identifier: MPL-2.0
import json
import subprocess
import sys
from concurrent.futures import CancelledError
from pathlib import Path

import pytest

from corinthos.core_tooling import ToolingError
from corinthos.engine.integration import IntegrationQueue, create_group, run_pipeline
from corinthos.engine.store import EngineStore
from corinthos.engine.workflow import CoreEngine
from corinthos.projects import ProjectCatalog
from corinthos.repositories import repository_snapshot
from corinthos.testing import set_check


def git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def project(tmp_path):
    remote = tmp_path / "remote.git"
    subprocess.run(
        ["git", "init", "--bare", "--initial-branch", "main", str(remote)],
        check=True,
        capture_output=True,
    )
    source = tmp_path / "source"
    source.mkdir()
    git(source, "init", "--initial-branch", "main")
    git(source, "config", "user.name", "Test")
    git(source, "config", "user.email", "test@example.invalid")
    (source / "sample.py").write_text("VALUE = 1\n")
    git(source, "add", "sample.py")
    git(source, "commit", "-m", "Initial source")
    git(source, "remote", "add", "origin", str(remote))
    git(source, "push", "-u", "origin", "main")
    value = ProjectCatalog(tmp_path / "corinthos").create("Example", repository=source)
    store = EngineStore(value["root"])
    idea = store.add("idea", title="Independent work")
    set_check(
        store.root,
        "compile",
        [
            sys.executable,
            "-c",
            "from pathlib import Path; [compile(p.read_text(), str(p), 'exec') for p in Path('.').glob('*.py')]",
        ],
    )
    return source, remote, store, idea


def ready_group(store, idea, name, filename):
    group = create_group(store.root, idea["id"], name)
    worktree = Path(group["worktree"])
    (worktree / filename).write_text("VALUE = 2\n")
    git(worktree, "add", filename)
    git(worktree, "commit", "-m", name)
    task = store.add("task", title=name, group_id=group["id"])
    attempt = store.attempt(task["id"])
    with store.connect() as db:
        db.execute(
            "INSERT INTO engine_reports VALUES(?,?,?,?,?,?)",
            (
                "report-" + group["id"],
                attempt["id"],
                "review",
                "Independent review evidence",
                "success",
                "now",
            ),
        )
    store.update("task", task["id"], status="accepted")
    store.update("group", group["id"], status="ready")
    return group


def test_local_candidate_contains_history_and_preserves_external_checkout(tmp_path):
    source, remote, store, idea = project(tmp_path)
    original = git(source, "rev-parse", "HEAD")
    (source / "user.txt").write_text("Uncommitted owner work")
    group = ready_group(store, idea, "Change", "feature.py")
    seen = []

    def review(evidence):
        seen.append(evidence)
        return {"status": "success", "report": "Candidate independently checked"}

    result = IntegrationQueue(store.root).integrate([group["id"]], publish=False, reviewer=review)
    assert result["status"] == "validated"
    candidate = result["groups"][0]
    assert (Path(candidate["worktree"]) / "feature.py").is_file()
    assert (
        seen[0]["history"][0]["attempts"][0]["reports"][0]["body"] == "Independent review evidence"
    )
    assert git(source, "rev-parse", "HEAD") == original
    assert git(remote, "rev-parse", "main") == original
    assert (source / "user.txt").read_text() == "Uncommitted owner work"


def test_collaborator_groups_publish_separate_tested_prs_without_advancing_main(
    tmp_path, monkeypatch
):
    source, remote, store, idea = project(tmp_path)
    original = git(source, "rev-parse", "HEAD")
    groups = [
        ready_group(store, idea, "First", "first.py"),
        ready_group(store, idea, "Second", "second.py"),
    ]

    def verified(root, **_):
        policy = repository_snapshot(root)
        policy["github"] = {
            "connected": True,
            "account_id": 7,
            "account_login": "fixture",
            "repository_id": 11,
            "full_name": "fixture/repo",
            "can_push": True,
            "can_open_pr": True,
            "can_merge": True,
        }
        return policy

    monkeypatch.setattr("corinthos.repositories.verify_github", verified)
    result = IntegrationQueue(
        store.root, publisher=lambda *_: "https://github.com/fixture/repo/pull/1"
    ).integrate(
        [g["id"] for g in groups],
        reviewer=lambda evidence: {"status": "success", "report": "Checked"},
    )
    assert result["status"] == "pr_pending", result
    first, second = result["groups"]
    assert first["base"] == second["base"] == original
    assert git(remote, "rev-parse", "main") == original
    for record, filename, absent in (
        (first, "first.py", "second.py"),
        (second, "second.py", "first.py"),
    ):
        assert git(remote, "show", record["head"] + ":" + filename) == "VALUE = 2"
        assert absent not in git(remote, "ls-tree", "--name-only", record["head"]).splitlines()
    assert git(source, "rev-parse", "HEAD") == original


def test_changed_remote_base_invalidates_candidate_and_never_overwrites_main(tmp_path):
    source, remote, store, idea = project(tmp_path)
    group = ready_group(store, idea, "Change", "feature.py")
    other = tmp_path / "other"
    subprocess.run(["git", "clone", str(remote), str(other)], check=True, capture_output=True)
    git(other, "config", "user.name", "Other")
    git(other, "config", "user.email", "other@example.invalid")
    advanced = []

    def review(evidence):
        (other / "other.py").write_text("VALUE = 3\n")
        git(other, "add", "other.py")
        git(other, "commit", "-m", "Concurrent main change")
        git(other, "push", "origin", "main")
        advanced.append(git(other, "rev-parse", "HEAD"))
        return {"status": "success", "report": "Checked prior candidate"}

    result = IntegrationQueue(
        store.root, publisher=lambda *_: "https://github.com/example/repo/pull/1"
    ).integrate([group["id"]], reviewer=review)
    assert result["status"] == "blocked"
    assert "base" in result["groups"][0]["error"].lower()
    assert git(remote, "rev-parse", "main") == advanced[0]
    assert git(source, "rev-parse", "HEAD") != advanced[0]


def test_dirty_group_is_rejected_before_provider_dispatch(tmp_path, eligible_provider):
    _, _, store, idea = project(tmp_path)
    group = create_group(store.root, idea["id"], "Group")
    marker = Path(group["worktree"]) / "owner.txt"
    marker.write_text("Owner's pending change")
    with pytest.raises(ValueError, match="clean"):
        run_pipeline(store.root, [group["id"]], [sys.executable, "-c", "raise SystemExit(91)"])
    assert marker.read_text() == "Owner's pending change"


def test_missing_pr_capability_is_blocked_without_false_remote_success(tmp_path, monkeypatch):
    _, remote, store, idea = project(tmp_path)
    original = git(remote, "rev-parse", "main")
    group = ready_group(store, idea, "Change", "feature.py")
    monkeypatch.setattr(
        "corinthos.repositories.verify_github",
        lambda root, **_: repository_snapshot(root),
    )
    result = IntegrationQueue(store.root).integrate(
        [group["id"]], reviewer=lambda evidence: {"status": "success", "report": "Checked"}
    )
    assert result["status"] == "blocked"
    assert "GitHub CLI" in result["groups"][0]["error"]
    assert not result["groups"][0].get("pr_url")
    assert git(remote, "rev-parse", "main") == original


def test_real_model_assessment_receives_candidate_graph_and_complete_history(
    tmp_path, eligible_provider
):
    _, _, store, idea = project(tmp_path)
    group = ready_group(store, idea, "Change", "feature.py")
    adapter = tmp_path / "reviewer.py"
    adapter.write_text(
        "import json,sys\nr=json.load(sys.stdin)\n"
        "assert r['stage']=='codemaster' and r['model_potency']=='High'\n"
        "assert 'agents/integration' in r['worktree'].replace('\\\\','/')\n"
        "assert r['integration']['history'][0]['attempts'][0]['reports'][0]['body']=='Independent review evidence'\n"
        "assert r['action_receipts']['graph.ensure']['worktree']==r['worktree']\n"
        "print(json.dumps({'status':'success','report':'Exact candidate reviewed'}))\n"
    )
    result = IntegrationQueue(store.root).integrate(
        [group["id"]], publish=False, command=[sys.executable, str(adapter)]
    )
    assert result["status"] == "validated", result
    with store.connect() as db:
        row = db.execute(
            "SELECT payload,response FROM engine_requests WHERE stage='codemaster'"
        ).fetchone()
    assert json.loads(row[0])["integration"]["candidate"] == result["groups"][0]["candidate"]
    assert json.loads(row[1])["report"] == "Exact candidate reviewed"


def test_empty_group_is_planned_before_any_task_is_executed(tmp_path, eligible_provider):
    root = tmp_path / "legacy"
    root.mkdir()
    (root / "example.py").write_text("VALUE=1\n")
    store = EngineStore.initialize(root)
    idea = store.add("idea", title="Goal")
    group = store.add("group", title="Group", idea_id=idea["id"], worktree=str(root))
    adapter = tmp_path / "planner.py"
    adapter.write_text(
        "import json,sys\nr=json.load(sys.stdin)\nv={'status':'success','report':'Checked'}\n"
        "if r['stage']=='create-steps-list': v['tasks']=[{'title':'Task','description':'Do work','acceptance':'Works'}]\n"
        "print(json.dumps(v))\n"
    )
    with CoreEngine(root) as engine:
        result = engine.run_groups([group["id"]], [sys.executable, str(adapter)])
    assert result["status"] == "success"
    assert len(store.list("task", group_id=group["id"])) == 1
    assert store.list("task", group_id=group["id"])[0]["status"] == "accepted"


def test_stale_database_worktree_cannot_target_protected_engine(tmp_path):
    _, _, store, idea = project(tmp_path)
    group = create_group(store.root, idea["id"], "Group")
    protected = store.root.parent.parent / "engine"
    protected.mkdir()
    with store.connect() as db:
        db.execute("UPDATE engine_groups SET worktree=? WHERE id=?", (str(protected), group["id"]))
    with CoreEngine(store.root) as engine:
        with pytest.raises(ValueError, match="protected"):
            engine.context("create-steps-list", group_id=group["id"])
        with pytest.raises(ValueError, match="protected"):
            engine._validate_request(
                {"worktree": str(protected), "repository": str(store.source_root)}
            )
    with pytest.raises(ValueError, match="protected"):
        IntegrationQueue(store.root).preflight([group["id"]])


def test_cancelled_integration_never_starts_publication(tmp_path):
    _, remote, store, idea = project(tmp_path)
    original = git(remote, "rev-parse", "main")
    group = ready_group(store, idea, "Change", "feature.py")
    with pytest.raises(CancelledError):
        IntegrationQueue(store.root, cancelled=lambda: True).integrate([group["id"]])
    assert git(remote, "rev-parse", "main") == original
    with store.connect() as db:
        assert (
            db.execute("SELECT status FROM engine_runs ORDER BY rowid DESC LIMIT 1").fetchone()[0]
            == "cancelled"
        )


def test_manually_changed_repository_invalidates_dispatch_and_result(tmp_path):
    _, _, store, idea = project(tmp_path)
    group = create_group(store.root, idea["id"], "Group")
    other = tmp_path / "other-source"
    other.mkdir()
    with CoreEngine(store.root) as engine:
        request = engine.context("create-steps-list", group_id=group["id"])
        with store.connect() as db:
            db.execute("UPDATE engine_meta SET value=? WHERE key='repository'", (str(other),))
        with pytest.raises(ToolingError, match="registration"):
            engine._validate_request(request)
        with pytest.raises(ToolingError, match="registration"):
            engine.result(request["request_id"], {"status": "success", "report": "Old source"})


def test_automatic_commit_preserves_preexisting_ignored_files(tmp_path):
    _, _, store, idea = project(tmp_path)
    group = create_group(store.root, idea["id"], "Group")
    worktree = Path(group["worktree"])
    (worktree / ".gitignore").write_text("owner.env\n")
    git(worktree, "add", ".gitignore")
    git(worktree, "commit", "-m", "Ignore owner configuration")
    (worktree / "owner.env").write_text("PRIVATE OWNER CONFIGURATION")
    queue = IntegrationQueue(store.root)
    snapshots = queue.preflight([group["id"]])
    (worktree / ".gitignore").write_text("")
    with pytest.raises(ValueError, match="pre-existing ignored"):
        queue.commit_groups(snapshots)
    assert git(worktree, "ls-files", "owner.env") == ""
    assert (worktree / "owner.env").read_text() == "PRIVATE OWNER CONFIGURATION"
