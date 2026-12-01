# SPDX-License-Identifier: MPL-2.0
"""Grok's native ACP subscription interface and owned headless coding tasks."""

import json
import math
import tempfile
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from corinthos.provider_adapters.transport import MAX_OUTPUT, JsonPeer, run_native

_PAID = {"supergrok", "supergrok heavy", "x premium", "x premium+", "x premium plus"}
_NATIVE_METHODS = {"cached_token", "grok.com", "oidc"}


def _prefix(executable):
    return [executable] if isinstance(executable, str) else list(executable)


def _models(value):
    if not isinstance(value, dict) or value.get("error"):
        raise RuntimeError("Grok's native model catalog is unavailable.")
    state = value.get("result")
    if not isinstance(state, dict) or not isinstance(state.get("availableModels"), list):
        raise ValueError("Grok returned an invalid model catalog.")
    result = []
    for model in state["availableModels"][:100]:
        if not isinstance(model, dict):
            raise ValueError("Grok returned an invalid model catalog entry.")
        identity = model.get("modelId")
        if not isinstance(identity, str) or not identity or len(identity) > 256:
            raise ValueError("Grok returned an invalid model identifier.")
        result.append(
            {
                "id": identity,
                "label": str(model.get("name") or identity)[:128],
                "reasoning_efforts": [],
                "default_effort": None,
                "is_default": identity == state.get("currentModelId"),
            }
        )
    return result


def _timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        date = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return date.timestamp() if date.tzinfo is not None else None
    except (ValueError, OverflowError, OSError):
        return None


def _usage(value):
    config = value.get("config") if isinstance(value, dict) else None
    if not isinstance(config, dict):
        return []
    percent = config.get("creditUsagePercent")
    if percent is None:
        budget, used = config.get("monthlyLimit"), config.get("used")
        if isinstance(budget, dict) and isinstance(used, dict):
            budget, used = budget.get("val", 0), used.get("val", 0)
            if type(budget) is int and type(used) is int and budget > 0 and used >= 0:
                percent = 100 * used / budget
    if type(percent) not in (int, float) or not math.isfinite(percent) or not 0 <= percent <= 100:
        return []
    period = config.get("currentPeriod")
    period = period if isinstance(period, dict) else {}
    kind = period.get("type")
    weekly = kind == "USAGE_PERIOD_TYPE_WEEKLY"
    monthly = kind == "USAGE_PERIOD_TYPE_MONTHLY" or not period and "monthlyLimit" in config
    label = (
        "Weekly included allowance"
        if weekly
        else "Monthly included allowance"
        if monthly
        else "Included allowance"
    )
    return [
        {
            "label": label,
            "used_percent": percent,
            "window_minutes": 10080 if weekly else None,
            "resets_at": _timestamp(period.get("end") or config.get("billingPeriodEnd")),
            "model_id": None,
        }
    ]


def _login(peer, initialized, on_login):
    methods = initialized.get("authMethods", [])
    method = next(
        (name for name in ("grok.com", "oidc") if any(item.get("id") == name for item in methods)),
        None,
    )
    if method is None:
        raise RuntimeError("Grok does not advertise a native subscription sign-in method.")
    identity = "corinthos-native-login"
    peer.send(
        {"jsonrpc": "2.0", "id": identity, "method": "authenticate", "params": {"methodId": method}}
    )
    result = peer.rpc("_x.ai/auth/get_url", {})
    url = result.get("auth_url") if isinstance(result, dict) else None
    if url is not None:
        parsed = urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("Grok returned an invalid native sign-in URL.")
        on_login(url)
    reply = peer.wait(lambda event: event.get("id") == identity)
    if "error" in reply:
        raise RuntimeError("Grok's native sign-in did not complete.")


