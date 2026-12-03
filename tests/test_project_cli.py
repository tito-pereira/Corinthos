# SPDX-License-Identifier: MPL-2.0
import json

import pytest

from corinthos.project_cli import main

pytestmark = pytest.mark.usefixtures("eligible_provider")


def test_create_show_and_external_relink_share_catalog(tmp_path, capsys):
    home = tmp_path / "corinthos"
    repo = tmp_path / "source"
    repo.mkdir()
    assert main(["create", "--home", str(home), "--name", "Example"]) == 0
    project = json.loads(capsys.readouterr().out)
    identity = project["project_id"]
    assert (
        main(["relink", "--home", str(home), "--project-id", identity, "--repository", str(repo)])
        == 0
    )
    linked = json.loads(capsys.readouterr().out)
    assert linked["repository"] == str(repo)
    assert main(["show", "--home", str(home), "--project-id", identity]) == 0
    assert json.loads(capsys.readouterr().out)["project_id"] == identity
    assert not (repo / "context").exists()


def test_no_repo_cli_trash_restore_and_confirmed_purge(tmp_path, capsys):
    from pathlib import Path

    home = tmp_path / "corinthos"
    assert main(["create", "--home", str(home), "--name", "Local", "--mode", "no_repo"]) == 0
    project = json.loads(capsys.readouterr().out)
    identity = project["project_id"]
    source = Path(project["repository"])
    (source / "kept.txt").write_text("My only source")
    selected = ["--home", str(home), "--project-id", identity]
    assert main(["trash", *selected]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "trashed"
    assert main(["list", "--home", str(home)]) == 0
    assert not json.loads(capsys.readouterr().out)["projects"]
    assert main(["trashed", "--home", str(home)]) == 0
    assert json.loads(capsys.readouterr().out)["projects"][0]["project_id"] == identity
    assert main(["restore-inspect", *selected]) == 0
    assert json.loads(capsys.readouterr().out)["identified"] is True
    assert main(["restore", *selected, "--atlas-slot", "0"]) == 0
    assert json.loads(capsys.readouterr().out)["project"]["project_id"] == identity
    assert (source / "kept.txt").read_text() == "My only source"
    assert main(["trash", *selected]) == 0
    capsys.readouterr()
    assert main(["purge", *selected]) == 1
    assert "--confirm" in capsys.readouterr().err
    assert source.is_dir()
    assert main(["purge", *selected, "--confirm"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "purged"
    assert not Path(project["root"]).exists()
