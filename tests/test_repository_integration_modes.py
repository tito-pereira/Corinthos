# SPDX-License-Identifier: MPL-2.0
from pathlib import Path

import pytest
from test_serial_codemaster import git, project, ready_group

from corinthos.engine import api
from corinthos.engine.integration import IntegrationQueue, create_group
from corinthos.engine.store import EngineStore
from corinthos.projects import ProjectCatalog
from corinthos.repositories import configure_repository, repository_snapshot
from corinthos.testing import set_check


def verified(root, **_):
    value = repository_snapshot(root)
    value["github"] = {
        "connected": True,
        "state": "connected",
        "account_id": 7,
        "account_login": "fixture",
        "repository_id": 11,
        "full_name": "fixture/repo",
        "can_push": True,
        "can_open_pr": True,
        "can_merge": True,
    }
    return value


def review(_):
    return {"status": "success", "report": "Exact candidate checked"}


def test_archived_group_cannot_be_readmitted_for_integration(tmp_path):
    _, _, store, idea = project(tmp_path)
    group = ready_group(store, idea, "Archived work", "old.py")
    store.update("group", group["id"], status="archived")
    with pytest.raises(ValueError, match="archived"):
        IntegrationQueue(store.root).preflight([group["id"]])


@pytest.mark.parametrize("kind", ["group", "task"])
def test_archived_work_cannot_prepare_new_worker_context(tmp_path, eligible_provider, kind):
    from corinthos.engine.workflow import CoreEngine

    _, _, store, idea = project(tmp_path)
    group = ready_group(store, idea, "Archived work", "old.py")
    task = store.list("task", group_id=group["id"])[0]
    record = group if kind == "group" else task
    store.update(kind, record["id"], status="archived")
    with CoreEngine(store.root) as engine, pytest.raises(ValueError, match="archived"):
        engine.context("implement-feature", task_id=task["id"])


def test_candidate_pages_keep_old_pending_work_reachable_with_byte_limits(tmp_path):
    import json

    _, _, store, _ = project(tmp_path)
    IntegrationQueue(store.root)
    with store.connect() as db:
        for index in range(130):
            db.execute(
                "INSERT INTO engine_integrations "
                "(id,run_id,group_id,worktree,status,evidence,error,created_at) VALUES(?,?,?,?,?,?,?,?)",
                (
                    f"candidate-{index}",
                    "fixture-run",
                    "fixture-group",
                    str(store.root),
                    "awaiting_authorization" if index == 0 else "blocked",
                    json.dumps({"title": "\u754c" * 16000}),
                    "\u754c" * 4000,
                    "2026-12-03",
                ),
            )
    cursor, seen = 0, []
    while True:
        page = api.integrations(store.root, cursor=cursor)
        assert len(json.dumps(page, ensure_ascii=True)) <= 50_000
        assert 1 <= len(page["candidates"]) <= 25
        seen.extend(row["id"] for row in page["candidates"])
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert len(seen) == len(set(seen)) == 130
    assert seen[-1] == "candidate-0"


def test_no_repo_integrates_local_main_without_remote_actions(tmp_path, monkeypatch):
    value = ProjectCatalog(tmp_path / "corinthos").create("Local")
    configure_repository(value["root"], "no_repo")
    store = EngineStore(value["root"])
    git(store.source_root, "config", "user.name", "Fixture")
    git(store.source_root, "config", "user.email", "fixture@example.invalid")
    idea = store.add("idea", title="Local work")
    group = ready_group(store, idea, "Feature", "feature.py")
    import sys

    set_check(
        store.root,
        "compile",
        [sys.executable, "-c", "compile(open('feature.py').read(),'feature.py','exec')"],
    )
    monkeypatch.setattr(
        "corinthos.repositories.verify_github", lambda *_a, **_k: pytest.fail("GitHub called")
    )
    queue = IntegrationQueue(store.root)
    monkeypatch.setattr(queue, "_remote_head", lambda *_: pytest.fail("Remote queried"))
    result = queue.integrate([group["id"]], reviewer=review)
    assert result["status"] == "success", result
    assert result["groups"][0]["status"] == "integrated_local"
    assert (store.source_root / "feature.py").is_file()
    assert git(store.source_root, "rev-parse", "HEAD") == result["groups"][0]["candidate"]
    assert git(store.source_root, "status", "--porcelain") == ""
    assert git(store.source_root, "remote") == ""


