# SPDX-License-Identifier: MPL-2.0
"""Non-secret provider preferences and expiring account observations in global SQLite."""

import json
import math
import time
from copy import deepcopy
from uuid import uuid4

from corinthos.errors import IntegrityError
from corinthos.projects import ProjectCatalog

PROVIDERS = ("claude", "codex", "gemini", "grok")
TIERS = ("High", "Medium", "Low")
VERIFICATION_SECONDS = 300


def _text(value, label, limit=256, *, nullable=False):
    if value is None and nullable:
        return None
    if (
        not isinstance(value, str)
        or not value
        or len(value) > limit
        or any(ord(char) < 32 for char in value)
    ):
        raise IntegrityError(f"Supply a bounded provider {label}.")
    return value


def _provider(value):
    if value not in PROVIDERS:
        raise IntegrityError("Select a supported provider.")
    return value


def _tier(value):
    if value not in TIERS:
        raise IntegrityError("Select High, Medium or Low model potency.")
    return value


def _number(value, label, minimum, maximum, *, nullable=False):
    if value is None and nullable:
        return None
    if (
        type(value) not in (int, float)
        or not math.isfinite(value)
        or not minimum <= value <= maximum
    ):
        raise IntegrityError(f"Invalid provider {label}.")
    return value


def _observation(value, checked_at):
    if not isinstance(value, dict):
        raise IntegrityError("Invalid provider observation.")
    authenticated, eligible = value.get("authenticated"), value.get("eligible")
    if (
        type(authenticated) is not bool
        or (eligible is not None and type(eligible) is not bool)
        or (eligible is True and not authenticated)
    ):
        raise IntegrityError("Invalid provider account observation.")
    models, usage = value.get("models", []), value.get("usage", [])
    if not isinstance(models, list) or len(models) > 100:
        raise IntegrityError("The provider model catalog exceeds its supported size.")
    if not isinstance(usage, list) or len(usage) > 8:
        raise IntegrityError("Invalid provider usage windows.")
    normalized_models, seen = [], set()
    for model in models:
        if not isinstance(model, dict):
            raise IntegrityError("Invalid provider model.")
        identity = _text(model.get("id"), "model identifier")
        if identity in seen:
            raise IntegrityError("Duplicate provider model identifier.")
        seen.add(identity)
        efforts = model.get("reasoning_efforts", [])
        if not isinstance(efforts, list) or len(efforts) > 16:
            raise IntegrityError("Invalid provider reasoning efforts.")
        efforts = [_text(effort, "reasoning effort", 32) for effort in efforts]
        default = model.get("default_effort")
        if len(set(efforts)) != len(efforts) or (default is not None and default not in efforts):
            raise IntegrityError("Invalid provider default reasoning effort.")
        is_default = model.get("is_default", False)
        if type(is_default) is not bool:
            raise IntegrityError("Invalid provider default model.")
        normalized_models.append(
            {
                "id": identity,
                "label": _text(model.get("label", identity), "model label", 128),
                "reasoning_efforts": efforts,
                "default_effort": default,
                "is_default": is_default,
            }
        )
    normalized_usage = []
    for window in usage:
        if not isinstance(window, dict):
            raise IntegrityError("Invalid provider usage window.")
        minutes = window.get("window_minutes")
        if minutes is not None and (type(minutes) is not int or not 1 <= minutes <= 527040):
            raise IntegrityError("Invalid provider usage window length.")
        normalized_usage.append(
            {
                "label": _text(window.get("label"), "usage label", 128),
                "used_percent": _number(
                    window.get("used_percent"), "used percentage", 0, 100, nullable=True
                ),
                "window_minutes": minutes,
                "resets_at": _number(
                    window.get("resets_at"), "reset time", 0, 10**12, nullable=True
                ),
                "model_id": _text(window.get("model_id"), "usage model", nullable=True),
            }
        )
    ordinary = value.get("ordinary_usage_allowed")
    if ordinary is not None and type(ordinary) is not bool:
        raise IntegrityError("Invalid provider usage permission.")
    result = {
        "authenticated": authenticated,
        "eligible": eligible,
        "plan": _text(value.get("plan"), "plan", 128, nullable=True),
        "account_id": _text(value.get("account_id"), "account identifier", nullable=True),
        "models": normalized_models,
        "ordinary_usage_allowed": ordinary,
        "usage": normalized_usage,
        "checked_at": _number(checked_at, "verification time", 0, 10**12),
    }
    if len(json.dumps(result, ensure_ascii=True)) > 48 * 1024:
        raise IntegrityError("The provider observation exceeds its supported size.")
    return result


