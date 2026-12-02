# SPDX-License-Identifier: MPL-2.0
import sys

from corinthos.projects import ProjectCatalog
from corinthos.testing import checks, remove_check, run_checks, set_check, sync_ci


def test_checks_run_in_external_repository_and_report_real_failure(tmp_path):
    repo = tmp_path / "source"
    repo.mkdir()
    project = ProjectCatalog(tmp_path / "corinthos").create("Example", repository=repo)
    root = project["root"]
    assert run_checks(root)["status"] == "blocked"
    set_check(
        root,
        "working-directory",
        [sys.executable, "-c", "from pathlib import Path; assert Path('marker').is_file()"],
    )
    (repo / "marker").write_text("source")
    assert run_checks(root)["status"] == "success"
    set_check(root, "failure", [sys.executable, "-c", "raise SystemExit(7)"])
    failed = run_checks(root)
    assert failed["status"] == "changes-needed"
    assert failed["checks"][-1]["returncode"] == 7
    remove_check(root, "failure")
    assert len(checks(root)) == 1


def test_ci_sync_is_explicit_and_does_not_replace_repository_files(tmp_path):
    repo = tmp_path / "source"
    repo.mkdir()
    project = ProjectCatalog(tmp_path / "corinthos").create("Example", repository=repo)
    from pathlib import Path

    source = Path(project["root"]) / "testing/.github/workflows/check.yml"
    source.parent.mkdir(parents=True)
    source.write_text("name: checks\n")
    result = sync_ci(project["root"], [".github/workflows/check.yml"])
    assert result["paths"] == [".github/workflows/check.yml"]
    assert (repo / ".github/workflows/check.yml").read_text() == source.read_text()