def test_collaborator_publishes_only_group_pr_after_assessment(tmp_path, monkeypatch):
    source, remote, store, idea = project(tmp_path)
    original = git(remote, "rev-parse", "main")
    group = ready_group(store, idea, "Feature", "feature.py")
    branch = git(Path(group["worktree"]), "symbolic-ref", "--short", "HEAD")
    monkeypatch.setattr("corinthos.repositories.verify_github", verified)
    observed = []

    def checked(evidence):
        observed.append(evidence["candidate"])
        assert git(remote, "branch", "--list", branch) == ""
        return review(evidence)

    result = IntegrationQueue(
        store.root, publisher=lambda *_: "https://github.com/fixture/repo/pull/1"
    ).integrate([group["id"]], reviewer=checked)
    assert result["status"] == "pr_pending", result
    assert observed == [result["groups"][0]["candidate"]]
    assert git(remote, "rev-parse", "main") == original
    assert git(remote, "rev-parse", branch) == result["groups"][0]["head"]


def test_owner_waits_for_explicit_authorization_then_integrates(tmp_path, monkeypatch):
    source, remote, store, idea = project(tmp_path)
    configure_repository(store.root, "repo_owner", source)
    group = ready_group(store, idea, "Feature", "feature.py")
    original = git(remote, "rev-parse", "main")
    monkeypatch.setattr("corinthos.repositories.verify_github", verified)
    queue = IntegrationQueue(
        store.root, publisher=lambda *_: "https://github.com/fixture/repo/pull/1"
    )
    result = queue.integrate([group["id"]], reviewer=review)
    assert result["status"] == "awaiting_authorization", result
    assert git(remote, "rev-parse", "main") == original
    pending = api.integrations(str(store.root))["candidates"]
    assert pending[0]["id"] == result["groups"][0]["id"]

    def merge(record, policy):
        assert policy["github"]["account_id"] == 7
        git(source, "push", "origin", record["candidate"] + ":refs/heads/main")
        return record["candidate"]

    monkeypatch.setattr(queue, "_merge_pr", merge)
    final = queue.authorize([pending[0]["id"]])
    assert final["status"] == "success", final
    assert final["groups"][0]["status"] == "merged_remotely"
    assert git(remote, "rev-parse", "main") == result["groups"][0]["candidate"]


def test_owner_authorization_rejects_changed_head_and_mode(tmp_path, monkeypatch):
    source, remote, store, idea = project(tmp_path)
    configure_repository(store.root, "repo_owner", source)
    group = ready_group(store, idea, "Feature", "feature.py")
    monkeypatch.setattr("corinthos.repositories.verify_github", verified)
    queue = IntegrationQueue(
        store.root, publisher=lambda *_: "https://github.com/fixture/repo/pull/1"
    )
    result = queue.integrate([group["id"]], reviewer=review)
    record = result["groups"][0]
    original = git(remote, "rev-parse", "main")
    worktree = Path(group["worktree"])
    (worktree / "later.py").write_text("CHANGED = True\n")
    git(worktree, "add", "later.py")
    git(worktree, "commit", "-m", "Later change")
    monkeypatch.setattr(queue, "_merge_pr", lambda *_: pytest.fail("Stale candidate merged"))
    stale = queue.authorize([record["id"]])
    assert stale["status"] == "blocked"
    assert "head" in stale["groups"][0]["error"].lower()
    assert git(remote, "rev-parse", "main") == original
    configure_repository(store.root, "repo_collaborator", source)
    with pytest.raises(ValueError, match="Owner"):
        IntegrationQueue(store.root).authorize([record["id"]])


