# SPDX-License-Identifier: MPL-2.0
import sqlite3
from pathlib import Path

import pytest

from corinthos.engine.store import EngineStore
from corinthos.projects import CONTEXT_FILES, ProjectCatalog, is_managed, read_project


def test_create_is_idempotent_and_repository_is_external(tmp_path):
    catalog = ProjectCatalog(tmp_path / "Corinthos")
    repository = tmp_path / "chosen-repository"
    repository.mkdir()
    (repository / "main.py").write_text("print('untouched')\n", encoding="utf-8")
    first = catalog.create("Project", "User purpose", repository)
    root = Path(first["root"])
    project_doc = root / "context/PROJECT.md"
    project_doc.write_text("# My edited project\n", encoding="utf-8")
    second = catalog.create("Project", "New supplied description", repository)
    assert first["project_id"] == second["project_id"]
    assert project_doc.read_text(encoding="utf-8") == "# My edited project\n"
    assert {path.name for path in (root / "context").iterdir()} == set(CONTEXT_FILES)
    assert not (root / "repo").exists()
    assert read_project(root)["repository"] == str(repository)
    assert is_managed(root)
    store = EngineStore(root)
    assert store.base == root / "agents/state"
    assert store.source_root == repository
    assert store.cache == root / "agents/cache"
    assert catalog.database == catalog.home / "state/corinthos.sqlite3"
    assert not list(repository.iterdir()) == []
    assert (repository / "main.py").read_text(encoding="utf-8") == "print('untouched')\n"


def test_default_catalog_uses_explicit_corinthos_home(tmp_path, monkeypatch):
    monkeypatch.setenv("CORINTHOS_HOME", str(tmp_path / "chosen-home"))
    assert ProjectCatalog().home == tmp_path / "chosen-home"


def test_relink_preserves_identity_and_checks_external_path(tmp_path):
    catalog = ProjectCatalog(tmp_path / "Corinthos")
    repo = tmp_path / "source"
    repo.mkdir()
    project = catalog.create("Project", repository=repo)
    moved = tmp_path / "moved-source"
    repo.rename(moved)
    updated = catalog.relink(project["project_id"], moved)
    assert updated["repository"] == str(moved)
    assert updated["project_id"] == project["project_id"]
    with pytest.raises(ValueError):
        catalog.relink(project["project_id"], tmp_path / "missing")
    assert catalog.get(project["project_id"])["repository"] == str(moved)


def test_failed_import_retains_description_and_retries_same_identity(tmp_path):
    catalog = ProjectCatalog(tmp_path / "Corinthos")
    repo = tmp_path / "source"
    repo.mkdir()

    def fail(project):
        raise RuntimeError("Graph unavailable")

    failed = catalog.import_project(repo, description="User intent", analyzer=fail)
    assert failed["status"] == "failed"
    assert "Graph unavailable" in failed["import_error"]
    root = Path(failed["root"])
    assert "User intent" in (root / "context/PROJECT.md").read_text(encoding="utf-8")
    result = catalog.retry_import(
        failed["project_id"],
        analyzer=lambda project: {"ANALYSIS.md": "# Verified technical analysis\n"},
    )
    assert result["project_id"] == failed["project_id"]
    assert result["status"] == "ready"
    assert result["import_error"] is None
    assert "Verified" in (root / "context/ANALYSIS.md").read_text(encoding="utf-8")


def test_reimport_preserves_authored_docs_and_last_good_analysis(tmp_path):
    catalog = ProjectCatalog(tmp_path / "Corinthos")
    repo = tmp_path / "source"
    repo.mkdir()
    first = catalog.import_project(
        repo, description="User intent", analyzer=lambda project: {"ANALYSIS.md": "Good analysis"}
    )
    root = Path(first["root"])
    authored = root / "context/ARCHITECTURE.md"
    authored.write_text("# My architecture edits", encoding="utf-8")

    def fail(project):
        raise RuntimeError("Analysis interrupted")

    failed = catalog.import_project(repo, analyzer=fail)
    assert failed["project_id"] == first["project_id"]
    assert failed["status"] == "ready"
    assert "interrupted" in failed["import_error"]
    assert (root / "context/ANALYSIS.md").read_text(encoding="utf-8") == "Good analysis"
    refreshed = catalog.import_project(
        repo,
        analyzer=lambda project: {
            "ARCHITECTURE.md": "Generated replacement",
            "ANALYSIS.md": "New analysis",
        },
    )
    assert refreshed["status"] == "ready"
    assert authored.read_text(encoding="utf-8") == "# My architecture edits"
    assert (root / "context/ANALYSIS.md").read_text(encoding="utf-8") == "New analysis"
    assert list((root / "agents").rglob("ARCHITECTURE.md"))


