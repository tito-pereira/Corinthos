# SPDX-License-Identifier: MPL-2.0
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from corinthos.core_tooling import GraphService, ToolingError


def test_real_code_graph_refreshes_renames_and_isolates_worktrees(tmp_path):
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    (first / "model.py").write_text("def original_symbol():\n    return 1\n", encoding="utf-8")
    (second / "model.py").write_text("def sibling_symbol():\n    return 2\n", encoding="utf-8")
    service = GraphService("project", first, tmp_path / "graphs")
    original = service.ensure()
    assert service.ensure()["generation"] == original["generation"]
    found = service.query("original_symbol")
    assert found["receipt"]["kind"] == "command-executed"
    assert "original_symbol" in found["text"]
    assert service.explain("original_symbol")["receipt"]["exit_code"] == 0
    assert service.path("original_symbol", "model.py")["receipt"]["exit_code"] == 0
    (first / "model.py").unlink()
    (first / "renamed.py").write_text("def replacement_symbol():\n    return 3\n", encoding="utf-8")
    updated = service.ensure()
    assert updated["generation"] != original["generation"]
    assert "update" in updated["build_receipt"]["argv"]
    nodes = json.loads(Path(updated["graph_path"]).read_text(encoding="utf-8"))["nodes"]
    assert any("replacement_symbol" in item.get("label", "") for item in nodes)
    assert not any("original_symbol" in item.get("label", "") for item in nodes)
    sibling = GraphService("project", second, tmp_path / "graphs").query("sibling_symbol")
    assert sibling["snapshot"]["graph_path"] != updated["graph_path"]
    assert "sibling_symbol" in sibling["text"]


def test_changed_source_during_build_is_not_published(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    code = source / "sample.py"
    code.write_text("def sample():\n    pass\n", encoding="utf-8")
    service = GraphService("project", source, tmp_path / "graphs")
    original_run = service._run

    def changing_run(*args, **kwargs):
        result = original_run(*args, **kwargs)
        code.write_text("def changed():\n    pass\n", encoding="utf-8")
        return result

    monkeypatch.setattr(service, "_run", changing_run)
    with pytest.raises(ToolingError, match="changed"):
        service.ensure()
    assert not service.current_file.exists()


def test_runtime_artifacts_are_excluded_from_graph_and_freshness(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "main.py").write_text("def public_symbol():\n    pass\n", encoding="utf-8")
    runtime = source / "context_agents"
    runtime.mkdir()
    artifact = runtime / "worker.py"
    artifact.write_text("def private_worker_output():\n    pass\n", encoding="utf-8")
    service = GraphService("project", source, runtime / "graphs")
    original = service.ensure()
    data = json.loads(Path(original["graph_path"]).read_text(encoding="utf-8"))
    assert not any("private_worker_output" in node.get("label", "") for node in data["nodes"])
    artifact.write_text("def changed_worker_output():\n    pass\n", encoding="utf-8")
    assert service.ensure()["generation"] == original["generation"]


def test_parallel_worktrees_have_independent_graph_outputs(tmp_path):
    worktrees = [tmp_path / "left", tmp_path / "right"]
    for index, worktree in enumerate(worktrees):
        worktree.mkdir()
        (worktree / "sample.py").write_text(
            f"def symbol_{index}():\n    return {index}\n", encoding="utf-8"
        )
    services = [GraphService("project", root, tmp_path / "graphs") for root in worktrees]
    with ThreadPoolExecutor(max_workers=2) as workers:
        left, right = list(workers.map(lambda service: service.query("sample"), services))
    assert left["receipt"]["worktree"] == str(worktrees[0].resolve())
    assert right["receipt"]["worktree"] == str(worktrees[1].resolve())
    assert (
        Path(left["snapshot"]["graph_path"]).parents[2]
        != Path(right["snapshot"]["graph_path"]).parents[2]
    )
    for index, result in enumerate((left, right)):
        nodes = json.loads(Path(result["snapshot"]["graph_path"]).read_text())["nodes"]
        assert any(f"symbol_{index}" in node.get("label", "") for node in nodes)
        assert not any(f"symbol_{1 - index}" in node.get("label", "") for node in nodes)
