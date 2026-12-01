# SPDX-License-Identifier: MPL-2.0
"""Explicit JSON command adapter with owned process trees and bounded output."""

import json
import tempfile
import time
from concurrent.futures import CancelledError
from copy import deepcopy

from corinthos import provider_service
from corinthos.process_control import start_process
from corinthos.providers import validate_command

_LIMIT = 2_000_000
_STATUSES = {"success", "changes-needed", "blocked"}


def provider_for(command, *, timeout=3600, name="command", binding=None):
    from corinthos.native_provider import NativeProvider
    from corinthos.provider_settings import PROVIDERS

    if isinstance(command, (CommandProvider, NativeProvider)):
        if command.name != name:
            raise ValueError("The admitted provider does not match the execution request.")
        return command
    if name in PROVIDERS:
        return NativeProvider(name, timeout=timeout)
    return CommandProvider(command, timeout=timeout, name=name, binding=binding)


def validate_response(value):
    if not isinstance(value, dict) or value.get("status") not in _STATUSES:
        raise ValueError("Provider response needs status: success, changes-needed or blocked.")
    if not isinstance(value.get("report"), str) or len(value["report"]) > 1_000_000:
        raise ValueError("Provider response needs a bounded Markdown report.")
    if value.get("instructions") is not None and not isinstance(value["instructions"], str):
        raise ValueError("Correction instructions must be text.")
    if value.get("usage") is not None and not isinstance(value["usage"], dict):
        raise ValueError("Provider usage must be an object when supplied.")
    return value


class CommandProvider:
    observation_capability = "provider-run-summary"

    def __init__(self, command, *, timeout=3600, name="command", binding=None):
        if not isinstance(timeout, (int, float)) or not 0 < timeout <= 86400:
            raise ValueError("Provider timeout must be between zero and one day.")
        self.command = validate_command(command)
        self.timeout, self.name = timeout, name
        self.binding = deepcopy(
            binding if binding is not None else provider_service.require_dispatch()
        )

    def run(self, request, worktree, *, cancelled=lambda: False, owner_fd=None):
        payload = json.dumps(request, ensure_ascii=True).encode("utf-8")
        if len(payload) > _LIMIT:
            raise ValueError("Provider request exceeds the supported context limit.")
        with (
            tempfile.TemporaryFile() as source,
            tempfile.TemporaryFile() as output,
            tempfile.TemporaryFile() as errors,
        ):
            source.write(payload)
            source.seek(0)
            model = request.get("requested_model")
            if any("{model}" in argument for argument in self.command) and not model:
                raise ValueError("The provider command needs a configured project model mapping.")
            command = [argument.replace("{model}", model or "") for argument in self.command]
            provider_service.ensure_dispatch(
                binding=self.binding, cancelled=cancelled, owner_fd=owner_fd
            )
            managed = start_process(
                command,
                cwd=worktree,
                stdin=source,
                stdout=output,
                stderr=errors,
                shell=False,
                owner_fd=owner_fd,
            )
            deadline = time.monotonic() + self.timeout
            try:
                while managed.process.poll() is None:
                    if cancelled():
                        raise CancelledError("Engine execution cancelled.")
                    if time.monotonic() >= deadline:
                        raise TimeoutError("Provider execution timed out.")
                    if output.tell() > _LIMIT or errors.tell() > _LIMIT:
                        raise ValueError("Provider output exceeds the supported limit.")
                    time.sleep(0.02)
                if cancelled():
                    raise CancelledError("Engine execution cancelled.")
            finally:
                if not managed.finish():
                    raise RuntimeError("Provider descendants could not be confirmed stopped.")
            if managed.returncode != 0:
                raise RuntimeError(f"Provider exited with status {managed.returncode}.")
            output.seek(0)
            raw = output.read(_LIMIT + 1)
            if len(raw) > _LIMIT:
                raise ValueError("Provider output exceeds the supported limit.")
            return validate_response(json.loads(raw.decode("utf-8")))