def test_nonactive_project_cannot_integrate_or_prepare_worker(tmp_path):
    _, _, store, idea = project(tmp_path)
    group = create_group(store.root, idea["id"], "Stopped")
    with store.connect() as db:
        db.execute("INSERT OR REPLACE INTO engine_meta VALUES('lifecycle','trashed')")
    with pytest.raises(ValueError, match="active|Trash|trashed"):
        IntegrationQueue(store.root).integrate([group["id"]], publish=False, reviewer=review)
    from corinthos.engine.workflow import CoreEngine

    with CoreEngine(store.root) as engine:
        with pytest.raises(ValueError, match="active|Trash|trashed"):
            engine.context("create-steps-list", group_id=group["id"])


@pytest.mark.parametrize("change", ["account", "base", "policy"])
def test_owner_authorization_rejects_changed_publication_binding(tmp_path, monkeypatch, change):
    source, remote, store, idea = project(tmp_path)
    configure_repository(store.root, "repo_owner", source)
    group = ready_group(store, idea, "Feature", "feature.py")
    monkeypatch.setattr("corinthos.repositories.verify_github", verified)
    queue = IntegrationQueue(
        store.root, publisher=lambda *_: "https://github.com/fixture/repo/pull/1"
    )
    record = queue.integrate([group["id"]], reviewer=review)["groups"][0]
    if change == "account":

        def changed(root, **kwargs):
            value = verified(root, **kwargs)
            value["github"]["account_id"] = 8
            return value

        monkeypatch.setattr("corinthos.repositories.verify_github", changed)
    elif change == "base":
        (source / "advanced.py").write_text("NEW = True\n")
        git(source, "add", "advanced.py")
        git(source, "commit", "-m", "Advance main")
        git(source, "push", "origin", "main")
    else:
        configure_repository(store.root, "repo_collaborator", source)
        configure_repository(store.root, "repo_owner", source)
    expected_main = git(remote, "rev-parse", "main")
    fresh_queue = IntegrationQueue(store.root)
    monkeypatch.setattr(fresh_queue, "_merge_pr", lambda *_: pytest.fail("Stale binding merged"))
    result = fresh_queue.authorize([record["id"]])
    assert result["status"] == "blocked", result
    assert change in result["groups"][0]["error"].lower()
    assert git(remote, "rev-parse", "main") == expected_main


def test_failed_assessment_never_publishes_pr(tmp_path, monkeypatch):
    _, remote, store, idea = project(tmp_path)
    group = ready_group(store, idea, "Feature", "feature.py")
    monkeypatch.setattr(
        "corinthos.repositories.verify_github",
        lambda *_a, **_k: pytest.fail("Publisher admitted failed candidate"),
    )
    result = IntegrationQueue(
        store.root, publisher=lambda *_: pytest.fail("PR published")
    ).integrate(
        [group["id"]],
        reviewer=lambda _: {"status": "changes-needed", "report": "Fix this"},
    )
    assert result["status"] == "blocked"
    assert "corinthos/group-" not in git(remote, "branch", "--list")


