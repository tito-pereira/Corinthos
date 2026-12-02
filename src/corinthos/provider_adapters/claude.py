# SPDX-License-Identifier: MPL-2.0
"""Claude Code's native initialization and headless structured-result contracts."""

import json
from uuid import uuid4

from corinthos.provider_adapters.transport import JsonPeer, run_native

MINIMUM_VERSION = (2, 1, 259)
_PAID_PLANS = {"pro", "max", "ultra", "team", "teams", "enterprise"}
_API_SOURCES = {"api", "api_key", "api_key_helper", "bedrock", "vertex", "third_party"}


class _InitializationRejected(RuntimeError):
    pass


def _command(executable):
    return [executable] if isinstance(executable, str) else list(executable)


def _initialize(executable, cwd, timeout, cancelled):
    command = _command(executable) + [
        "-p",
        "--input-format",
        "stream-json",
        "--output-format",
        "stream-json",
        "--verbose",
    ]
    with JsonPeer(command, cwd, timeout=timeout, cancelled=cancelled) as peer:
        identity = uuid4().hex
        peer.send(
            {
                "type": "control_request",
                "request_id": identity,
                "request": {"subtype": "initialize", "hooks": None},
            }
        )
        reply = peer.wait(
            lambda frame: (
                frame.get("type") == "control_response"
                and isinstance(frame.get("response"), dict)
                and frame["response"].get("request_id") == identity
            )
        )["response"]
        if reply.get("subtype") != "success":
            raise _InitializationRejected(
                "Claude Code initialization failed; check native sign-in and version."
            )
        result = reply.get("response")
        if not isinstance(result, dict):
            raise ValueError("Claude Code returned an invalid initialization result.")
        return result


def _models(models):
    if not isinstance(models, list) or len(models) > 100:
        raise ValueError("Claude Code returned an invalid model catalog.")
    catalog = []
    for model in models:
        if not isinstance(model, dict):
            raise ValueError("Claude Code returned an invalid model.")
        identity, label = model.get("value"), model.get("displayName")
        if not isinstance(identity, str) or not identity or not isinstance(label, str) or not label:
            raise ValueError("Claude Code omitted a model identifier or label.")
        efforts = model.get("supportedEffortLevels")
        if efforts is None:
            efforts = []
        if not isinstance(efforts, list) or any(not isinstance(item, str) for item in efforts):
            raise ValueError("Claude Code returned invalid model effort options.")
        catalog.append(
            {
                "id": identity,
                "label": label[:128],
                "reasoning_efforts": efforts,
                "default_effort": None,
                "is_default": False,
            }
        )
    return catalog


def _observation(value):
    account = value.get("account")
    if account is None:
        account = {}
    if not isinstance(account, dict):
        raise ValueError("Claude Code returned invalid account metadata.")
    plan = account.get("subscriptionType")
    if plan is not None and (not isinstance(plan, str) or not plan or len(plan) > 128):
        raise ValueError("Claude Code returned an invalid subscription type.")
    token_source = account.get("tokenSource")
    if token_source is not None and not isinstance(token_source, str):
        raise ValueError("Claude Code returned an invalid authentication source.")
    token_source = (token_source or "").casefold()
    api_source = account.get("apiKeySource")
    api_account = api_source not in (None, "", "none") or token_source in _API_SOURCES
    authenticated = (token_source != "none" or api_account) and bool(
        plan or token_source not in {"", "none", "unknown"} or account.get("email") or api_account
    )
    eligible = None
    if not authenticated:
        eligible = None
    elif api_account or (plan and plan.casefold() == "free"):
        eligible = False
    elif plan and plan.casefold() in _PAID_PLANS:
        eligible = True
    catalog = []
    try:
        catalog = _models(value.get("models", []))
    except ValueError:
        pass
    return {
        "authenticated": authenticated,
        "eligible": eligible,
        "plan": plan,
        "account_id": None,
        "models": catalog,
        "ordinary_usage_allowed": None,
        "usage": [],
    }


def probe(
    executable, cwd, *, login=False, cancelled=lambda: False, on_login=lambda url: None, timeout=60
):
    try:
        result = _observation(_initialize(executable, cwd, timeout, cancelled))
    except _InitializationRejected:
        if not login:
            raise
        result = {"authenticated": False}
    if login and not result["authenticated"]:
        run_native(
            _command(executable) + ["auth", "login"], "", cwd, timeout=timeout, cancelled=cancelled
        )
        result = _observation(_initialize(executable, cwd, timeout, cancelled))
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
    command = _command(executable) + [
        "-p",
        "--model",
        model,
        "--output-format",
        "json",
        "--permission-mode",
        "auto",
        "--permission-prompts",
        "none",
    ]
    if reasoning_effort is not None:
        command.extend(["--effort", reasoning_effort])
    if schema is not None:
        command.extend(["--json-schema", json.dumps(schema, separators=(",", ":"))])
    value = json.loads(
        run_native(command, prompt, cwd, timeout=timeout, cancelled=cancelled, owner_fd=owner_fd)
    )
    if (
        not isinstance(value, dict)
        or value.get("type") != "result"
        or value.get("subtype") != "success"
        or value.get("is_error") is not False
    ):
        raise RuntimeError("Claude Code did not complete the requested task successfully.")
    structured = value.get("structured_output")
    if schema is not None and not isinstance(structured, dict):
        raise ValueError("Claude Code omitted the required structured task result.")
    text = value.get("result") or ""
    if not isinstance(text, str) or (structured is not None and not isinstance(structured, dict)):
        raise ValueError("Claude Code returned an invalid task result.")
    usage = value.get("usage")
    if usage is not None and not isinstance(usage, dict):
        raise ValueError("Claude Code returned invalid task usage.")
    reported_model = value.get("model")
    model_usage = value.get("modelUsage")
    if reported_model is None and isinstance(model_usage, dict) and len(model_usage) == 1:
        reported_model = next(iter(model_usage))
    if reported_model is not None and not isinstance(reported_model, str):
        raise ValueError("Claude Code returned an invalid reported model.")
    return {"text": text, "structured_output": structured, "usage": usage, "model": reported_model}
