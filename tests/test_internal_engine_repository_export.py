# SPDX-License-Identifier: MPL-2.0
import os
import runpy
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def external_export_directory():
    # CI's pytest base directory is deliberately inside the source checkout.
    with tempfile.TemporaryDirectory(prefix="corinthos-repository-export-test-") as temporary:
        yield Path(temporary)


def test_exported_engine_can_configure_repository_without_source_checkout(
    tmp_path, external_export_directory
):
    exported = external_export_directory / "manual"
    runpy.run_path(str(ROOT / "tools/export_internal_engine.py"))["export_engine"](ROOT, exported)
    source = tmp_path / "source"
    source.mkdir()
    (source / "example.py").write_text("def example():\n    return 1\n")
    script = """
import sys
from pathlib import Path
sys.path.insert(0, str(Path(sys.argv[1]) / 'src'))
from corinthos.projects import ProjectCatalog
from corinthos.repositories import configure_repository
source = Path(sys.argv[2])
project = ProjectCatalog(Path(sys.argv[3])).create('Export fixture', repository=source)
result = configure_repository(project['root'], 'repo_collaborator', source)
assert result['mode'] == 'repo_collaborator'
assert result['clues']['fingerprint']
from corinthos.continuity import save
from corinthos.skills import build_prompt
save(project['root'], pending='Resume this manual project')
prompt = build_prompt(project['root'], 'implement-feature')
assert 'Resume this manual project' in prompt
assert 'implement-feature' in prompt
catalog = ProjectCatalog(Path(sys.argv[3]))
catalog.trash(project['project_id'])
assert not catalog.list()
assert len(catalog.trashed()) == 1
print('exported repository configuration passed')
"""
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-c",
            script,
            str(exported),
            str(source),
            str(tmp_path / "state"),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        env={**os.environ, "CORINTHOS_HOME": str(tmp_path / "state")},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "exported repository configuration passed" in result.stdout
