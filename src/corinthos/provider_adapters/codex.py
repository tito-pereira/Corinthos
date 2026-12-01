# SPDX-License-Identifier: MPL-2.0
"""Codex-managed account RPC and scoped native execution without credential access."""

import json
import math
import tempfile
from concurrent.futures import CancelledError
from pathlib import Path
from urllib.parse import urlsplit

from corinthos.provider_adapters.transport import JsonPeer, run_native

_PAID_PLANS = {
    "plus",
    "pro",
    "prolite",
    "promax",
    "team",
    "business",
    "self_serve_business_prolite",
    "self_serve_business_usage_based",
    "ent26",
    "enterprise",
    "enterprise_cbp_automation",
    "enterprise_cbp_usage_based",
}


def _prefix(executable):
    return [executable] if isinstance(executable, str) else list(executable)


def _text(value, label, maximum=256):
    if (
        not isinstance(value, str)
        or not value
        or len(value) > maximum
        or any(ord(char) < 32 for char in value)
    ):
        raise ValueError(f"Invalid native Codex {label}.")
    return value


def _models(peer):
    cursor, cursors, models, identities = None, set(), [], set()
    while True:
        page = peer.rpc("model/list", {"cursor": cursor, "limit": 100, "includeHidden": False})
        if not isinstance(page, dict) or not isinstance(page.get("data"), list):
            raise ValueError("Invalid native Codex model catalog.")
        for item in page["data"]:
            if not isinstance(item, dict):
                raise ValueError("Invalid native Codex model catalog entry.")
            if item.get("hidden") is True:
                continue
            identity = _text(item.get("model", item.get("id")), "model identifier")
            if identity in identities:
                continue
            options = item.get("supportedReasoningEfforts", [])
            if not isinstance(options, list) or len(options) > 16:
                raise ValueError("Invalid native Codex reasoning options.")
            efforts = [
                _text(option.get("reasoningEffort"), "reasoning effort", 32)
                for option in options
                if isinstance(option, dict)
            ]
            if len(efforts) != len(options) or len(set(efforts)) != len(efforts):
                raise ValueError("Invalid native Codex reasoning options.")
            default = item.get("defaultReasoningEffort")
            if default is not None and default not in efforts:
                raise ValueError("Invalid native Codex default reasoning effort.")
            label = _text(item.get("displayName", identity), "model label", 1024)[:128]
            models.append(
                {
                    "id": identity,
                    "label": label,
                    "reasoning_efforts": efforts,
                    "default_effort": default,
                    "is_default": item.get("isDefault") is True,
                }
            )
            identities.add(identity)
            if len(models) > 100:
                raise ValueError("Native Codex catalog exceeds its supported size.")
        cursor = page.get("nextCursor")
        if cursor is None:
            return models
        _text(cursor, "catalog cursor", 4096)
        if cursor in cursors or len(cursors) >= 10:
            raise ValueError("Native Codex catalog pagination did not complete.")
        cursors.add(cursor)


def _usage(value):
    if not isinstance(value, dict):
        raise ValueError("Invalid native Codex usage response.")
    ordinary = value.get("ordinaryUsageAllowed")
    ordinary = ordinary if type(ordinary) is bool else None
    by_id = value.get("rateLimitsByLimitId")
    if by_id is not None and not isinstance(by_id, dict):
        raise ValueError("Invalid native Codex usage buckets.")
    snapshots = list(by_id.items()) if by_id else [("Codex", value.get("rateLimits"))]
    windows = []
    for key, snapshot in snapshots:
        if not isinstance(snapshot, dict):
            raise ValueError("Invalid native Codex usage snapshot.")
        label = snapshot.get("limitName") or snapshot.get("limitId") or key
        label = _text(label, "usage label", 128)
        model = snapshot.get("normalModelSlug")
        if model is not None:
            _text(model, "usage model")
        for name in ("primary", "secondary"):
            window = snapshot.get(name)
            if window is None:
                continue
            if not isinstance(window, dict):
                raise ValueError("Invalid native Codex usage window.")
            used = window.get("usedPercent")
            if type(used) not in (int, float) or not math.isfinite(used) or not 0 <= used <= 100:
                raise ValueError("Invalid native Codex used percentage.")
            minutes, reset = window.get("windowDurationMins"), window.get("resetsAt")
            if minutes is not None and (type(minutes) is not int or not 1 <= minutes <= 527040):
                raise ValueError("Invalid native Codex usage duration.")
            if reset is not None and (
                type(reset) not in (int, float)
                or not math.isfinite(reset)
                or not 0 <= reset <= 10**12
            ):
                raise ValueError("Invalid native Codex usage reset.")
            windows.append(
                {
                    "label": f"{label} {name}"[:128],
                    "used_percent": used,
                    "window_minutes": minutes,
                    "resets_at": reset,
                    "model_id": model,
                }
            )
    if len(windows) > 8:
        raise ValueError("Native Codex usage exceeds its supported window count.")
    account = value.get("accountId")
    if account is not None:
        _text(account, "account identifier")
    return ordinary, windows, account