@pytest.mark.parametrize("validate_only", [True, False])
def test_no_repo_preserves_dirty_canonical_source_and_validate_only(
    tmp_path, monkeypatch, validate_only
):
    value = ProjectCatalog(tmp_path / "corinthos").create("Local")
    configure_repository(value["root"], "no_repo")
    store = EngineStore(value["root"])
    git(store.source_root, "config", "user.name", "Fixture")
    git(store.source_root, "config", "user.email", "fixture@example.invalid")
    idea = store.add("idea", title="Local")
    group = ready_group(store, idea, "Feature", "feature.py")
    original = git(store.source_root, "rev-parse", "HEAD")
    (store.source_root / "personal.txt").write_text("Preserve this")
    import sys

    set_check(store.root, "compile", [sys.executable, "-c", "print('checked')"])
    monkeypatch.setattr(
        "corinthos.repositories.verify_github", lambda *_a, **_k: pytest.fail("GitHub called")
    )
    result = IntegrationQueue(store.root).integrate(
        [group["id"]], publish=not validate_only, reviewer=review
    )
    assert result["status"] == ("validated" if validate_only else "blocked"), result
    assert git(store.source_root, "rev-parse", "HEAD") == original
    assert (store.source_root / "personal.txt").read_text() == "Preserve this"
    assert not (store.source_root / "feature.py").exists()


def test_owner_uses_github_merge_without_bypass_and_verifies_actual_tree(tmp_path, monkeypatch):
    source, remote, store, idea = project(tmp_path)
    configure_repository(store.root, "repo_owner", source)
    group = ready_group(store, idea, "Feature", "feature.py")
    monkeypatch.setattr("corinthos.repositories.verify_github", verified)
    queue = IntegrationQueue(
        store.root, publisher=lambda *_: "https://github.com/fixture/repo/pull/1"
    )
    record = queue.integrate([group["id"]], reviewer=review)["groups"][0]
    commands = []

    def gh(*args, **_):
        import json

        commands.append(args)
        if args[:2] == ("pr", "merge"):
            assert "--admin" not in args and "--force" not in args
            assert args[args.index("--match-head-commit") + 1] == record["head"]
            git(source, "push", "origin", record["candidate"] + ":refs/heads/main")
            return 0, ""
        merged = any(command[:2] == ("pr", "merge") for command in commands)
        return 0, json.dumps(
            {
                "state": "MERGED" if merged else "OPEN",
                "headRefOid": record["head"],
                "baseRefName": "main",
                "mergeCommit": {"oid": record["candidate"]} if merged else None,
            }
        )

    monkeypatch.setattr(queue, "_gh", gh)
    result = queue.authorize([record["id"]])
    assert result["status"] == "success", result
    assert result["groups"][0]["status"] == "merged_remotely"
    assert "not an atomic base compare" in result["groups"][0]["evidence"]["github_merge_boundary"]
    assert git(remote, "rev-parse", "main") == record["candidate"]


def test_global_trash_state_blocks_even_when_local_mirror_is_active(tmp_path):
    _, _, store, idea = project(tmp_path)
    group = create_group(store.root, idea["id"], "Stopped")
    catalog = ProjectCatalog(store.root.parents[1])
    with catalog._connect() as db:
        db.execute(
            "INSERT OR REPLACE INTO project_lifecycle(project_id,state) VALUES(?,'trashed')",
            (store.project_id,),
        )
    with pytest.raises(ValueError, match="active|Trash"):
        IntegrationQueue(store.root).preflight([group["id"]])


def test_restoring_analysis_flag_cannot_start_execution_or_manual_context(tmp_path):
    _, _, store, idea = project(tmp_path)
    group = create_group(store.root, idea["id"], "Stopped")
    with store.connect() as db:
        db.execute("INSERT OR REPLACE INTO engine_meta VALUES('lifecycle','restoring')")
    from corinthos.engine.workflow import CoreEngine

    with CoreEngine(store.root, restoring_analysis=True) as engine:
        with pytest.raises(ValueError, match="active|Trash"):
            engine.context("analyze-project")
        with pytest.raises(ValueError, match="active|Trash"):
            engine.run_groups([group["id"]], ["python"])


