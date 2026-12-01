# SPDX-License-Identifier: MPL-2.0
"""Shared provider settings, nonblocking connection jobs and paid-access decisions."""

import importlib
import json
import time
import webbrowser
from concurrent.futures import CancelledError
from contextlib import ExitStack, contextmanager, nullcontext
from itertools import islice
from urllib.parse import urlsplit

from corinthos.errors import ConflictError, IntegrityError
from corinthos.filesystem import file_lock, plain_path, read_json
from corinthos.provider_discovery import discover
from corinthos.provider_settings import PROVIDERS, TIERS, ProviderSettings
from corinthos.user_state import state_root


def _adapter(provider):
    if provider not in PROVIDERS:
        raise IntegrityError("Select a supported provider.")
    return importlib.import_module("corinthos.provider_adapters." + provider)


def recommendations(provider, models):
    if not models:
        return {tier: None for tier in TIERS}
    default = next((model for model in models if model["is_default"]), models[0])["id"]
    families = {
        "claude": (("opus",), ("sonnet",), ("haiku",)),
        "gemini": (("pro",), ("flash",), ("flash-lite", "flash")),
    }
    names = families.get(provider, ((), (), ()))
    return {
        tier: next(
            (
                model["id"]
                for family in alternatives
                for model in models
                if family in model["id"].lower()
            ),
            default,
        )
        for tier, alternatives in zip(TIERS, names, strict=True)
    }


def _active_operation(provider, generation):
    directory = state_root() / "gui/operations"
    plain_path(directory)
    if not directory.is_dir() or provider is None or generation is None:
        return None
    found = None
    for path in islice(directory.glob("*.json"), 128):
        try:
            value = read_json(path)
            payload = value.get("payload", {})
            if (
                value.get("kind") == "provider"
                and value.get("status") in {"STARTING", "RUNNING"}
                and payload.get("provider") == provider
                and payload.get("generation") == generation
                and value.get("operation_id") == path.stem
            ):
                candidate = (value.get("created_at", 0), path.stem)
                if found is None or candidate > found:
                    found = candidate
        except (OSError, ValueError, IntegrityError, TypeError, AttributeError):
            continue
    return found[1] if found else None


def _installed(provider, record):
    try:
        return (
            discover(provider, record["executable"]) if record["executable"] else discover(provider)
        )
    except (OSError, ValueError):
        return {
            "provider": provider,
            "installed": False,
            "entrypoint": record["executable"],
            "command": None,
            "identity": None,
            "error": "The saved provider path is unavailable. Reconnect or use Select Path.",
        }


def _allowance_allowed(provider, observed):
    allowance = observed["ordinary_usage_allowed"]
    return allowance is True if provider == "codex" else allowance is not False


def get():
    settings = ProviderSettings()
    value = settings.read()
    selected = value["selected_provider"] or value["preferred_provider"]
    account = settings.access_from_snapshot(value, selected)
    installed = {name: _installed(name, record) for name, record in value["providers"].items()}
    record = value["providers"][selected] if selected else None
    observed = record["observation"] if record else None
    if account["project_access"] and (
        not installed[selected]["installed"]
        or installed[selected]["identity"] != record["executable_identity"]
    ):
        account = {
            **account,
            "project_access": False,
            "state": "stale",
            "reason": "The provider executable changed. Reconnect to verify the account.",
        }
    models = observed["models"] if observed else []
    recommended = recommendations(selected, models)
    usage = []
    if account["project_access"] and observed:
        usage = [
            {
                **window,
                "remaining_percent": 100 - window["used_percent"]
                if window["used_percent"] is not None
                else None,
            }
            for window in observed["usage"]
        ]
    result = {
        "preferred_provider": value["preferred_provider"],
        "selected_provider": selected,
        "generation": value["generation"],
        "operation_id": _active_operation(value["selected_provider"], value["generation"]),
        "providers": [
            {key: entry[key] for key in ("provider", "installed", "entrypoint", "error")}
            for entry in installed.values()
        ],
        "account": account,
        "project_access": account["project_access"],
        "execution_allowed": account["project_access"]
        and bool(observed)
        and _allowance_allowed(selected, observed),
        "models": models,
        "tiers": {
            tier: {
                **(record["tiers"][tier] if record else {"model": None, "reasoning_effort": None}),
                "recommended_model": recommended[tier],
            }
            for tier in TIERS
        },
        "usage": usage,
    }
    if len(json.dumps(result, ensure_ascii=True)) > 60_000:
        raise IntegrityError("Provider settings exceed the desktop transport limit.")
    return result