def probe(
    executable, cwd, *, login=False, cancelled=lambda: False, on_login=lambda url: None, timeout=60
):
    with JsonPeer(
        _prefix(executable) + ["app-server"],
        cwd,
        timeout=timeout,
        cancelled=cancelled,
        jsonrpc=False,
    ) as peer:
        peer.rpc(
            "initialize",
            {"clientInfo": {"name": "corinthos", "title": "Corinthos", "version": "0.1.0"}},
        )
        peer.send({"method": "initialized", "params": {}})
        account_result = peer.rpc("account/read", {"refreshToken": True})
        if not isinstance(account_result, dict):
            raise ValueError("Invalid native Codex account response.")
        account = account_result.get("account")
        if account is None and login:
            auth = peer.rpc("account/login/start", {"type": "chatgpt"})
            if not isinstance(auth, dict) or auth.get("type") != "chatgpt":
                raise ValueError("Unsupported native Codex login response.")
            login_id = _text(auth.get("loginId"), "login identity")
            url = _text(auth.get("authUrl"), "login URL", 8192)
            if urlsplit(url).scheme != "https":
                raise ValueError("Native Codex login requires an HTTPS URL.")
            try:
                on_login(url)
                event = peer.wait(
                    lambda item: (
                        item.get("method") == "account/login/completed"
                        and item.get("params", {}).get("loginId") == login_id
                    )
                )
                if event["params"].get("success") is not True:
                    raise RuntimeError("Native Codex login did not complete successfully.")
            except BaseException:
                try:
                    peer.send(
                        {
                            "id": "corinthos-cancel-login",
                            "method": "account/login/cancel",
                            "params": {"loginId": login_id},
                        }
                    )
                except (OSError, ValueError):
                    pass
                raise
            account_result = peer.rpc("account/read", {"refreshToken": True})
            account = account_result.get("account") if isinstance(account_result, dict) else None
        result = {
            "authenticated": account is not None,
            "eligible": None,
            "plan": None,
            "account_id": None,
            "models": [],
            "ordinary_usage_allowed": None,
            "usage": [],
        }
        if account is None:
            return result
        if not isinstance(account, dict):
            raise ValueError("Invalid native Codex account.")
        if account.get("type") != "chatgpt":
            if account.get("type") in {"apiKey", "amazonBedrock", "gcp"}:
                result["eligible"] = False
            return result
        plan = account.get("planType")
        if plan is not None:
            _text(plan, "subscription plan", 128)
        result["plan"] = plan
        result["eligible"] = True if plan in _PAID_PLANS else False if plan == "free" else None
        if result["eligible"] is False:
            return result
        try:
            result["models"] = _models(peer)
        except (RuntimeError, ValueError):
            pass
        try:
            quota = peer.rpc("account/rateLimits/read", {})
            if isinstance(quota, dict) and type(quota.get("ordinaryUsageAllowed")) is bool:
                result["ordinary_usage_allowed"] = quota["ordinaryUsageAllowed"]
            ordinary, windows, identity = _usage(quota)
            result.update(ordinary_usage_allowed=ordinary, usage=windows, account_id=identity)
        except (RuntimeError, ValueError):
            pass
        current = peer.rpc("account/read", {"refreshToken": True})
        if not isinstance(current, dict) or current.get("account") != account:
            raise RuntimeError("The native Codex account changed during verification; reconnect.")
        return result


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
    _text(model, "selected model")
    command = _prefix(executable) + [
        "--ask-for-approval",
        "never",
        "exec",
        "--json",
        "--sandbox",
        "workspace-write",
        "--skip-git-repo-check",
        "--ephemeral",
        "--model",
        model,
    ]
    if reasoning_effort is not None:
        _text(reasoning_effort, "selected reasoning effort", 32)
        command += ["-c", "model_reasoning_effort=" + json.dumps(reasoning_effort)]
    with tempfile.TemporaryDirectory(prefix="corinthos-codex-") as temporary:
        if schema is not None:
            if not isinstance(schema, dict):
                raise ValueError("Codex output schema must be an object.")
            path = Path(temporary) / "output-schema.json"
            path.write_text(json.dumps(schema), encoding="utf-8")
            command += ["--output-schema", str(path)]
        raw = run_native(
            command + ["-"], prompt, cwd, timeout=timeout, cancelled=cancelled, owner_fd=owner_fd
        )
    text, usage, completed = None, None, False
    for line in raw.splitlines():
        event = json.loads(line)
        if not isinstance(event, dict):
            raise ValueError("Invalid native Codex execution event.")
        if event.get("type") in {"turn.failed", "error"}:
            raise RuntimeError("Native Codex turn failed.")
        if event.get("type") == "item.completed":
            item = event.get("item")
            if isinstance(item, dict) and item.get("type") == "agent_message":
                text = item.get("text")
        if event.get("type") == "turn.completed":
            completed = True
            usage = event.get("usage")
    if not completed or not isinstance(text, str) or not text:
        raise RuntimeError("Native Codex did not return a completed assistant response.")
    if usage is not None and not isinstance(usage, dict):
        raise ValueError("Invalid native Codex token usage.")
    structured = json.loads(text) if schema is not None else None
    if schema is not None and not isinstance(structured, dict):
        raise ValueError("Native Codex structured response must be an object.")
    if cancelled():
        raise CancelledError("Provider operation cancelled.")
    return {"text": text, "structured_output": structured, "usage": usage, "model": None}
