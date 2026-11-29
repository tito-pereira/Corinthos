# SPDX-License-Identifier: MPL-2.0
import sys
from concurrent.futures import CancelledError

import pytest

from corinthos.engine.provider import CommandProvider


def test_real_command_receives_json_and_returns_typed_report(tmp_path):
    script = tmp_path / "provider.py"
    script.write_text(
        "import json,sys\nr=json.load(sys.stdin)\n"
        "print(json.dumps({'status':'success','report':r['stage']}))\n", encoding="utf-8"
    )
    result = CommandProvider([sys.executable, str(script)]).run(
        {"stage": "review-feature"}, tmp_path
    )
    assert result == {"status": "success", "report": "review-feature"}


def test_cancelled_provider_is_reaped(tmp_path):
    script = tmp_path / "wait.py"
    script.write_text("import time\ntime.sleep(30)\n", encoding="utf-8")
    with pytest.raises(CancelledError):
        CommandProvider([sys.executable, str(script)]).run({}, tmp_path, cancelled=lambda: True)


def test_provider_failure_does_not_echo_private_arguments(tmp_path):
    with pytest.raises(RuntimeError, match="status 4") as failure:
        CommandProvider([sys.executable, "-c", "raise SystemExit(4)", "private-canary"]).run({}, tmp_path)
    assert "private-canary" not in str(failure.value)