def connect(provider, executable=None, login=True):
    from corinthos import gui

    if provider not in PROVIDERS or type(login) is not bool:
        raise IntegrityError("Select a supported provider connection.")
    if executable is not None and (
        not isinstance(executable, str) or not executable or len(executable) > 4096
    ):
        raise IntegrityError("Select a bounded provider executable path.")
    settings = ProviderSettings()
    record = settings.read()["providers"][provider]
    info = discover(provider, executable) if executable else _installed(provider, record)
    if not info["installed"] and not executable:
        info = discover(provider)
    if not info["installed"]:
        raise IntegrityError(info["error"])
    value = settings.select(provider, info["entrypoint"], info["identity"])
    return gui._start(
        "provider",
        {
            "provider": provider,
            "generation": value["generation"],
            "entrypoint": info["entrypoint"],
            "identity": info["identity"],
            "login": login,
        },
    )


def refresh(provider=None):
    from corinthos import gui

    settings = ProviderSettings()
    value = settings.read()
    provider = provider or value["selected_provider"] or value["preferred_provider"]
    if provider is None:
        raise IntegrityError("Select a provider first.")
    if provider == value["selected_provider"]:
        record = value["providers"][provider]
        info = _installed(provider, record)
        if info["installed"] and info["identity"] == record["executable_identity"]:
            return gui._start(
                "provider",
                {
                    "provider": provider,
                    "generation": value["generation"],
                    "entrypoint": info["entrypoint"],
                    "identity": info["identity"],
                    "login": False,
                },
            )
    return connect(provider, login=False)


def disconnect():
    ProviderSettings().disconnect()
    return get()


def set_model(provider, tier, model, reasoning_effort=None, generation=None):
    settings = ProviderSettings()
    value = settings.read()
    if value["selected_provider"] != provider or (
        generation is not None and value["generation"] != generation
    ):
        raise IntegrityError("The provider connection changed. Refresh its model choices.")
    settings.set_tier(provider, tier, model, reasoning_effort, generation=value["generation"])
    return get()


def require_access(provider=None):
    settings = ProviderSettings()
    access = settings.require_access(provider)
    value = settings.read()
    if (
        value["selected_provider"] != access["provider"]
        or value["generation"] != access["generation"]
    ):
        raise IntegrityError("The provider account connection changed. Start a new run.")
    access = settings.access_from_snapshot(value, access["provider"])
    if not access["project_access"]:
        raise IntegrityError("Provider verification required: " + access["reason"])
    record = value["providers"][access["provider"]]
    info = _installed(access["provider"], record)
    if not info["installed"] or info["identity"] != record["executable_identity"]:
        raise IntegrityError("The provider executable changed. Reconnect to verify the account.")
    return {**access, "executable_identity": info["identity"], "command": info["command"]}


def require_dispatch(provider=None, binding=None):
    access = require_access(provider)
    if binding and any(
        access[key] != binding[key] for key in ("provider", "generation", "executable_identity")
    ):
        raise IntegrityError("The provider account connection changed. Start a new run.")
    value = ProviderSettings().read()
    if (
        value["selected_provider"] != access["provider"]
        or value["generation"] != access["generation"]
    ):
        raise IntegrityError("The provider account connection changed. Start a new run.")
    current = ProviderSettings.access_from_snapshot(value, access["provider"])
    if not current["project_access"]:
        raise IntegrityError("Provider verification required: " + current["reason"])
    access = {**access, **current}
    observed = value["providers"][access["provider"]]["observation"]
    if not _allowance_allowed(access["provider"], observed):
        raise IntegrityError(
            "The provider allowance is exhausted or could not be verified. Refresh the connection."
        )
    return access


@contextmanager
def _refresh_lock(path, cancelled):
    deadline = time.monotonic() + 60
    with ExitStack() as stack:
        while True:
            if cancelled():
                raise CancelledError("Provider verification cancelled.")
            try:
                stack.enter_context(file_lock(path, blocking=False))
                break
            except ConflictError:
                if time.monotonic() >= deadline:
                    raise IntegrityError(
                        "Another provider verification is still running."
                    ) from None
                time.sleep(0.05)
        yield


