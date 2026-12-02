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
