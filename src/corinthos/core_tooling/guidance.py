# SPDX-License-Identifier: MPL-2.0
"""Load verified upstream instruction bodies without pretending to run a shell skill."""

import hashlib
import json
from importlib.resources import files
from pathlib import PurePosixPath
from uuid import uuid4

from corinthos.errors import CorinthosError


class ToolingError(CorinthosError):
    """A required core capability could not produce its promised evidence."""


class GuidanceLoader:
    def __init__(self, resource_root=None):
        self.root = resource_root or files("corinthos.resources").joinpath("core_tooling")

    def load(self, role="implement-feature", mode="full"):
        if mode not in {"lite", "full", "ultra"}:
            raise ToolingError("Unsupported Ponytail mode.")
        if not isinstance(role, str) or not role or len(role) > 80:
            raise ToolingError("Supply a bounded instruction role.")
        try:
            manifest = json.loads(self.root.joinpath("manifest.json").read_text(encoding="utf-8"))
            capability = manifest["ponytail"]
            if manifest["schema_version"] != 1 or capability["version"] != "5.3.3":
                raise ToolingError("Unsupported pinned Ponytail capability.")
            assets = []
            bodies = []
            for name in ("main", "review") if role == "review-feature" else ("main",):
                asset = capability[name]
                path = PurePosixPath(asset["path"])
                if path.is_absolute() or ".." in path.parts or "\\" in str(path):
                    raise ToolingError("Invalid bundled instruction path.")
                data = self.root.joinpath(*path.parts).read_bytes()
                digest = hashlib.sha256(data).hexdigest()
                if digest != asset["sha256"]:
                    raise ToolingError("Bundled instruction digest does not match its manifest.")
                bodies.append(data.decode("utf-8"))
                assets.append({"path": str(path), "sha256": digest})
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise ToolingError(
                "Pinned Ponytail instructions are unavailable or invalid."
            ) from error
        instructions = (
            f"Apply the bundled Ponytail instructions in {mode} mode for {role}.\n\n"
            + "\n\n".join(bodies)
        )
        return {
            "instructions": instructions,
            "receipt": {
                "kind": "instructions-loaded",
                "tool": "ponytail",
                "version": capability["version"],
                "mode": mode,
                "role": role,
                "load_id": uuid4().hex,
                "assets": assets,
                "instructions_sha256": hashlib.sha256(instructions.encode()).hexdigest(),
            },
        }
