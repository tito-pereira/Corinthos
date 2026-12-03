# SPDX-License-Identifier: MPL-2.0
import json
import shutil
import subprocess
import sys
from concurrent.futures import CancelledError

import pytest

from corinthos.engine.store import EngineStore
from corinthos.projects import ProjectCatalog
from corinthos.repositories import (
    capture_repository_clues,
    configure_repository,
    github_repository_name,
    repository_snapshot,
    verify_github,
    verify_repository_clues,
)


def git(root, *args):
    return subprocess.check_output(
        ["git", "-C", str(root), *args], text=True, stderr=subprocess.STDOUT
    ).strip()


def project(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    return ProjectCatalog(tmp_path / "Corinthos").create("Example", repository=source), source


def test_existing_external_project_defaults_to_collaborator_without_network(tmp_path):
    value, source = project(tmp_path)
    snapshot = repository_snapshot(value["root"])
    assert snapshot["mode"] == "repo_collaborator"
    assert snapshot["source_kind"] == "external"
    assert snapshot["repository"] == str(source)
    assert snapshot["github"]["connected"] is False
    assert snapshot["generation"] == repository_snapshot(value["root"])["generation"]


def test_mode_change_invalidates_admitted_requests_and_does_not_store_credentials(tmp_path):
    value, source = project(tmp_path)
    store = EngineStore(value["root"])
    with store.connect() as db:
        db.execute(
            "INSERT INTO engine_requests(id,stage,payload,status,created_at) VALUES(?,?,?,?,?)",
            ("old-request", "implement-feature", "{}", "dispatched", "today"),
        )
    old = repository_snapshot(store.root)
    updated = configure_repository(store.root, "repo_owner", source)
    assert updated["mode"] == "repo_owner"
    assert updated["generation"] != old["generation"]
    assert updated["github"]["connected"] is False
    with store.connect() as db:
        assert db.execute("SELECT status FROM engine_requests").fetchone()[0] == "interrupted"
    assert "token" not in json.dumps(updated).lower()


def test_github_remote_identity_normalizes_transport_and_rejects_embedded_credentials():
    assert github_repository_name("git@github.com:Owner/Project.git") == "owner/project"
    assert github_repository_name("https://github.com/Owner/Project.git") == "owner/project"
    assert github_repository_name("https://secret@github.com/Owner/Project.git") is None
    assert github_repository_name("https://not-github.com/Owner/Project") is None


def test_changed_local_files_preserve_repository_continuity(tmp_path):
    _, source = project(tmp_path)
    git(source, "init", "-b", "main")
    git(
        source,
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.invalid",
        "commit",
        "--allow-empty",
        "-m",
        "initial",
    )
    git(source, "remote", "add", "origin", "https://github.com/example/project.git")
    saved = capture_repository_clues(source)
    (source / "new.py").write_text("first = 1\n", encoding="utf-8")
    checked = verify_repository_clues(source, saved)
    assert checked["identified"] is True
    assert checked["source_changed"] is True
    (source / "new.py").write_text("first = 2\n", encoding="utf-8")
    assert capture_repository_clues(source)["fingerprint"] != checked["current"]["fingerprint"]
    git(source, "remote", "set-url", "origin", "https://github.com/example/unrelated.git")
    assert verify_repository_clues(source, saved)["identified"] is False


def test_github_capability_verification_binds_to_generation(tmp_path, monkeypatch):
    from corinthos import repositories

    value, source = project(tmp_path)
    git(source, "init", "-b", "main")
    git(source, "remote", "add", "origin", "https://github.com/example/project.git")
    configure_repository(value["root"], "repo_owner", source)
    replies = [
        {"id": 12, "login": "example"},
        {
            "id": 42,
            "full_name": "example/project",
            "owner": {"id": 12},
            "permissions": {"push": True, "admin": True},
            "archived": False,
        },
    ]
    monkeypatch.setattr(repositories, "_gh_json", lambda *args, **kwargs: replies.pop(0))
    checked = verify_github(value["root"])
    assert checked["github"]["connected"] is True
    assert checked["github"]["repository_id"] == "42"
    assert checked["github"]["account_id"] == "12"
    assert checked["github"]["can_merge"] is True
    assert checked["github"]["generation"] == checked["generation"]
    assert repository_snapshot(value["root"])["github"] == checked["github"]


def test_github_failure_does_not_turn_stored_owner_mode_into_permission(tmp_path, monkeypatch):
    from corinthos import repositories

    value, source = project(tmp_path)
    git(source, "init", "-b", "main")
    git(source, "remote", "add", "origin", "https://github.com/example/project.git")
    configure_repository(value["root"], "repo_owner", source)
    monkeypatch.setattr(
        repositories,
        "_gh_json",
        lambda *args, **kwargs: (_ for _ in ()).throw(ValueError("Unavailable")),
    )
    checked = verify_github(value["root"])
    assert checked["mode"] == "repo_owner"
    assert checked["github"]["connected"] is False
    assert checked["github"]["can_merge"] is False


def test_invalid_mode_is_rejected_before_binding_changes(tmp_path):
    value, source = project(tmp_path)
    before = repository_snapshot(value["root"])
    with pytest.raises(ValueError, match="repository mode"):
        configure_repository(value["root"], "administrator", source)
    assert repository_snapshot(value["root"]) == before


def test_login_reports_device_code_and_cancellation_reaps_process(tmp_path, monkeypatch):
    from corinthos import repositories

    value, source = project(tmp_path)
    configure_repository(value["root"], "repo_collaborator", source)
    script = tmp_path / "login.py"
    script.write_text(
        "import time\nprint('First copy your one-time code: ABCD-EFGH', flush=True)\ntime.sleep(30)\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        repositories, "verify_github", lambda *args, **kwargs: {"github": {"connected": False}}
    )
    monkeypatch.setattr(
        repositories, "github_command", lambda *arguments: [sys.executable, str(script)]
    )
    observed = []
    with pytest.raises(CancelledError, match="cancelled"):
        repositories.connect_github(
            value["root"],
            observer=observed.append,
            cancelled=lambda: any(event.get("user_code") for event in observed),
        )
    assert any(event.get("user_code") == "ABCD-EFGH" for event in observed)
    assert all("ABCD-EFGH" not in event["message"] for event in observed)


def test_github_executable_uses_explicit_native_path(tmp_path, monkeypatch):
    from corinthos.repositories import github_command

    executable = tmp_path / "native.exe"
    shutil.copy2(sys.executable, executable)
    monkeypatch.setenv("CORINTHOS_GH", str(executable))
    assert github_command("api", "user") == [str(executable), "api", "user"]
