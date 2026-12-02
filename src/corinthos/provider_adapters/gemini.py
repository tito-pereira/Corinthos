# SPDX-License-Identifier: MPL-2.0
"""Gemini's native ACP account command and scoped coding sessions."""

import json
import re
from concurrent.futures import CancelledError
from pathlib import Path

from corinthos.provider_adapters.transport import MAX_OUTPUT, JsonPeer

_PAID = {
    "google ai pro",
    "google ai ultra",
    "gemini code assist standard",
    "gemini code assist enterprise",
    "google code assist standard",
    "google code assist enterprise",
}
_FREE = {"free", "gemini code assist for individuals", "gemini code assist free"}


def _prefix(executable):
    return [executable] if isinstance(executable, str) else list(executable)


def _initialize(peer):
    value = peer.rpc(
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
    if not isinstance(value, dict) or value.get("protocolVersion") != 1:
        raise ValueError("Gemini did not negotiate the supported ACP protocol.")
    return value


def _new_session(peer, cwd, initialized, *, login=False):
    def request():
        peer.send(
            {
                "jsonrpc": "2.0",
                "id": "corinthos-session",
                "method": "session/new",
                "params": {"cwd": str(Path(cwd).absolute()), "mcpServers": []},
            }
        )
        return peer.wait(lambda event: event.get("id") == "corinthos-session")

    reply = request()
    if reply.get("error", {}).get("code") == -32000:
        if not login:
            return None
        methods = initialized.get("authMethods", [])
        if not any(item.get("id") == "oauth-personal" for item in methods):
            raise RuntimeError("Gemini does not advertise native Google sign-in.")
        peer.rpc("authenticate", {"methodId": "oauth-personal"})
        reply = request()
    if "error" in reply:
        raise RuntimeError("Gemini could not open its native session.")
    session = reply.get("result")
    if not isinstance(session, dict) or not isinstance(session.get("sessionId"), str):
        raise ValueError("Gemini omitted its session identity.")
    return session


def _models(session):
    state = session.get("models", {})
    if not isinstance(state, dict):
        raise ValueError("Gemini returned an invalid model catalog.")
    values = state.get("availableModels", [])
    if not isinstance(values, list):
        raise ValueError("Gemini returned an invalid model catalog.")
    result = []
    for item in values[:100]:
        if not isinstance(item, dict):
            raise ValueError("Gemini returned an invalid model catalog entry.")
        identity = item.get("modelId")
        if not isinstance(identity, str) or not identity or len(identity) > 256:
            raise ValueError("Gemini returned an invalid model identifier.")
        result.append(
            {
                "id": identity,
                "label": str(item.get("name") or identity)[:128],
                "reasoning_efforts": [],
                "default_effort": None,
                "is_default": identity == state.get("currentModelId"),
            }
        )
    return result


def _update(event, session):
    params = event.get("params", {})
    return (
        params.get("update", {})
        if event.get("method") == "session/update" and params.get("sessionId") == session
        else {}
    )


def _prompt(peer, session, text):
    peer.send(
        {
            "jsonrpc": "2.0",
            "id": "corinthos-prompt",
            "method": "session/prompt",
            "params": {"sessionId": session, "prompt": [{"type": "text", "text": text}]},
        }
    )
    chunks = []
    length = 0
    try:
        while True:
            event = peer.next()
            if event.get("id") == "corinthos-prompt":
                if "error" in event:
                    raise RuntimeError("Gemini rejected the native prompt.")
                result = event.get("result", {})
                if result.get("stopReason") == "cancelled":
                    raise CancelledError("Gemini cancelled its turn.")
                if result.get("stopReason") != "end_turn":
                    raise RuntimeError("Gemini did not complete its native turn.")
                return result, "".join(chunks)
            update = _update(event, session)
            content = update.get("content", {})
            if (
                update.get("sessionUpdate") == "agent_message_chunk"
                and content.get("type") == "text"
            ):
                if update.get("_meta", {}).get("reset") is True:
                    chunks.clear()
                    length = 0
                part = content.get("text")
                if not isinstance(part, str):
                    raise ValueError("Gemini returned an invalid message chunk.")
                length += len(part.encode("utf-8"))
                if length > MAX_OUTPUT:
                    raise ValueError("Gemini response exceeds its supported size.")
                chunks.append(part)
            elif "method" in event and "id" in event:
                peer.send(
                    {
                        "jsonrpc": "2.0",
                        "id": event["id"],
                        "error": {"code": -32601, "message": "Unsupported client request."},
                    }
                )
    except CancelledError:
        try:
            peer.send(
                {"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": session}},
                allow_cancelled=True,
            )
        except (OSError, ValueError):
            pass
        raise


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
        _prefix(executable) + ["--acp"], cwd, timeout=timeout, cancelled=cancelled
    ) as peer:
        initialized = _initialize(peer)
        session = _new_session(peer, cwd, initialized, login=login)
        if session is None:
            return observation
        observation["authenticated"] = True
        try:
            observation["models"] = _models(session)
        except ValueError:
            pass
        identity = session["sessionId"]
        advertised = peer.wait(
            lambda event: (
                _update(event, identity).get("sessionUpdate") == "available_commands_update"
            )
        )
        commands = _update(advertised, identity).get("availableCommands", [])
        if not any(item.get("name") == "about" for item in commands):
            return observation
        result, text = _prompt(peer, identity, "/about")
        tokens = result.get("usage", {}).get("totalTokens")
        if type(tokens) is not int or tokens != 0:
            raise ValueError("Gemini did not confirm a zero-token native account command.")
        tiers = re.findall(r"(?m)^- Tier:[ \t]*([^\r\n]+)$", text)
        methods = re.findall(r"(?m)^- Auth Type:[ \t]*([^\r\n]+)$", text)
        plan = tiers[0].strip() if len(tiers) == 1 and len(tiers[0]) <= 128 else None
        auth = methods[0].strip() if len(methods) == 1 else None
        normalized = plan.casefold() if plan else None
        if auth == "oauth-personal":
            observation["eligible"] = (
                True if normalized in _PAID else False if normalized in _FREE else None
            )
        elif auth in {"gemini-api-key", "vertex-ai", "google-default", "gateway"}:
            observation["eligible"] = False
        observation["plan"] = plan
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
        raise ValueError("Gemini ACP does not advertise a reasoning-effort selector.")
    if schema is not None:
        prompt += "\n\nReturn only a JSON object satisfying this schema:\n" + json.dumps(schema)
    with JsonPeer(
        _prefix(executable) + ["--acp"],
        cwd,
        timeout=timeout,
        cancelled=cancelled,
        owner_fd=owner_fd,
    ) as peer:
        initialized = _initialize(peer)
        session = _new_session(peer, cwd, initialized)
        if session is None:
            raise RuntimeError("Gemini sign-in must be restored before execution.")
        if model not in {item["id"] for item in _models(session)}:
            raise ValueError("Select a model from Gemini's current catalog.")
        modes = session.get("modes", {}).get("availableModes", [])
        if not any(item.get("id") == "yolo" for item in modes):
            raise RuntimeError("Gemini does not advertise the required unattended execution mode.")
        identity = session["sessionId"]
        peer.rpc("session/set_mode", {"sessionId": identity, "modeId": "yolo"})
        peer.rpc("session/set_model", {"sessionId": identity, "modelId": model})
        result, text = _prompt(peer, identity, prompt)
    structured = json.loads(text) if schema is not None else None
    if schema is not None and not isinstance(structured, dict):
        raise ValueError("Gemini must return a structured task object.")
    reported = result.get("usage", {})
    usage = {
        target: reported[source]
        for source, target in (
            ("inputTokens", "input_tokens"),
            ("outputTokens", "output_tokens"),
            ("totalTokens", "total_tokens"),
            ("cachedReadTokens", "cached_input_tokens"),
        )
        if type(reported.get(source)) is int and reported[source] >= 0
    }
    models = result.get("_meta", {}).get("quota", {}).get("model_usage", [])
    actual = {item.get("model") for item in models if isinstance(item.get("model"), str)}
    return {
        "text": text,
        "structured_output": structured,
        "usage": usage or None,
        "model": next(iter(actual)) if len(actual) == 1 else None,
    }
