# SPDX-License-Identifier: MPL-2.0
import sys
from pathlib import Path

import pytest

from corinthos.core_tooling import GraphService, ToolingError
from corinthos.core_tooling import graphify as graph_module


def test_real_query_no_matches_retains_executed_receipt(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "model.py").write_text("def original_symbol():\n    return 1\n", encoding="utf-8")
    service = GraphService("project", source, tmp_path / "graphs")
    result = service.query("unrelatedplanninggoalwithnomatch", budget=32)
    assert result["text"].startswith("No matching nodes found.")
    assert "Structural overview" in result["text"]
    assert "model.py" in result["text"] and "original_symbol" in result["text"]
    assert len(result["text"]) <= 32 * 16
    assert Path(result["receipt"]["stdout_path"]).read_text().strip() == "No matching nodes found."
    assert result["receipt"]["kind"] == "command-executed"
    assert result["receipt"]["status"] == "no-matches"
    assert result["receipt"]["exit_code"] == 4
    arguments = result["receipt"]["argv"]
    assert arguments[arguments.index("graphify") + 1] == "query"
    assert result["receipt"]["command_id"]
    assert result["receipt"]["generation"] == result["snapshot"]["generation"]
    assert service.ensure()["generation"] == result["snapshot"]["generation"]


@pytest.mark.parametrize(
    ("verb", "code", "message"),
    [
        ("query", 3, "No matching nodes found."),
        ("query", 4, "Unexpected query failure"),
        ("path", 4, "No matching nodes found."),
    ],
)
def test_only_pinned_query_no_match_outcome_is_normalized(
    tmp_path, monkeypatch, verb, code, message
):
    source = tmp_path / "source"
    source.mkdir()
    service = GraphService("project", source, tmp_path / "graphs")
    original_start = graph_module.start_process

    def controlled_exit(command, **kwargs):
        return original_start(
            [
                sys.executable,
                "-I",
                "-c",
                "import sys;print(sys.argv[1]);sys.exit(int(sys.argv[2]))",
                message,
                str(code),
            ],
            **kwargs,
        )

    monkeypatch.setattr(graph_module, "start_process", controlled_exit)
    with pytest.raises(ToolingError, match=f"exit {code}"):
        service._run([verb, "question"], tmp_path / "output")