def probe(
    executable, cwd, *, login=False, cancelled=lambda: False, on_login=lambda url: None, timeout=60
):
    observation = {
        "authenticated": False,
        "eligible": None,
        "plan": None,
        "account_id": None,
        "models": [],
        "ordinary_usage_allowed": None,
        "usage": [],
    }
    with JsonPeer(
        _prefix(executable) + ["--no-auto-update", "agent", "stdio"],
        cwd,
        timeout=timeout,
        cancelled=cancelled,
    ) as peer:
        initialized = peer.rpc(
            "initialize",
            {
                "protocolVersion": 1,
                "clientInfo": {"name": "corinthos", "version": "0.1.0"},
                "clientCapabilities": {
                    "fs": {"readTextFile": False, "writeTextFile": False},
                    "terminal": False,
                },
            },
        )
        if not isinstance(initialized, dict) or initialized.get("protocolVersion") != 1:
            raise ValueError("Grok did not negotiate the supported ACP protocol.")
        account = peer.rpc("_x.ai/auth/check_subscription", {})
        if not isinstance(account, dict) or type(account.get("authenticated")) is not bool:
            raise ValueError("Grok returned an invalid subscription observation.")
        if not account["authenticated"] and login:
            _login(peer, initialized, on_login)
            account = peer.rpc("_x.ai/auth/check_subscription", {})
        if not isinstance(account, dict) or type(account.get("authenticated")) is not bool:
            raise ValueError("Grok returned an invalid subscription observation.")
        if not account["authenticated"]:
            return observation
        meta = account.get("meta")
        if not isinstance(meta, dict):
            raise ValueError("Grok omitted authenticated subscription metadata.")
        info = peer.rpc("_x.ai/auth/info", {})
        if not isinstance(info, dict):
            raise ValueError("Grok returned invalid native account metadata.")
        plan = meta.get("subscription_tier")
        plan = plan.strip() if isinstance(plan, str) and len(plan) <= 128 else None
        method = info.get("methodId")
        mode = meta.get("auth_mode")
        native = (
            method in _NATIVE_METHODS
            or method is None
            and isinstance(mode, str)
            and mode.casefold() in {"oidc", "external"}
        )
        eligible = None
        if (
            method == "xai.api_key"
            or isinstance(mode, str)
            and mode.casefold() in {"api_key", "apikey"}
        ):
            eligible = False
        elif native and plan:
            eligible = (
                True if plan.casefold() in _PAID else False if plan.casefold() == "free" else None
            )
        identity = info.get("principalId")
        observation.update(
            authenticated=True,
            eligible=eligible,
            plan=plan,
            account_id=identity if isinstance(identity, str) and len(identity) <= 256 else None,
            ordinary_usage_allowed=False if meta.get("gate") is not None else None,
        )
        if eligible is False:
            return observation
        try:
            observation["models"] = _models(peer.rpc("_x.ai/models/list", {}))
        except (RuntimeError, ValueError):
            pass
        if eligible is True:
            try:
                observation["usage"] = _usage(peer.rpc("_x.ai/billing", {}))
            except RuntimeError:
                observation["usage"] = []
    return observation


def complete(
    executable,
    prompt,
    cwd,
    model,
    *,
    reasoning_effort=None,
    schema=None,
    cancelled=lambda: False,
    owner_fd=None,
    timeout=3600,
):
    if reasoning_effort is not None:
        raise ValueError("Grok's selected catalog does not advertise a reasoning-effort selector.")
    if not isinstance(prompt, str) or len(prompt.encode("utf-8")) > MAX_OUTPUT:
        raise ValueError("Grok task exceeds its supported context limit.")
    with tempfile.TemporaryDirectory(prefix="corinthos-grok-") as temporary:
        task = Path(temporary) / "task-prompt.txt"
        task.write_text(prompt, encoding="utf-8")
        command = _prefix(executable) + [
            "--no-auto-update",
            "--prompt-file",
            str(task),
            "--output-format",
            "json",
            "--model",
            model,
            "--always-approve",
            "--cwd",
            str(Path(cwd).absolute()),
        ]
        if schema is not None:
            command += ["--json-schema", json.dumps(schema, separators=(",", ":"))]
        raw = run_native(command, "", cwd, timeout=timeout, cancelled=cancelled, owner_fd=owner_fd)
    result = json.loads(raw)
    if (
        not isinstance(result, dict)
        or result.get("stopReason") != "end_turn"
        or result.get("type") == "error"
    ):
        raise RuntimeError("Grok did not complete its native turn.")
    if result.get("structuredOutputError") is not None:
        raise ValueError("Grok's native structured result failed validation.")
    text = result.get("text")
    if not isinstance(text, str):
        raise ValueError("Grok omitted its response text.")
    structured = result.get("structuredOutput")
    if schema is not None and not isinstance(structured, dict):
        raise ValueError("Grok omitted its structured task object.")
    usage = result.get("usage")
    actual = result.get("model")
    return {
        "text": text,
        "structured_output": structured if isinstance(structured, dict) else None,
        "usage": usage if isinstance(usage, dict) else None,
        "model": actual if isinstance(actual, str) else None,
    }