def test_no_repo_groups_integrate_serially_against_advanced_local_main(tmp_path):
    value = ProjectCatalog(tmp_path / "corinthos").create("Local")
    configure_repository(value["root"], "no_repo")
    store = EngineStore(value["root"])
    git(store.source_root, "config", "user.name", "Fixture")
    git(store.source_root, "config", "user.email", "fixture@example.invalid")
    idea = store.add("idea", title="Independent")
    groups = [
        ready_group(store, idea, "First", "first.py"),
        ready_group(store, idea, "Second", "second.py"),
    ]
    import sys

    set_check(
        store.root,
        "compile",
        [
            sys.executable,
            "-c",
            "from pathlib import Path; [compile(p.read_text(),str(p),'exec') for p in Path('.').glob('*.py')]",
        ],
    )
    result = IntegrationQueue(store.root).integrate(
        [group["id"] for group in groups], reviewer=review
    )
    assert result["status"] == "success", result
    first, second = result["groups"]
    assert second["base"] == first["candidate"]
    assert first["evidence"]["cohort"]["source_base"] == second["evidence"]["cohort"]["source_base"]
    assert (store.source_root / "first.py").is_file() and (
        store.source_root / "second.py"
    ).is_file()
    assert git(store.source_root, "rev-parse", "HEAD") == second["candidate"]


def test_worker_policy_binding_rejects_changed_account(tmp_path, eligible_provider):
    import json

    from corinthos.core_tooling import ToolingError
    from corinthos.engine.workflow import CoreEngine

    _, _, store, idea = project(tmp_path)
    group = create_group(store.root, idea["id"], "Group")
    with CoreEngine(store.root) as engine:
        request = engine.context("create-steps-list", group_id=group["id"])
        with store.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO engine_meta VALUES('github_verification',?)",
                (
                    json.dumps(
                        {
                            "generation": repository_snapshot(store.root)["generation"],
                            "account_id": "new-account",
                            "repository_id": "new-repository",
                        }
                    ),
                ),
            )
        with pytest.raises(ToolingError, match="policy changed"):
            engine._validate_request(request)


def test_restore_analysis_requires_both_lifecycle_states_and_bound_context(
    tmp_path, eligible_provider
):
    from corinthos.engine.execution_context import ExecutionContext, new_id
    from corinthos.engine.workflow import CoreEngine

    _, _, store, _ = project(tmp_path)
    catalog = ProjectCatalog(store.root.parents[1])
    with catalog._connect() as db:
        db.execute(
            "INSERT OR REPLACE INTO project_lifecycle(project_id,state) VALUES(?,'restoring')",
            (store.project_id,),
        )
    context = ExecutionContext(store.project_id, new_id(), str(store.source_root))
    store.new_run(context)
    with CoreEngine(store.root, restoring_analysis=True) as engine:
        with pytest.raises(ValueError, match="active"):
            engine.context("analyze-project", context=context)
        with store.connect() as db:
            db.execute("INSERT OR REPLACE INTO engine_meta VALUES('lifecycle','restoring')")
        request = engine.context("analyze-project", context=context)
        assert request["stage"] == "analyze-project"
        engine._validate_request(request)
        with pytest.raises(ValueError, match="active"):
            engine.context("add-group", idea_id=store.list("idea")[0]["id"], context=context)


