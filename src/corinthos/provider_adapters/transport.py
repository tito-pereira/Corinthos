# SPDX-License-Identifier: MPL-2.0
"""Bounded native stdio with the same process-tree ownership as engine workers."""

import json
import os
import queue
import subprocess
import tempfile
import threading
import time
from concurrent.futures import CancelledError
from contextlib import contextmanager
from contextvars import ContextVar

from corinthos.process_control import start_process

MAX_OUTPUT = 2_000_000
_OWNER = ContextVar("corinthos_native_owner", default=None)


@contextmanager
def native_owner(owner_fd):
    token = _OWNER.set(owner_fd)
    try:
        yield
    finally:
        _OWNER.reset(token)


def _finish(managed):
    # Keep every caller's runtime and project leases until cleanup is confirmed.
    while not managed.finish():
        time.sleep(0.25)


def run_native(command, prompt, cwd, *, timeout=3600, cancelled=lambda: False, owner_fd=None):
    owner_fd = _OWNER.get() if owner_fd is None else owner_fd
    payload = prompt.encode("utf-8")
    if len(payload) > MAX_OUTPUT:
        raise ValueError("Native task exceeds the supported context limit.")
    if cancelled():
        raise CancelledError("Provider operation cancelled.")
    with (
        tempfile.TemporaryFile() as source,
        tempfile.TemporaryFile() as output,
        tempfile.TemporaryFile() as errors,
    ):
        source.write(payload)
        source.seek(0)
        managed = start_process(
            command,
            cwd=cwd,
            stdin=source,
            stdout=output,
            stderr=errors,
            shell=False,
            owner_fd=owner_fd,
        )
        deadline = time.monotonic() + timeout
        try:
            while managed.process.poll() is None:
                if cancelled():
                    raise CancelledError("Provider operation cancelled.")
                if time.monotonic() >= deadline:
                    raise TimeoutError("Native provider operation timed out.")
                if any(
                    os.fstat(stream.fileno()).st_size > MAX_OUTPUT for stream in (output, errors)
                ):
                    raise ValueError("Native provider output exceeds its supported limit.")
                time.sleep(0.02)
            if cancelled():
                raise CancelledError("Provider operation cancelled.")
            _finish(managed)
            if managed.returncode != 0:
                raise RuntimeError(f"Native provider exited with status {managed.returncode}.")
            output.seek(0)
            raw = output.read(MAX_OUTPUT + 1)
            if len(raw) > MAX_OUTPUT:
                raise ValueError("Native provider output exceeds its supported limit.")
            return raw.decode("utf-8")
        finally:
            _finish(managed)