def _default():
    return {
        "version": 1,
        "preferred_provider": None,
        "selected_provider": None,
        "generation": None,
        "providers": {
            provider: {
                "executable": None,
                "executable_identity": None,
                "tiers": {tier: {"model": None, "reasoning_effort": None} for tier in TIERS},
                "observation": None,
            }
            for provider in PROVIDERS
        },
    }


class ProviderSettings:
    key = "provider-definitions.v1"

    def __init__(self, home=None):
        self.catalog = ProjectCatalog(home)

    def _load(self, db):
        row = db.execute("SELECT value FROM settings WHERE key=?", (self.key,)).fetchone()
        if row is None:
            return _default()
        try:
            if len(row[0]) > 256 * 1024:
                raise ValueError()
            value = json.loads(row[0])
            if (
                not isinstance(value, dict)
                or set(value) != set(_default())
                or type(value["version"]) is not int
                or value["version"] != 1
                or set(value["providers"]) != set(PROVIDERS)
            ):
                raise ValueError()
            for name in ("preferred_provider", "selected_provider"):
                if value[name] is not None:
                    _provider(value[name])
            _text(value["generation"], "connection generation", 64, nullable=True)
            for record in value["providers"].values():
                if set(record) != {"executable", "executable_identity", "tiers", "observation"}:
                    raise ValueError()
                _text(record["executable"], "executable path", 4096, nullable=True)
                _text(record["executable_identity"], "executable identity", 512, nullable=True)
                if set(record["tiers"]) != set(TIERS):
                    raise ValueError()
                for selection in record["tiers"].values():
                    if set(selection) != {"model", "reasoning_effort"}:
                        raise ValueError()
                    _text(selection["model"], "model identifier", nullable=True)
                    _text(selection["reasoning_effort"], "reasoning effort", 32, nullable=True)
                if record["observation"] is not None:
                    observed = record["observation"]
                    if _observation(observed, observed["checked_at"]) != observed:
                        raise ValueError()
            return value
        except (ValueError, KeyError, TypeError, RecursionError) as error:
            raise IntegrityError(
                "Invalid saved provider settings; existing data was preserved."
            ) from error

    def read(self):
        with self.catalog._connect() as db:
            return self._load(db)

    def _change(self, transform):
        with self.catalog._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            value = self._load(db)
            result = transform(value)
            data = json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
            if len(data) > 256 * 1024:
                raise IntegrityError("Provider settings exceed their supported size.")
            db.execute(
                "INSERT INTO settings(key,value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (self.key, data),
            )
            return deepcopy(result)

    def select(self, provider, executable=None, executable_identity=None):
        _provider(provider)
        _text(executable, "executable path", 4096, nullable=True)
        _text(executable_identity, "executable identity", 512, nullable=True)

        def apply(value):
            value["selected_provider"] = provider
            value["generation"] = uuid4().hex
            record = value["providers"][provider]
            record["observation"] = None
            if executable is not None:
                record["executable"] = executable
                record["executable_identity"] = executable_identity
            return value

        return self._change(apply)

    def observe(self, provider, generation, observation):
        _provider(provider)

        def apply(value):
            if value["selected_provider"] != provider or value["generation"] != generation:
                return False
            normalized = _observation(observation, time.time())
            value["providers"][provider]["observation"] = normalized
            if normalized["authenticated"]:
                value["preferred_provider"] = provider
            return True

        return self._change(apply)

    def disconnect(self):
        def apply(value):
            provider = value["selected_provider"]
            if provider is not None:
                value["providers"][provider]["observation"] = None
            value["selected_provider"] = None
            value["generation"] = uuid4().hex
            return value

        return self._change(apply)

    def invalidate(self, provider, generation):
        _provider(provider)

        def apply(value):
            if value["selected_provider"] != provider or value["generation"] != generation:
                return False
            value["providers"][provider]["observation"] = None
            value["generation"] = uuid4().hex
            return True

        return self._change(apply)

    def set_tier(self, provider, tier, model, effort=None, *, generation=None, only_if_unset=False):
        _provider(provider)
        _tier(tier)
        _text(model, "model identifier", nullable=True)
        _text(effort, "reasoning effort", 32, nullable=True)

        def apply(value):
            if generation is not None and (
                value["generation"] != generation or value["selected_provider"] != provider
            ):
                raise IntegrityError("The provider connection changed. Refresh its model choices.")
            record = value["providers"][provider]
            if only_if_unset and record["tiers"][tier]["model"] is not None:
                return value
            observed = record["observation"]
            models = observed["models"] if observed else []
            selected = next((item for item in models if item["id"] == model), None)
            if model is not None and selected is None:
                raise IntegrityError("Select a model from the provider's current catalog.")
            if effort is not None and (
                selected is None or effort not in selected["reasoning_efforts"]
            ):
                raise IntegrityError("Select a reasoning effort supported by this model.")
            record["tiers"][tier] = {"model": model, "reasoning_effort": effort}
            return value

        return self._change(apply)

    def access(self, provider=None, *, now=None):
        return self.access_from_snapshot(self.read(), provider, now=now)

    @staticmethod
    def access_from_snapshot(value, provider=None, *, now=None):
        """Describe account access from an already validated settings snapshot."""
        selected = value["selected_provider"]
        if provider is not None:
            _provider(provider)
        provider = provider or selected
        observed = value["providers"][provider]["observation"] if provider else None
        checked = observed["checked_at"] if observed else None
        current = time.time() if now is None else now
        state = "unknown"
        if provider is None or provider != selected:
            state = "signed_out"
        elif observed is not None:
            if not observed["authenticated"]:
                state = "signed_out"
            elif not 0 <= current - checked < VERIFICATION_SECONDS:
                state = "stale"
            elif observed["eligible"] is True:
                state = "paid"
            elif observed["eligible"] is False:
                state = "ineligible"
        reasons = {
            "signed_out": "Select and connect a provider to verify subscription access.",
            "unknown": "Provider subscription verification is unavailable.",
            "stale": "Provider subscription verification expired; refresh the connection.",
            "ineligible": "This account does not have a verified eligible paid subscription.",
            "paid": "Paid subscription verified.",
        }
        return {
            "project_access": state == "paid",
            "state": state,
            "reason": reasons[state],
            "provider": provider,
            "generation": value["generation"],
            "checked_at": checked,
            "expires_at": checked + VERIFICATION_SECONDS if checked is not None else None,
            "plan": observed["plan"] if observed else None,
        }

    def require_access(self, provider=None, *, now=None):
        result = self.access(provider, now=now)
        if not result["project_access"]:
            raise IntegrityError("Provider verification required: " + result["reason"])
        return result

    def resolve_tier(self, provider, tier):
        _provider(provider)
        _tier(tier)
        value = self.read()
        record = value["providers"][provider]
        selected = record["tiers"][tier]
        observed = record["observation"]
        model = (
            next((item for item in observed["models"] if item["id"] == selected["model"]), None)
            if observed
            else None
        )
        if model is None or (
            selected["reasoning_effort"] is not None
            and selected["reasoning_effort"] not in model["reasoning_efforts"]
        ):
            return None
        return selected
