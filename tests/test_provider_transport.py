# SPDX-License-Identifier: MPL-2.0
import json
import sys
import tempfile
from concurrent.futures import CancelledError

import pytest

from corinthos.provider_adapters import transport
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


def test_native_probes_inherit_existing_worker_lifetime_handle(tmp_path, monkeypatch):
    original = transport.start_process
    handles = []

    def start(command, **kwargs):
        handles.append(kwargs.get("owner_fd"))
        return original(command, **kwargs)

    monkeypatch.setattr(transport, "start_process", start)
    script = tmp_path / "owned-peer.py"
    script.write_text(
        "import json,sys\nfor line in sys.stdin:\n r=json.loads(line)\n print(json.dumps({'id':r['id'],'result':{}}),flush=True)\n"
    )
    with tempfile.TemporaryFile() as owner:
        with transport.native_owner(owner.fileno()):
            with JsonPeer([sys.executable, str(script)], tmp_path) as peer:
                assert peer.rpc("account/read", {}) == {}
            assert (
                run_native([sys.executable, "-c", "print('owned')"], "", tmp_path).strip()
                == "owned"
            )
        assert (
            run_native([sys.executable, "-c", "print('outside')"], "", tmp_path).strip()
            == "outside"
        )
        assert handles == [owner.fileno(), owner.fileno(), None]


@pytest.mark.skipif(
    sys.platform != "win32", reason="Windows process handles verify descendant exit."
)
def test_running_native_cancellation_reaps_parent_and_stops_descendant(tmp_path, monkeypatch):
    import ctypes
    import time

    ready = tmp_path / "descendant.pid"
    descendant = (
        "import os,time; from pathlib import Path; "
        f"ready=Path({str(ready)!r}); "
        "ready.with_suffix('.tmp').write_text(str(os.getpid())); "
        "ready.with_suffix('.tmp').replace(ready); time.sleep(30)"
    )
    script = tmp_path / "running-tree.py"
    script.write_text(
        "import subprocess,sys,time\n"
        f"subprocess.Popen([sys.executable, '-c', {descendant!r}])\n"
        "time.sleep(30)\n"
    )
    original_start = transport.start_process
    started = []

    def start(command, **kwargs):
        managed = original_start(command, **kwargs)
        started.append(managed)
        return managed

    monkeypatch.setattr(transport, "start_process", start)
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    api.OpenProcess.restype = ctypes.c_void_p
    api.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    api.WaitForSingleObject.restype = ctypes.c_uint32
    api.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    api.CloseHandle.argtypes = [ctypes.c_void_p]
    child_handle = None

    def cancel_running_tree():
        nonlocal child_handle
        if not ready.is_file():
            return False
        child_handle = api.OpenProcess(0x00100001, False, int(ready.read_text()))
        assert child_handle, "The descendant must be alive before cancellation."
        assert api.WaitForSingleObject(child_handle, 0) == 258  # WAIT_TIMEOUT
        assert len(started) == 1 and started[0].process.poll() is None
        return True

    before = time.monotonic()
    try:
        with pytest.raises(CancelledError):
            run_native(
                [sys.executable, str(script)],
                "task",
                tmp_path,
                timeout=5,
                cancelled=cancel_running_tree,
            )
        assert time.monotonic() - before < 10
        assert started[0].process.poll() is not None
        assert api.WaitForSingleObject(child_handle, 3000) == 0  # WAIT_OBJECT_0
    finally:
        try:
            if child_handle:
                try:
                    if api.WaitForSingleObject(child_handle, 0) == 258:
                        api.TerminateProcess(child_handle, 1)
                    assert api.WaitForSingleObject(child_handle, 3000) == 0
                finally:
                    api.CloseHandle(child_handle)
        finally:
            for managed in started:
                managed._job.close()
                if managed.process.poll() is None:
                    managed.process.kill()
                managed.process.wait(timeout=3)
