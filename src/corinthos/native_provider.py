# SPDX-License-Identifier: MPL-2.0
"""Translate Corinthos phases and conversations to the selected native client."""

import json
from copy import deepcopy

from corinthos import provider_service
from corinthos.errors import IntegrityError
from corinthos.provider_settings import PROVIDERS, ProviderSettings

_FINDINGS_LIMIT = 1_000_000


def result_schema(stage):
    properties = {
        "status": {"type": "string", "enum": ["success", "changes-needed", "blocked"]},
        "report": {"type": "string", "maxLength": 1_000_000},
        "instructions": {"type": ["string", "null"]},
        "findings_json": {"type": ["string", "null"], "maxLength": _FINDINGS_LIMIT},
    }
    if stage in {"add-group", "create-steps-list"}:
        fields = ("title",) if stage == "add-group" else ("title", "description", "acceptance")
        properties["groups" if stage == "add-group" else "tasks"] = {
            "type": "array",
            "maxItems": 25 if stage == "add-group" else 100,
            "items": {
                "type": "object",
                "properties": {
                    name: {"type": "string", "minLength": 1, "maxLength": 16000} for name in fields
                },
                "required": list(fields),
                "additionalProperties": False,
            },
        }
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _usage(value):
    if not isinstance(value, dict):
        return None
    result = {}
    for target, sources in {
        "input_tokens": ("input_tokens", "inputTokens"),
        "output_tokens": ("output_tokens", "outputTokens"),
        "cached_tokens": (
            "cached_input_tokens",
            "cache_read_input_tokens",
            "cachedReadTokens",
            "cacheReadInputTokens",
        ),
        "reasoning_tokens": ("reasoning_output_tokens", "reasoning_tokens"),
    }.items():
        for source in sources:
            item = value.get(source)
            if type(item) is int and item >= 0:
                result[target] = item
                break
    return {**result, "source": "reported", "scope": "call"} if result else None


class NativeProvider:
    observation_capability = "native-provider-call"

    def __init__(self, name, *, timeout=3600, capture=None):
        if name not in PROVIDERS or type(timeout) not in (int, float) or not 0 < timeout <= 86400:
            raise IntegrityError("Select a supported native provider and bounded timeout.")
        self.name, self.timeout = name, timeout
        if capture is None:
            binding = provider_service.require_dispatch(name)
            capture = {
                "provider": name,
                "binding": binding,
                "tiers": ProviderSettings().read()["providers"][name]["tiers"],
            }
        if capture.get("provider") != name:
            raise IntegrityError("The admitted provider context is inconsistent.")
        self.capture_data = deepcopy(capture)
        self.binding = self.capture_data["binding"]

    @classmethod
    def capture(cls, name, tier, *, timeout=3600):
        provider = cls(name, timeout=timeout)
        selection = ProviderSettings().resolve_tier(name, tier)
        if not selection or not selection["model"]:
            raise IntegrityError(f"Select a {tier} model in Settings before execution.")
        return {**provider.capture_data, "tier": tier}

    @classmethod
    def from_capture(cls, capture, *, timeout=3600):
        return cls(capture["provider"], capture=capture, timeout=timeout)

    def _selection(self, tier, *, cancelled, owner_fd):
        access = provider_service.ensure_dispatch(
            self.name, self.binding, cancelled=cancelled, owner_fd=owner_fd
        )
        original = self.capture_data["tiers"].get(tier)
        current = ProviderSettings().resolve_tier(self.name, tier)
        if not original or not original["model"] or current != original:
            raise IntegrityError(
                "The selected model settings changed or are unavailable. Start a new run."
            )
        return access, original

    def run(self, request, worktree, *, cancelled=lambda: False, owner_fd=None):
        from corinthos.engine.provider import validate_response

        tier = request.get("model_potency")
        access, choice = self._selection(tier, cancelled=cancelled, owner_fd=owner_fd)
        if (
            request.get("requested_model") != choice["model"]
            or request.get("requested_reasoning_effort") != choice["reasoning_effort"]
        ):
            raise IntegrityError("The request's model does not match its admitted model settings.")
        prompt = (
            "Execute this Corinthos phase in the supplied worktree. Follow its instructions and preserve the supplied source, context and action-evidence bindings. Do not push branches, create pull requests or merge repositories: Python owns publication and user authorization. Return the required structured result; never invent completed checks or tool receipts. For blocked or changes-needed results, use empty arrays for any required tasks/groups fields. Encode optional JSON evidence as a JSON string in findings_json, or null when absent.\n\nRequest:\n"
            + json.dumps(request, ensure_ascii=True)
        )
        options = (
            {"read_only": True}
            if self.name == "codex" and request["stage"] == "analyze-project"
            else {}
        )
        result = provider_service._adapter(self.name).complete(
            access["command"],
            prompt,
            worktree,
            choice["model"],
            reasoning_effort=choice["reasoning_effort"],
            schema=result_schema(request["stage"]),
            cancelled=cancelled,
            owner_fd=owner_fd,
            timeout=self.timeout,
            **options,
        )
        response = dict(validate_response(result.get("structured_output")))
        findings_json = response.pop("findings_json", None)
        if findings_json is not None:
            if not isinstance(findings_json, str) or len(findings_json) > _FINDINGS_LIMIT:
                raise ValueError("Native findings must be bounded JSON text.")
            findings = json.loads(findings_json)
            if "findings" in response and response["findings"] != findings:
                raise ValueError("Native findings fields disagree.")
            response["findings"] = findings
        if response["status"] != "success":
            for field in ("tasks", "groups"):
                if field in response:
                    if response[field] != []:
                        raise ValueError("Native proposals require a successful result.")
                    response.pop(field)
        response = {**response, "usage": _usage(result.get("usage")), "model": result.get("model")}
        if response["usage"] is None:
            response.pop("usage")
        return response

    def text(self, prompt, worktree, *, cancelled=lambda: False, owner_fd=None):
        access, choice = self._selection(
            self.capture_data["tier"], cancelled=cancelled, owner_fd=owner_fd
        )
        return provider_service._adapter(self.name).complete(
            access["command"],
            prompt,
            worktree,
            choice["model"],
            reasoning_effort=choice["reasoning_effort"],
            cancelled=cancelled,
            owner_fd=owner_fd,
            timeout=self.timeout,
        )