def ensure_dispatch(provider=None, binding=None, *, cancelled=lambda: False, owner_fd=None):
    """Refresh expired evidence only in an owned execution worker, never the RPC loop."""
    from corinthos.provider_adapters.transport import native_owner

    settings = ProviderSettings()
    value = settings.read()
    provider = provider or value["selected_provider"]
    if binding and (
        value["selected_provider"] != binding["provider"]
        or value["generation"] != binding["generation"]
    ):
        raise IntegrityError("The provider account connection changed. Start a new run.")
    if settings.access(provider)["state"] == "stale":
        with _refresh_lock(settings.catalog.home / "state/provider-refresh.lock", cancelled):
            value = settings.read()
            if binding and value["generation"] != binding["generation"]:
                raise IntegrityError("The provider account connection changed. Start a new run.")
            if settings.access(provider)["state"] == "stale":
                record = value["providers"][provider]
                info = _installed(provider, record)
                if not info["installed"] or info["identity"] != record["executable_identity"]:
                    raise IntegrityError(
                        "The provider executable changed. Reconnect to verify the account."
                    )
                directory = settings.catalog.home / "cache/provider-connections" / provider
                plain_path(directory)
                directory.mkdir(parents=True, exist_ok=True)
                try:
                    with native_owner(owner_fd) if owner_fd is not None else nullcontext():
                        observation = _adapter(provider).probe(
                            info["command"], directory, login=False, cancelled=cancelled, timeout=60
                        )
                    previous = record["observation"]
                    if (
                        previous["account_id"] is not None
                        and observation.get("account_id") != previous["account_id"]
                    ):
                        settings.invalidate(provider, value["generation"])
                        raise IntegrityError(
                            "The provider account changed. Reconnect before starting a new run."
                        )
                    if not settings.observe(provider, value["generation"], observation):
                        raise IntegrityError("The provider connection changed during verification.")
                except Exception:
                    settings.invalidate(provider, value["generation"])
                    raise
    return require_dispatch(provider, binding)


def perform(identity, op):
    from corinthos import gui

    payload = op["payload"]
    provider, generation = payload["provider"], payload["generation"]
    settings = ProviderSettings()

    def cancelled():
        return (
            bool(gui._read_op(identity).get("cancel_requested"))
            or settings.read()["generation"] != generation
        )

    if settings.read()["generation"] != generation:
        return {"message": "Connection was replaced by a newer selection."}
    info = discover(provider, payload["entrypoint"])
    if info["identity"] != payload["identity"]:
        raise IntegrityError("The provider executable changed during connection.")
    directory = settings.catalog.home / "cache/provider-connections" / provider
    plain_path(directory)
    directory.mkdir(parents=True, exist_ok=True)

    def on_login(url):
        parsed = urlsplit(url)
        domains = (
            "openai.com",
            "chatgpt.com",
            "claude.ai",
            "anthropic.com",
            "claude.com",
            "google.com",
            "grok.com",
            "x.ai",
            "x.com",
        )
        if cancelled():
            raise CancelledError("Provider connection cancelled.")
        if (
            parsed.scheme != "https"
            or parsed.username
            or parsed.password
            or not any(
                parsed.hostname == host or (parsed.hostname or "").endswith("." + host)
                for host in domains
            )
        ):
            raise IntegrityError("The provider returned an unsupported sign-in address.")
        gui._change_op(
            identity,
            phase="Complete sign-in in your provider browser window.",
            result={"login_url": url},
        )
        webbrowser.open(url)

    with _refresh_lock(settings.catalog.home / "state/provider-refresh.lock", cancelled):
        if cancelled():
            raise CancelledError("Provider connection cancelled or replaced.")
        previous = settings.read()["providers"][provider]["observation"]
        try:
            observed = _adapter(provider).probe(
                info["command"],
                directory,
                login=payload["login"],
                cancelled=cancelled,
                on_login=on_login,
                timeout=300 if payload["login"] else 60,
            )
        except Exception:
            settings.invalidate(provider, generation)
            raise
        if cancelled():
            raise CancelledError("Provider connection cancelled or replaced.")
        if (
            previous
            and previous["account_id"] is not None
            and observed.get("account_id") != previous["account_id"]
        ):
            settings.invalidate(provider, generation)
            raise IntegrityError(
                "The provider account changed. Reconnect before starting a new run."
            )
        if settings.observe(provider, generation, observed):
            record = settings.read()["providers"][provider]
            for tier, model in recommendations(provider, record["observation"]["models"]).items():
                if record["tiers"][tier]["model"] is None and model:
                    settings.set_tier(
                        provider, tier, model, generation=generation, only_if_unset=True
                    )
        return {"message": settings.access(provider)["reason"], "provider": provider}