def test_collaborator_can_publish_only_its_group_through_verified_owned_fork(tmp_path, monkeypatch):
    import json

    _, remote, store, idea = project(tmp_path)
    original = git(remote, "rev-parse", "main")
    group = ready_group(store, idea, "Feature", "feature.py")
    branch = git(Path(group["worktree"]), "symbolic-ref", "--short", "HEAD")

    def fork_policy(root, **kwargs):
        value = verified(root, **kwargs)
        value["github"].update(full_name="upstream/repo", can_push=False)
        return value

    monkeypatch.setattr("corinthos.repositories.verify_github", fork_policy)
    monkeypatch.setattr(
        "corinthos.repositories.github_command", lambda *args: ["fixture-gh", *args]
    )
    queue = IntegrationQueue(store.root)
    real_git = queue.git
    pushes, commands = [], []

    def local_network_edge(root, *args, **kwargs):
        target = "https://github.com/fixture/repo.git"
        if target in args:
            assert "credential.helper=" in args
            assert "credential.helper=!'fixture-gh' auth git-credential" in args
            pushes.append(args)
            return real_git(root, "push", str(remote), args[-1], **kwargs)
        return real_git(root, *args, **kwargs)

    monkeypatch.setattr(queue, "git", local_network_edge)

    def gh(*args, **_):
        commands.append(args)
        if args == ("api", "repos/fixture/repo"):
            return 0, json.dumps(
                {
                    "full_name": "fixture/repo",
                    "parent": {"id": 11},
                    "owner": {"id": 7},
                    "permissions": {"push": True},
                }
            )
        if args[:2] == ("pr", "create"):
            assert args[args.index("--head") + 1] == "fixture:" + branch
            return 0, "https://github.com/upstream/repo/pull/1"
        if args[0] == "api" and args[1].startswith("repos/upstream/repo/pulls?"):
            created = any(command[:2] == ("pr", "create") for command in commands)
            return 0, json.dumps(
                [
                    {
                        "head": {
                            "sha": git(Path(group["worktree"]), "rev-parse", "HEAD"),
                            "ref": branch,
                            "repo": {"full_name": "fixture/repo"},
                        },
                        "base": {"ref": "main", "repo": {"full_name": "upstream/repo"}},
                        "html_url": "https://github.com/upstream/repo/pull/1",
                    }
                ]
                if created
                else []
            )
        pytest.fail("Unexpected GitHub command " + repr(args))

    monkeypatch.setattr(queue, "_gh", gh)
    result = queue.integrate([group["id"]], reviewer=review)
    assert result["status"] == "pr_pending", result
    assert len(pushes) == 1 and pushes[0][-1].endswith(":refs/heads/" + branch)
    assert git(remote, "rev-parse", "main") == original


@pytest.mark.parametrize("outcome", ["different-tree", "unknown"])
def test_owner_reports_remote_merge_boundary_truthfully(tmp_path, monkeypatch, outcome):
    import json

    source, remote, store, idea = project(tmp_path)
    configure_repository(store.root, "repo_owner", source)
    group = ready_group(store, idea, "Feature", "feature.py")
    monkeypatch.setattr("corinthos.repositories.verify_github", verified)
    queue = IntegrationQueue(
        store.root, publisher=lambda *_: "https://github.com/fixture/repo/pull/1"
    )
    record = queue.integrate([group["id"]], reviewer=review)["groups"][0]
    actual = []

    def gh(*args, **_):
        if args[:2] == ("pr", "merge"):
            if outcome == "different-tree":
                (source / "concurrent.py").write_text("NEW = True\n")
                git(source, "add", "concurrent.py")
                git(source, "commit", "-m", "Concurrent base change")
                git(source, "merge", "--no-ff", "--no-edit", record["head"])
                revision = git(source, "rev-parse", "HEAD")
            else:
                revision = record["candidate"]
            git(source, "push", "origin", revision + ":refs/heads/main")
            actual.append(revision)
            if outcome == "unknown":
                raise TimeoutError("Response lost after merge request")
            return 0, ""
        return 0, json.dumps(
            {
                "state": "MERGED" if actual else "OPEN",
                "headRefOid": record["head"],
                "baseRefName": "main",
                "mergeCommit": {"oid": actual[0]} if actual else None,
            }
        )

    monkeypatch.setattr(queue, "_gh", gh)
    result = queue.authorize([record["id"]])
    assert result["status"] == "blocked", result
    assert result["groups"][0]["status"] == (
        "merged_unverified" if outcome == "different-tree" else "merge_outcome_unknown"
    )
    assert git(remote, "rev-parse", "main") == actual[0]
    assert queue._load(record["id"])["status"] == result["groups"][0]["status"]
