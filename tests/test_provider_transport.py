# SPDX-License-Identifier: MPL-2.0
import json
import sys
from concurrent.futures import CancelledError

import pytest

from corinthos.provider_adapters.transport import JsonPeer, run_native


def test_owned_native_json_peer_preserves_early_notifications(tmp_path):
    script = tmp_path / "peer.py"
    script.write_text(
        "import json,sys\n"
        "for line in sys.stdin:\n"
        " r=json.loads(line)\n"
        " print(json.dumps({'method':'account/updated','params':{'plan':'paid'}}),flush=True)\n"
        " print(json.dumps({'id':r['id'],'result':{'received':r['params']}}),flush=True)\n"
    )
    with JsonPeer([sys.executable, str(script)], tmp_path, timeout=5) as peer:
        assert peer.rpc("account/read", {"refresh": True}) == {"received": {"refresh": True}}
        assert peer.wait(lambda item: item.get("method") == "account/updated")["params"] == {
            "plan": "paid"
        }


def test_native_turn_reads_long_prompt_from_stdin_and_cancellation_reaps(tmp_path):
    script = tmp_path / "turn.py"
    script.write_text("import json,sys\nprint(json.dumps({'length':len(sys.stdin.read())}))\n")
    result = run_native([sys.executable, str(script)], "a" * 100000, tmp_path, timeout=5)
    assert json.loads(result) == {"length": 100000}
    with pytest.raises(CancelledError):
        run_native(
            [sys.executable, str(script)], "task", tmp_path, timeout=5, cancelled=lambda: True
        )


def test_native_json_peer_stops_malformed_or_closed_protocol(tmp_path):
    script = tmp_path / "bad.py"
    script.write_text("print('not JSON',flush=True)\n")
    with JsonPeer([sys.executable, str(script)], tmp_path, timeout=5) as peer:
        with pytest.raises(ValueError, match="JSON"):
            peer.next()
