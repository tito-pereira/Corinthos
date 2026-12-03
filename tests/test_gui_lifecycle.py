# SPDX-License-Identifier: MPL-2.0
from pathlib import Path

import pytest

from corinthos import gui
from corinthos.application.service import invoke
from corinthos.engine.store import EngineStore
from corinthos.projects import ProjectCatalog


@pytest.fixture
def project(tmp_path, monkeypatch, eligible_provider):
    monkeypatch.setenv("CORINTHOS_HOME", str(tmp_path / "home"))
    eligible_provider()
    monkeypatch.setattr(gui, "_launch_operation", lambda identity: None)
    return gui.project_ref(ProjectCatalog().create("Lifecycle", "Purpose")["root"])


def perform(value):
    assert value["ok"], value
    identity = value["value"]["operation_id"]
    gui.perform(identity)
    return gui._view_op(gui._read_op(identity))


def test_trash_restore_uses_async_worker_and_same_identity_slot(project):
    op = invoke("gui.lifecycle", {"project": project, "action": "trash"})
    assert op["ok"], op
    assert ProjectCatalog().get(project["project_id"])["lifecycle"] == "active"
    result = perform(op)
    assert result["status"] == "SUCCEEDED", result
    assert result["project"] is None
    assert gui.trash_list()["total"] == 1
    assert gui.atlas()["projects"] == []
    assert Path(project["repository"]).is_dir()
    inspection = perform(invoke("gui.lifecycle", {"project": project, "action": "inspect"}))
    assert inspection["result"]["inspection"]["identified"]
    result = perform(
        invoke(
            "gui.lifecycle",
            {
                "project": project,
                "action": "restore",
                "strategy": "maintain",
                "atlas_slot": 4,
            },
        )
    )
    assert result["status"] == "SUCCEEDED", result
    assert result["project"]["project_id"] == project["project_id"]
    assert gui.atlas()["projects"][0]["atlas_slot"] == 4
    assert gui.trash_list()["total"] == 0


def test_lifecycle_rejects_forged_binding_and_purge_requires_trash(project):
    assert (
        invoke(
            "gui.lifecycle",
            {"project": {**project, "root": str(Path(project["root"]).parent)}, "action": "trash"},
        )["ok"]
        is False
    )
    result = perform(invoke("gui.lifecycle", {"project": project, "action": "purge"}))
    assert result["status"] == "FAILED"
    assert Path(project["repository"]).is_dir()


def test_archived_groups_are_not_listed_or_executable(project, tmp_path):
    store = EngineStore(project["root"])
    idea = store.add("idea", title="Idea", description="")
    work = tmp_path / "work"
    work.mkdir()
    store.add("group", idea_id=idea["id"], title="Old", worktree=str(work), status="archived")
    assert gui.summary(project, "tasks")["items"] == []
    assert gui.summary(project, "tasks")["groups"] == []


def test_repository_snapshot_and_owner_authorization_have_explicit_admission(project, monkeypatch):
    snapshot = invoke("gui.repository.get", {"project": project})
    assert snapshot["ok"], snapshot
    assert snapshot["value"]["mode"] == "no_repo"
    from corinthos import provider_service

    monkeypatch.setattr(
        provider_service,
        "require_access",
        lambda: (_ for _ in ()).throw(ValueError("Paid required")),
    )
    assert invoke("gui.lifecycle", {"project": project, "action": "trash"}) == {
        "ok": False,
        "error": "Paid required",
    }
    assert invoke(
        "gui.integrations.authorize", {"project": project, "candidate_ids": ["candidate"]}
    ) == {"ok": False, "error": "Paid required"}


@pytest.mark.parametrize(
    "status,integrated",
    [
        ("integrated_local", True),
        ("merged_remotely", True),
        ("pr_pending", False),
        ("awaiting_authorization", False),
        ("awaiting_github_merge", False),
        ("merged_unverified", False),
        ("merge_outcome_unknown", False),
        ("validated", False),
    ],
)
def test_run_card_integration_requires_a_verified_completion(project, status, integrated):
    from corinthos.engine.execution_context import ExecutionContext, new_id
    from corinthos.engine.integration import IntegrationQueue

    store = EngineStore(project["root"])
    context = ExecutionContext(store.project_id, new_id(), str(store.source_root))
    store.new_run(context)
    store.finish_run(context.run_id, "success")
    IntegrationQueue(store.root)
    with store.connect() as db:
        db.execute(
            "INSERT INTO engine_integrations VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                new_id(),
                context.run_id,
                "group",
                str(store.source_root),
                "head",
                "base",
                "candidate",
                status,
                None,
                "{}",
                None,
                "2026-12-03",
            ),
        )
    assert gui.run_get(project, context.run_id)["integrated"] is integrated
