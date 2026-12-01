# SPDX-License-Identifier: MPL-2.0
"""Resolve logical skill potency without inventing a provider model mapping."""

import re

from corinthos.provider_settings import PROVIDERS, ProviderSettings

_TIERS = {"High", "Medium", "Low"}


def model_selection(root, stage, profile, provider="command", skill=None):
    if profile.get("deterministic"):
        return {
            "model_potency": None,
            "requested_model": None,
            "model_selection": "deterministic",
        }
    potency = profile.get("model_potency")
    if skill:
        fields = re.findall(r"(?m)^Model Potency:[ \t]*([^\r\n]*)", skill)
        if len(fields) > 1:
            raise ValueError("The skill contains conflicting model potency fields.")
        if fields and fields[0].strip():
            potency = fields[0].strip()
    if potency not in _TIERS and potency is not None:
        raise ValueError(f"Unsupported model potency for {stage}.")
    selection = (
        ProviderSettings().resolve_tier(provider, potency)
        if provider in PROVIDERS and potency is not None
        else None
    )
    return {
        "model_potency": potency,
        "requested_model": selection["model"] if selection else None,
        "requested_reasoning_effort": selection["reasoning_effort"] if selection else None,
        "model_selection": "sqlite-default" if selection else "provider-default-unmapped",
    }