class JsonPeer:
    def __init__(
        self, command, cwd, *, timeout=60, cancelled=lambda: False, owner_fd=None, jsonrpc=True
    ):
        self.command, self.cwd = command, cwd
        self.timeout, self.cancelled = timeout, cancelled
        self.owner_fd = _OWNER.get() if owner_fd is None else owner_fd
        self.jsonrpc = jsonrpc
        self.events = []
        self._counter = 0
        self._queue = queue.Queue(maxsize=64)
        self._stopping = threading.Event()
        self._writers = []

    def __enter__(self):
        self._errors = tempfile.TemporaryFile()
        try:
            self.managed = start_process(
                self.command,
                cwd=self.cwd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=self._errors,
                shell=False,
                owner_fd=self.owner_fd,
            )
        except BaseException:
            self._errors.close()
            raise
        self.deadline = time.monotonic() + self.timeout
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()
        return self

    def _read(self):
        total = 0
        try:
            while not self._stopping.is_set():
                raw = self.managed.process.stdout.readline(MAX_OUTPUT + 2)
                if not raw:
                    raise RuntimeError("The native provider closed its protocol connection.")
                total += len(raw)
                if len(raw) > MAX_OUTPUT or not raw.endswith(b"\n") or total > 16 * MAX_OUTPUT:
                    raise ValueError("Native provider protocol exceeded its output limit.")
                try:
                    value = json.loads(raw)
                except ValueError as error:
                    raise ValueError("The native provider returned invalid JSON.") from error
                if not isinstance(value, dict):
                    raise ValueError("The native provider returned an invalid JSON frame.")
                while not self._stopping.is_set():
                    try:
                        self._queue.put(value, timeout=0.05)
                        break
                    except queue.Full:
                        continue
        except Exception as error:
            while not self._stopping.is_set():
                try:
                    self._queue.put(error, timeout=0.05)
                    break
                except queue.Full:
                    continue

    def send(self, value, *, allow_cancelled=False):
        raw = json.dumps(value, ensure_ascii=True).encode("utf-8") + b"\n"
        if len(raw) > MAX_OUTPUT:
            raise ValueError("Native provider request exceeds its context limit.")
        # A cancellation notification has its own short, best-effort write window.
        deadline = time.monotonic() + 0.25 if allow_cancelled else self.deadline
        if not allow_cancelled and self.cancelled():
            raise CancelledError("Provider operation cancelled.")
        if time.monotonic() >= deadline:
            raise TimeoutError("Native provider connection timed out.")
        done = threading.Event()
        errors = []

        def write():
            try:
                self.managed.process.stdin.write(raw)
                self.managed.process.stdin.flush()
            except (OSError, ValueError) as error:
                errors.append(error)
            finally:
                done.set()

        writer = threading.Thread(target=write, daemon=True)
        self._writers.append(writer)
        writer.start()
        while not done.wait(0.02):
            if not allow_cancelled and self.cancelled():
                raise CancelledError("Provider operation cancelled.")
            if time.monotonic() >= deadline:
                raise TimeoutError("Native provider connection timed out.")
        writer.join()
        self._writers.remove(writer)
        if errors:
            raise errors[0]

    def next(self):
        while True:
            if self.cancelled():
                raise CancelledError("Provider operation cancelled.")
            if time.monotonic() >= self.deadline:
                raise TimeoutError("Native provider connection timed out.")
            if os.fstat(self._errors.fileno()).st_size > MAX_OUTPUT:
                raise ValueError("Native provider diagnostics exceed their supported limit.")
            try:
                item = self._queue.get(timeout=0.05)
            except queue.Empty:
                continue
            if isinstance(item, Exception):
                raise item
            return item

    def wait(self, predicate):
        for index, event in enumerate(self.events):
            if predicate(event):
                return self.events.pop(index)
        while True:
            event = self.next()
            if predicate(event):
                return event
            if "method" in event and "id" in event:
                self.send(
                    {
                        "jsonrpc": "2.0",
                        "id": event["id"],
                        "error": {"code": -32601, "message": "Unsupported client request."},
                    }
                )
            else:
                if len(self.events) >= 256:
                    raise ValueError("Too many unmatched native provider notifications.")
                self.events.append(event)

    def rpc(self, method, params):
        self._counter += 1
        identity = self._counter
        frame = {"id": identity, "method": method, "params": params}
        if self.jsonrpc:
            frame["jsonrpc"] = "2.0"
        self.send(frame)
        reply = self.wait(lambda item: item.get("id") == identity and "method" not in item)
        if "error" in reply:
            raise RuntimeError(f"Native provider rejected {method}.")
        if "result" not in reply:
            raise ValueError("The native provider omitted its result.")
        return reply["result"]

    def __exit__(self, *_):
        self._stopping.set()
        try:
            _finish(self.managed)
            # Termination unblocks pipe writes before close takes their buffer lock.
            for writer in self._writers:
                writer.join()
            self._writers.clear()
            try:
                self.managed.process.stdin.close()
            except (OSError, ValueError):
                pass
        finally:
            self._reader.join(timeout=1)
            self.managed.process.stdout.close()
            self._errors.close()
