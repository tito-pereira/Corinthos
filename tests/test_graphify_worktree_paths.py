# SPDX-License-Identifier: MPL-2.0
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest

from corinthos.core_tooling import GraphService
from corinthos.core_tooling import graphify as graph_module
from corinthos.errors import IntegrityError


@pytest.mark.parametrize("aliased", ["source", "cache"])
def test_reparse_input_is_rejected_before_resolution(tmp_path, monkeypatch, aliased):
    source, cache, target = (tmp_path / name for name in ("source", "cache", "target"))
    for directory in (source, cache, target):
        directory.mkdir()
    alias = source if aliased == "source" else cache
    original_lstat, original_resolve = Path.lstat, Path.resolve

    def lstat(path, *args, **kwargs):
        if path == alias:
            return SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=0x400)
        return original_lstat(path, *args, **kwargs)

    def resolve(path, *args, **kwargs):
        return target if path == alias else original_resolve(path, *args, **kwargs)

    monkeypatch.setattr(Path, "lstat", lstat)
    monkeypatch.setattr(Path, "resolve", resolve)
    with pytest.raises(IntegrityError, match="ordinary"):
        GraphService("project", source, cache)


@pytest.mark.parametrize("operation", ["fingerprint", "command"])
def test_replaced_worktree_is_rechecked_before_read_or_launch(tmp_path, monkeypatch, operation):
    source = tmp_path / "source"
    source.mkdir()
    service = GraphService("project", source, tmp_path / "cache")
    original_lstat = Path.lstat

    def lstat(path, *args, **kwargs):
        if path == source:
            return SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=0x400)
        return original_lstat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "lstat", lstat)
    monkeypatch.setattr(
        graph_module, "start_process", lambda *_a, **_k: pytest.fail("unsafe launch")
    )
    with pytest.raises(IntegrityError, match="ordinary"):
        if operation == "fingerprint":
            service._fingerprint()
        else:
            service._run(["query", "example"], tmp_path / "output")


def test_actual_source_link_is_rejected(tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    alias = tmp_path / "alias"
    try:
        alias.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("Creating directory symlinks requires a platform privilege.")
    with pytest.raises(IntegrityError, match="ordinary"):
        GraphService("project", alias, tmp_path / "cache")
