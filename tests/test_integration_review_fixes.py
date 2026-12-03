# SPDX-License-Identifier: MPL-2.0
import json

import pytest
from test_repository_integration_modes import review, verified
from test_serial_codemaster import git, project, ready_group

from corinthos.engine import api
from corinthos.engine.integration import IntegrationQueue
from corinthos.repositories import configure_repository


def pending_owner(tmp_path, monkeypatch):
    source, remote, store, idea = project(tmp_path)
    configure_repository(store.root, "repo_owner", source)
    group = ready_group(store, idea, "Feature", "feature.py")
    monkeypatch.setattr("corinthos.repositories.verify_github", verified)
    queue = IntegrationQueue(
        store.root, publisher=lambda *_: "https://github.com/fixture/repo/pull/1"
    )
    record = queue.integrate([group["id"]], reviewer=review)["groups"][0]
    return source, remote, store, group, queue, record


def test_status_updates_do_not_move_unread_candidates_between_pages(tmp_path):
    _, _, store, _ = project(tmp_path)
    queue = IntegrationQueue(store.root)
    with store.connect() as db:
        for index in range(35):
            db.execute(
                "INSERT INTO engine_integrations "
                "(id,run_id,group_id,worktree,status,evidence,created_at) VALUES(?,?,?,?,?,?,?)",
                (
                    f"candidate-{index}",
                    "run",
                    "group",
                    str(store.root),
                    "blocked",
                    "{}",
                    "2026-12-03",
                ),
            )
    first = api.integrations(store.root)
    unread = queue._load("candidate-0")
    unread["status"] = "awaiting_authorization"
    queue._persist(unread)
    seen = [row["id"] for row in first["candidates"]]
    cursor = first["next_cursor"]
    while cursor is not None:
        page = api.integrations(store.root, cursor=cursor)
        seen.extend(row["id"] for row in page["candidates"])
        cursor = page["next_cursor"]
    assert len(seen) == len(set(seen)) == 35
    assert "candidate-0" in seen


@pytest.mark.parametrize(
    "status",
    ["merge_requested", "merge_outcome_unknown", "awaiting_github_merge", "merged_unverified"],
)
def test_reconcile_verifies_later_merge_without_sending_another_request(
    tmp_path, monkeypatch, status
):
    source, remote, store, group, queue, record = pending_owner(tmp_path, monkeypatch)
    record["status"] = status
    queue._persist(record)
    git(source, "push", "origin", record["candidate"] + ":refs/heads/main")
    calls = []

    def gh(*args, **_):
        calls.append(args)
        assert args[:2] == ("pr", "view"), "Reconciliation must never request a merge"
        return 0, json.dumps(
            {
                "state": "MERGED",
                "headRefOid": record["head"],
                "baseRefName": "main",
                "mergeCommit": {"oid": record["candidate"]},
            }
        )

    monkeypatch.setattr(queue, "_gh", gh)
    result = queue.reconcile([record["id"]])
    assert result["status"] == "success", result
    assert result["groups"][0]["status"] == "merged_remotely"
    assert store.get("group", group["id"])["status"] == "integrated"
    assert git(remote, "rev-parse", "main") == record["candidate"]
    assert calls and all(args[:2] == ("pr", "view") for args in calls)


@pytest.mark.parametrize(
    "status", ["merge_requested", "merge_outcome_unknown", "awaiting_github_merge"]
)
def test_reconcile_open_pr_does_not_invent_an_accepted_merge_request(tmp_path, monkeypatch, status):
    _, _, store, group, queue, record = pending_owner(tmp_path, monkeypatch)
    record["status"] = status
    queue._persist(record)
    if status == "awaiting_github_merge":

        def read_only(root, **kwargs):
            value = verified(root, **kwargs)
            value["github"].update(can_open_pr=False, can_merge=False)
            return value

        monkeypatch.setattr("corinthos.repositories.verify_github", read_only)

    def gh(*args, **_):
        assert args[:2] == ("pr", "view")
        return 0, json.dumps(
            {
                "state": "OPEN",
                "headRefOid": record["head"],
                "baseRefName": "main",
                "mergeCommit": None,
            }
        )

    monkeypatch.setattr(IntegrationQueue, "_gh", lambda self, *args, **kwargs: gh(*args, **kwargs))
    result = api.reconcile_integrations(store.root, [record["id"]])
    expected = (
        "awaiting_github_merge" if status == "awaiting_github_merge" else "merge_outcome_unknown"
    )
    assert result["groups"][0]["status"] == expected
    assert "evidence" not in result["groups"][0]
    retained = queue._load(record["id"])
    assert retained["evidence"]["last_github_observation"]["state"] == "OPEN"
    assert store.get("group", group["id"])["status"] != "integrated"


