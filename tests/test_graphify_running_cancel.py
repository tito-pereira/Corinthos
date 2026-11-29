# SPDX-License-Identifier: MPL-2.0
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from corinthos.core_tooling import GraphService, ToolingError
from corinthos.core_tooling import graphify as graph_module


def test_running_graph_cancellation_reaps_child_and_releases_generation_lease(
    tmp_path, monkeypatch
):
    source = tmp_path / "source"
    source.mkdir()
    (source / "sample.py").write_text("def sample():\n    return 1\n", encoding="utf-8")
    marker = tmp_path / "child_started"
    cancel = Event()
    service = GraphService("project", source, tmp_path / "graphs", cancel_event=cancel)
    original_start = graph_module.start_process
    started = []

    def slow_child(command, **kwargs):
        child = original_start(
            [
                sys.executable,
                "-I",
                "-c",
                "import sys,time;from pathlib import Path;Path(sys.argv[1]).write_text('started');time.sleep(60)",
                str(marker),
            ],
            **kwargs,
        )
        started.append(child)
        return child

    monkeypatch.setattr(graph_module, "start_process", slow_child)
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(service.ensure)
        deadline = time.monotonic() + 15
        while not marker.exists() and time.monotonic() < deadline:
            if future.done():
                future.result()
            time.sleep(0.02)
        assert marker.exists(), "controlled Graphify child did not start"
        cancel.set()
        with pytest.raises(ToolingError, match="cancelled"):
            future.result(timeout=10)
    assert len(started) == 1
    assert started[0].process.poll() is not None
    assert started[0].finish()
    assert not service.current_file.exists()
    assert not (service.directory / "generations").exists()

    monkeypatch.setattr(graph_module, "start_process", original_start)
    cancel.clear()
    snapshot = service.ensure()
    assert snapshot["index_status"] == "built"
    assert snapshot["build_receipt"]["exit_code"] == 0
    assert service.current_file.is_file()
    assert service.query("sample_sample")["receipt"]["generation"] == snapshot["generation"]