def test_invalid_analysis_cannot_add_context_documents(tmp_path):
    catalog = ProjectCatalog(tmp_path / "Corinthos")
    repo = tmp_path / "source"
    repo.mkdir()
    failed = catalog.import_project(repo, analyzer=lambda project: {"../escape.md": "bad"})
    assert failed["status"] == "failed"
    root = Path(failed["root"])
    assert {p.name for p in (root / "context").iterdir()} == set(CONTEXT_FILES)
    assert not (root / "escape.md").exists()


def test_discard_removes_only_owned_unchanged_files(tmp_path):
    catalog = ProjectCatalog(tmp_path / "Corinthos")
    repo = tmp_path / "source"
    repo.mkdir()
    original = repo / "keep.txt"
    original.write_text("external", encoding="utf-8")

    def fail(project):
        raise RuntimeError("failed")

    failed = catalog.import_project(repo, analyzer=fail)
    root = Path(failed["root"])
    custom = root / "agents/personal.md"
    custom.write_text("user addition", encoding="utf-8")
    edited = root / "context/PROJECT.md"
    edited.write_text("User edited after failure", encoding="utf-8")
    result = catalog.discard_import(failed["project_id"])
    assert result["status"] == "discarded"
    assert custom.read_text(encoding="utf-8") == "user addition"
    assert edited.read_text(encoding="utf-8") == "User edited after failure"
    assert original.read_text(encoding="utf-8") == "external"
    assert not catalog.list()


def test_ready_project_cannot_be_discarded_as_incomplete_import(tmp_path):
    catalog = ProjectCatalog(tmp_path / "Corinthos")
    repo = tmp_path / "source"
    repo.mkdir()
    ready = catalog.import_project(repo, analyzer=lambda project: {"ANALYSIS.md": "Good"})
    with pytest.raises(ValueError, match="incomplete"):
        catalog.discard_import(ready["project_id"])
    assert catalog.get(ready["project_id"])["status"] == "ready"


def test_explicit_migration_copies_history_and_preserves_legacy_source(tmp_path):
    source = tmp_path / "legacy"
    source.mkdir()
    repo = source / "repo"
    repo.mkdir()
    legacy = EngineStore.initialize(source)
    idea = legacy.add("idea", title="Keep history")
    group = legacy.add("group", title="Group", idea_id=idea["id"], worktree=str(repo))
    task = legacy.add("task", title="Task", group_id=group["id"], description="Original")
    attempt = legacy.attempt(task["id"])
    legacy.report(attempt["id"], "implementation", "History", "success")
    with legacy.connect() as db:
        db.execute(
            "INSERT INTO engine_requests VALUES(?,?,?,?,?,?,?,?,?)",
            (
                "old-request",
                "implement-feature",
                task["id"],
                attempt["id"],
                None,
                "{}",
                "prepared",
                None,
                "2026-11-30",
            ),
        )
    with sqlite3.connect(legacy.base / "checkpoints.sqlite3") as db:
        db.execute("CREATE TABLE retained(value TEXT)")
        db.execute("INSERT INTO retained VALUES ('checkpoint')")
    catalog = ProjectCatalog(tmp_path / "Corinthos")
    migrated = catalog.migrate(source)
    new_store = EngineStore(migrated["root"])
    assert migrated["project_id"] == legacy.project_id
    assert new_store.get("idea", idea["id"])["title"] == "Keep history"
    assert new_store.reports(attempt["id"])[0]["body"] == "History"
    assert new_store.source_root == repo
    with new_store.connect() as db:
        assert (
            db.execute("SELECT status FROM engine_requests WHERE id='old-request'").fetchone()[0]
            == "interrupted"
        )
    with legacy.connect() as db:
        assert (
            db.execute("SELECT status FROM engine_requests WHERE id='old-request'").fetchone()[0]
            == "prepared"
        )
    with sqlite3.connect(new_store.base / "checkpoints.sqlite3") as db:
        assert db.execute("SELECT value FROM retained").fetchone()[0] == "checkpoint"
    assert EngineStore(source).project_id == legacy.project_id
    assert catalog.migrate(source)["root"] == migrated["root"]