@pytest.mark.parametrize(
    "failure,status",
    [
        ("different-tree", "merge_outcome_unknown"),
        ("different-account", "merge_outcome_unknown"),
        ("different-account", "awaiting_github_merge"),
    ],
)
def test_reconcile_retains_unverified_outcome_for_invalid_remote_evidence(
    tmp_path, monkeypatch, failure, status
):
    source, _, store, _, queue, record = pending_owner(tmp_path, monkeypatch)
    record["status"] = status
    queue._persist(record)
    if failure == "different-tree":
        (source / "concurrent.py").write_text("NEW = True\n")
        git(source, "add", "concurrent.py")
        git(source, "commit", "-m", "Concurrent change")
        git(source, "merge", "--no-ff", "--no-edit", record["head"])
        merged = git(source, "rev-parse", "HEAD")
        git(source, "push", "origin", "main")
    else:
        merged = record["candidate"]

        def changed(root, **kwargs):
            value = verified(root, **kwargs)
            value["github"]["account_id"] = 8
            return value

        monkeypatch.setattr("corinthos.repositories.verify_github", changed)

    def gh(*args, **_):
        assert args[:2] == ("pr", "view")
        if failure == "different-account":
            pytest.fail("Changed account must not query or mutate the saved PR")
        return 0, json.dumps(
            {
                "state": "MERGED",
                "headRefOid": record["head"],
                "baseRefName": "main",
                "mergeCommit": {"oid": merged},
            }
        )

    monkeypatch.setattr(queue, "_gh", gh)
    result = queue.reconcile([record["id"]])
    assert result["status"] == "blocked"
    assert result["groups"][0]["status"] == (
        "merged_unverified" if failure == "different-tree" else status
    )
    assert store.get("group", record["group_id"])["status"] != "integrated"
    assert result["groups"][0]["error"]


def test_archived_candidates_keep_their_outcome_and_cannot_authorize(tmp_path, monkeypatch):
    _, _, _, _, queue, record = pending_owner(tmp_path, monkeypatch)
    record["evidence"]["archived"] = True
    queue._persist(record)
    assert queue.summary(record)["archived"] is True
    monkeypatch.setattr(queue, "_merge_pr", lambda *_: pytest.fail("Archived candidate merged"))
    with pytest.raises(ValueError, match="archived|Archived"):
        queue.authorize([record["id"]])
    assert queue._load(record["id"])["status"] == "awaiting_authorization"
    with pytest.raises(ValueError, match="archived|Archived"):
        queue.reconcile([record["id"]])
    assert queue._load(record["id"])["status"] == "awaiting_authorization"


def test_authorization_replay_never_replaces_recorded_remote_outcomes(tmp_path, monkeypatch):
    _, _, _, _, queue, record = pending_owner(tmp_path, monkeypatch)
    monkeypatch.setattr(queue, "_merge_pr", lambda *_: pytest.fail("Replayed merge request"))
    for status in ("merged_remotely", "awaiting_github_merge", "merge_outcome_unknown"):
        record["status"] = status
        queue._persist(record)
        with pytest.raises(ValueError, match="awaiting user authorization"):
            queue.authorize([record["id"]])
        assert queue._load(record["id"])["status"] == status


def test_reconcile_does_not_mark_new_group_work_integrated(tmp_path, monkeypatch):
    source, _, store, group, queue, record = pending_owner(tmp_path, monkeypatch)
    record["status"] = "awaiting_github_merge"
    queue._persist(record)
    store.add("task", group_id=group["id"], title="New work", description="Still pending")
    git(source, "push", "origin", record["candidate"] + ":refs/heads/main")

    def gh(*args, **_):
        assert args[:2] == ("pr", "view")
        return 0, json.dumps(
            {
                "state": "MERGED",
                "headRefOid": record["head"],
                "baseRefName": "main",
                "mergeCommit": {"oid": record["candidate"]},
            }
        )

    monkeypatch.setattr(queue, "_gh", gh)
    result = queue.reconcile([record["id"]])
    assert result["groups"][0]["status"] == "merged_remotely"
    assert store.get("group", group["id"])["status"] != "integrated"
