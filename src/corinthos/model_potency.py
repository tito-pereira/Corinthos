# SPDX-License-Identifier: MPL-2.0
"""Resolve logical skill potency without inventing a provider model mapping."""

import re
from pathlib import Path

from corinthos.filesystem import plain_path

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
    model = None
    # Claude's compatibility file may override the shared provider-independent mapping.
    names = (
        ("CLAUDE.md", "AGENTS.md") if provider.casefold().startswith("claude") else ("AGENTS.md",)
    )
    for name in names:
        path = Path(root) / name
        plain_path(path, file=True)
        if not path.is_file() or potency is None:
            continue
        if path.stat().st_size > 65_536:
            raise ValueError("Compact project model mappings before dispatch.")
        matches = re.findall(rf"(?m)^{potency}:[ \t]*([^\r\n]*)", path.read_text(encoding="utf-8"))
        if len(matches) > 1:
            raise ValueError(f"Conflicting {potency} model mapping in {name}.")
        if matches and matches[0].strip():
            model = matches[0].strip()
            if len(model) > 256 or any(ord(char) < 32 for char in model):
                raise ValueError("Supply a bounded model identifier in the project mapping.")
            break
    return {
        "model_potency": potency,
        "requested_model": model,
        "model_selection": "project-mapping" if model else "provider-default-unmapped",
    }
