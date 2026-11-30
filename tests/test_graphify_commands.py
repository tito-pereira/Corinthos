# SPDX-License-Identifier: MPL-2.0
import json
from threading import Event

import pytest

from corinthos.core_tooling import GraphService, ToolingError
from corinthos.core_tooling import graphify as graph_module


def test_rejects_output_inside_source_and_invalid_query_budget(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    with pytest.raises(ToolingError, match="cache"):
        GraphService("project", source, source / "ordinary-directory")
    service = GraphService("project", source, tmp_path / "graphs")
    with pytest.raises(ToolingError, match="budget"):
        service.query("question", budget=-1)
    with pytest.raises(ToolingError, match="depth"):
        service.query("question", depth=9)


def test_unavailable_process_cannot_publish_a_success_receipt(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    (source / "main.py").write_text("VALUE = 1\n")
    service = GraphService("project", source, tmp_path / "graphs")

    def unavailable(*args, **kwargs):
        raise FileNotFoundError("missing executable")

    monkeypatch.setattr(graph_module, "start_process", unavailable)
    with pytest.raises(ToolingError, match="Cannot start"):
        service.ensure()
    assert not service.current_file.exists()


def test_invalid_graph_output_is_never_published(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    (source / "main.py").write_text("VALUE = 1\n")
    service = GraphService("project", source, tmp_path / "graphs")

    def invalid_result(arguments, output):
        (output / "graph.json").write_text(json.dumps({"nodes": []}), encoding="utf-8")
        return "", {"kind": "command-executed"}

    monkeypatch.setattr(service, "_run", invalid_result)
    with pytest.raises(ToolingError, match="schema"):
        service.ensure()
    assert not service.current_file.exists()


def test_preexisting_cancellation_does_not_start_a_process(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    cancel = Event()
    cancel.set()
    service = GraphService("project", source, tmp_path / "graphs", cancel_event=cancel)

    def forbidden(*args, **kwargs):
        pytest.fail("Cancellation must be checked before spawning")

    monkeypatch.setattr(graph_module, "start_process", forbidden)
    with pytest.raises(ToolingError, match="cancelled"):
        service.ensure()
    assert not service.current_file.exists()