def test_catalog_has_no_authoritative_repository_copy(tmp_path):
    catalog = ProjectCatalog(tmp_path / "Corinthos")
    catalog.create("Project")
    with sqlite3.connect(catalog.database) as db:
        columns = {row[1] for row in db.execute("PRAGMA table_info(projects)")}
    assert "repository" not in columns
    assert "repo_path" not in columns


def test_discard_preserves_user_added_sqlite_data(tmp_path):
    catalog = ProjectCatalog(tmp_path / "Corinthos")
    repo = tmp_path / "source"
    repo.mkdir()
    failed = catalog.import_project(repo)
    root = Path(failed["root"])
    store = EngineStore(root)
    with store.connect() as db:
        db.execute("CREATE TABLE user_notes(body TEXT)")
        db.execute("INSERT INTO user_notes VALUES ('keep my addition')")
    catalog.discard_import(failed["project_id"])
    with sqlite3.connect(store.database) as db:
        assert db.execute("SELECT body FROM user_notes").fetchone()[0] == "keep my addition"


def test_failed_publication_restores_last_good_context(tmp_path, monkeypatch):
    from corinthos import projects

    catalog = ProjectCatalog(tmp_path / "Corinthos")
    repo = tmp_path / "source"
    repo.mkdir()
    ready = catalog.import_project(
        repo,
        analyzer=lambda project: {
            "ANALYSIS.md": "Old analysis",
            "ARCHITECTURE.md": "Old architecture",
        },
    )
    root = Path(ready["root"])
    original_write = projects._write

    def fail_architecture(path, body):
        if Path(path).name == "ARCHITECTURE.md" and body == "New architecture":
            raise OSError("write interrupted")
        original_write(path, body)

    monkeypatch.setattr(projects, "_write", fail_architecture)
    failed = catalog.import_project(
        repo,
        analyzer=lambda project: {
            "ANALYSIS.md": "New analysis",
            "ARCHITECTURE.md": "New architecture",
        },
    )
    assert failed["status"] == "ready"
    assert "interrupted" in failed["import_error"]
    assert (root / "context/ANALYSIS.md").read_text(encoding="utf-8") == "Old analysis"
    assert (root / "context/ARCHITECTURE.md").read_text(encoding="utf-8") == "Old architecture"


def test_retry_recovers_interrupted_publication_before_analysis(tmp_path, monkeypatch):
    from corinthos import projects

    catalog = ProjectCatalog(tmp_path / "Corinthos")
    repo = tmp_path / "source"
    repo.mkdir()
    ready = catalog.import_project(
        repo,
        analyzer=lambda project: {
            "ANALYSIS.md": "Old analysis",
            "ARCHITECTURE.md": "Old architecture",
        },
    )
    root = Path(ready["root"])
    original_write = projects._write

    def interrupt(path, body):
        if Path(path).name == "ARCHITECTURE.md" and body == "Interrupted architecture":
            raise SystemExit("simulate process exit")
        original_write(path, body)

    monkeypatch.setattr(projects, "_write", interrupt)
    with pytest.raises(SystemExit):
        catalog.import_project(
            repo,
            analyzer=lambda project: {
                "ANALYSIS.md": "Interrupted analysis",
                "ARCHITECTURE.md": "Interrupted architecture",
            },
        )
    assert (root / "context/ANALYSIS.md").read_text(encoding="utf-8") == "Interrupted analysis"
    monkeypatch.setattr(projects, "_write", original_write)

    def fail_after_recovery(project):
        assert (root / "context/ANALYSIS.md").read_text(encoding="utf-8") == "Old analysis"
        raise RuntimeError("retry analysis unavailable")

    result = catalog.retry_import(ready["project_id"], analyzer=fail_after_recovery)
    assert result["status"] == "ready"
    assert "retry analysis unavailable" in result["import_error"]


def test_imports_with_same_folder_name_have_separate_stable_identities(tmp_path):
    catalog = ProjectCatalog(tmp_path / "Corinthos")
    first_repo = tmp_path / "one/repo"
    second_repo = tmp_path / "two/repo"
    first_repo.mkdir(parents=True)
    second_repo.mkdir(parents=True)
    first = catalog.import_project(first_repo, analyzer=lambda project: {"ANALYSIS.md": "one"})
    second = catalog.import_project(second_repo, analyzer=lambda project: {"ANALYSIS.md": "two"})
    assert first["project_id"] != second["project_id"]
    repeated = catalog.import_project(first_repo, analyzer=lambda project: {"ANALYSIS.md": "one"})
    assert repeated["project_id"] == first["project_id"]
