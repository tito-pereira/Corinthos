# SPDX-License-Identifier: MPL-2.0
"""Project-bound source and publishing policy; GitHub credentials stay with gh."""

import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
from concurrent.futures import CancelledError
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from corinthos.errors import ConflictError, CorinthosError
from corinthos.filesystem import atomic_json, file_lock, plain_path, read_json

MODES = {"repo_owner", "repo_collaborator", "no_repo"}
LOCAL_SOURCE = "agents/Repo Simulation"


def _store(root):
    from corinthos.engine.store import EngineStore

    return EngineStore(root)


def _metadata(store):
    with store.connect() as db:
        return dict(db.execute("SELECT key,value FROM engine_meta"))


def _lock(store, locked):
    return nullcontext() if locked else file_lock(store.base / "run.lock", blocking=False)


def _command(argv, cwd, *, cancelled=lambda: False, check=True):
    from corinthos.engine.integration import _command as run

    return run(argv, cwd, cancelled=cancelled, timeout=60, check=check)


def _git(path, *args, check=True, cancelled=lambda: False):
    return _command(
        ["git", "-c", f"safe.directory={Path(path).as_posix()}", "-C", str(path), *args],
        path,
        cancelled=cancelled,
        check=check,
    )


def source_configuration(root, metadata):
    """Resolve metadata without initializing code or trusting a broad internal path."""
    from corinthos.projects import validate_source

    root = Path(root).absolute()
    repository = Path(metadata["repository"]) if metadata.get("repository") else None
    mode = metadata.get("repository_mode", "repo_collaborator" if repository else "no_repo")
    kind = metadata.get("source_kind", "external")
    if mode not in MODES or kind not in {"external", "managed-local"}:
        raise ValueError("Invalid repository mode or source kind in project metadata.")
    if kind == "managed-local":
        expected = root / LOCAL_SOURCE
        marker = read_json(root / "agents/state/managed-source.json")
        if (
            mode != "no_repo"
            or repository != expected
            or metadata.get("layout") != "managed"
            or marker
            != {
                "version": 1,
                "project_id": metadata.get("project_id"),
                "root": str(root),
                "source": str(expected),
            }
        ):
            raise ValueError("The managed local source does not belong to this project.")
        validate_source(expected, root.parents[1])
        plain_path(expected)
        if not expected.is_dir():
            raise ValueError("The managed local source is missing; retained state was preserved.")
    elif repository:
        repository = validate_source(repository, root.parents[1])
        if repository == root or root in repository.parents or repository in root.parents:
            raise ValueError("The external repository and managed project must be separate.")
    return repository, mode, kind


def _generation(store, metadata):
    return (
        metadata.get("repository_generation")
        or hashlib.sha256(
            json.dumps(
                [
                    store.project_id,
                    store.repository_mode,
                    store.source_kind,
                    str(store.repository or ""),
                    metadata.get("repository_base", "main"),
                ]
            ).encode()
        ).hexdigest()
    )


def _unverified():
    return {
        "connected": False,
        "state": "unverified",
        "account_id": None,
        "account_login": None,
        "repository_id": None,
        "full_name": None,
        "role": None,
        "can_push": False,
        "can_open_pr": False,
        "can_merge": False,
        "checked_at": None,
        "error": None,
    }


def repository_snapshot(root):
    store = _store(root)
    metadata = _metadata(store)
    generation = _generation(store, metadata)
    github = _unverified()
    try:
        saved = json.loads(metadata.get("github_verification", "null"))
    except (ValueError, TypeError):
        saved = None
    if isinstance(saved, dict) and saved.get("generation") == generation:
        github.update(saved)
    return {
        "project_id": store.project_id,
        "mode": store.repository_mode,
        "source_kind": store.source_kind,
        "repository": str(store.repository) if store.repository else None,
        "base_branch": metadata.get("repository_base", "main"),
        "generation": generation,
        "github": github,
        "clues": json.loads(metadata.get("repository_clues", "{}")),
    }


def _binding(store, mode, kind, repository):
    metadata = _metadata(store)
    identity = {
        "repository_mode": mode,
        "source_kind": kind,
        "repository": str(repository),
        "repository_base": metadata.get("repository_base", "main"),
    }
    clues = capture_repository_clues(repository)
    old_clues = json.loads(metadata.get("repository_clues", "{}"))
    changed = any(metadata.get(key) != value for key, value in identity.items())
    changed = changed or old_clues.get("remote") != clues.get("remote")
    with store.connect() as db:
        db.executemany("INSERT OR REPLACE INTO engine_meta VALUES(?,?)", identity.items())
        if changed:
            db.execute(
                "INSERT OR REPLACE INTO engine_meta VALUES('repository_generation',?)",
                (uuid4().hex,),
            )
            db.execute(
                "DELETE FROM engine_meta WHERE key IN ('github_verification','github_repository_id')"
            )
            db.execute(
                "UPDATE engine_requests SET status='interrupted' WHERE status IN ('prepared','dispatched')"
            )
        db.execute(
            "INSERT OR REPLACE INTO engine_meta VALUES('repository_clues',?)",
            (json.dumps(clues),),
        )


def provision_local_source(root, *, locked=False):
    store = _store(root)
    if not store.managed:
        raise ValueError("A managed project is required for local source.")
    with _lock(store, locked):
        store = _store(root)
        source = store.root / LOCAL_SOURCE
        if store.repository and store.repository != source:
            raise ValueError("Changing external source to No Repo requires explicit migration.")
        plain_path(source)
        marker_path = store.base / "managed-source.json"
        expected = {
            "version": 1,
            "project_id": store.project_id,
            "root": str(store.root),
            "source": str(source),
        }
        marker = read_json(marker_path)
        if marker is not None and marker != expected:
            raise ValueError("The managed local source ownership marker differs.")
        if source.exists() and any(source.iterdir()) and marker is None:
            raise ValueError("The unowned local source directory was preserved.")
        source.mkdir(parents=True, exist_ok=True)
        if marker is None:
            atomic_json(marker_path, expected)
        git_directory = source / ".git"
        if git_directory.exists():
            plain_path(git_directory)
        else:
            _git(source, "init", "-b", "main")
        if _git(source, "remote", check=False)[1]:
            raise ValueError("No Repo source must not have a Git remote.")
        if _git(source, "rev-parse", "--verify", "HEAD", check=False)[0]:
            hooks = store.base / "empty-git-hooks"
            plain_path(hooks)
            hooks.mkdir(exist_ok=True)
            _git(
                source,
                "-c",
                f"core.hooksPath={hooks.as_posix()}",
                "-c",
                "user.name=Corinthos",
                "-c",
                "user.email=corinthos@localhost",
                "commit",
                "--allow-empty",
                "-m",
                "Initialize local project",
            )
        if _git(source, "symbolic-ref", "--short", "HEAD")[1] != "main":
            raise ValueError("The managed local source must retain its main checkout.")
        _binding(store, "no_repo", "managed-local", source)
        return source


def configure_repository(
    root, mode, repository=None, *, locked=False, catalog_locked=False, operation_owner=None
):
    if mode not in MODES:
        raise ValueError("Supply a supported repository mode.")
    store = _store(root)
    if not store.managed:
        raise ValueError("Repository modes require a managed project.")
    from corinthos.projects import ProjectCatalog

    marker = read_json(store.base / "project.json")
    catalog = ProjectCatalog(marker["catalog_home"])
    with (
        nullcontext() if catalog_locked else file_lock(catalog.home / "state/catalog.lock"),
        _lock(store, locked),
    ):
        with catalog._connect() as db:
            catalog._reconcile_reservations(db)
            claim = db.execute(
                "SELECT owner FROM project_operation_reservations WHERE project_id=?",
                (store.project_id,),
            ).fetchone()
        if claim and claim["owner"] != operation_owner:
            raise ConflictError("This project already has an active project operation.")
        if mode == "no_repo":
            if repository is not None and Path(repository).absolute() != store.root / LOCAL_SOURCE:
                raise ValueError("No Repo uses only its owned managed local source.")
            provision_local_source(root, locked=True)
        else:
            from corinthos.projects import validate_source

            chosen = repository or (store.repository if store.source_kind == "external" else None)
            if chosen is None:
                raise ValueError(
                    "Select an external repository before connecting a repository mode."
                )
            target = validate_source(chosen, store.root.parents[1])
            plain_path(target)
            home = store.root.parents[1]
            if (
                not target.is_dir()
                or target == home
                or home in target.parents
                or target in home.parents
            ):
                raise ValueError(
                    "Select an existing external repository outside managed Corinthos data."
                )
            catalog._source_available(target, operation_owner)
            _binding(store, mode, "external", target)
        return repository_snapshot(root)


def github_repository_name(remote):
    if not isinstance(remote, str) or not remote or len(remote) > 2048:
        return None
    if remote.startswith("git@github.com:"):
        path = remote.removeprefix("git@github.com:")
    else:
        try:
            value = urlsplit(remote)
            if value.hostname != "github.com" or value.query or value.fragment or value.password:
                return None
            if value.scheme == "https" and (value.username or value.port not in (None, 443)):
                return None
            if value.scheme == "ssh" and (value.username != "git" or value.port not in (None, 22)):
                return None
            if value.scheme not in {"https", "ssh"}:
                return None
            path = value.path.removeprefix("/")
        except ValueError:
            return None
    path = path.removesuffix(".git")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*", path):
        return None
    return path.lower()


def capture_repository_clues(repository):
    from corinthos.runtime import _files

    path = Path(repository).absolute()
    plain_path(path)
    if not path.is_dir():
        raise ValueError("Select an existing repository directory.")
    head_code, head = _git(path, "rev-parse", "--verify", "HEAD", check=False)
    remote_code, remote = _git(path, "remote", "get-url", "origin", check=False)
    name = github_repository_name(remote) if not remote_code else None
    return {
        "remote": f"https://github.com/{name}.git" if name else None,
        "head": head if not head_code and re.fullmatch(r"[0-9a-f]{40,64}", head) else None,
        "fingerprint": hashlib.sha256(
            json.dumps(_files(path), sort_keys=True).encode()
        ).hexdigest(),
    }


def verify_repository_clues(repository, saved):
    current = capture_repository_clues(repository)
    if not isinstance(saved, dict):
        raise ValueError("Supply retained repository identification clues.")
    expected_remote = github_repository_name(saved.get("remote"))
    current_remote = github_repository_name(current.get("remote"))
    remote_match = expected_remote == current_remote if expected_remote and current_remote else None
    history_match = None
    saved_head = saved.get("head")
    if (
        isinstance(saved_head, str)
        and re.fullmatch(r"[0-9a-f]{40,64}", saved_head)
        and current["head"]
    ):
        exists = _git(repository, "cat-file", "-e", saved_head + "^{commit}", check=False)[0] == 0
        if exists:
            history_match = (
                _git(
                    repository,
                    "merge-base",
                    "--is-ancestor",
                    saved_head,
                    current["head"],
                    check=False,
                )[0]
                == 0
            )
    identified = remote_match is True and history_match is True
    return {
        "identified": identified,
        "status": "match" if identified else "uncertain",
        "remote_match": remote_match,
        "history_match": history_match,
        "source_changed": current["fingerprint"] != saved.get("fingerprint"),
        "current": current,
    }


def _gh_json(endpoint, repository, *, cancelled=lambda: False):
    _, output = _command(
        github_command("api", "--hostname", "github.com", endpoint),
        repository,
        cancelled=cancelled,
    )
    result = json.loads(output)
    if not isinstance(result, dict):
        raise ValueError("GitHub returned an unexpected response.")
    return result


def verify_github(root, *, cancelled=lambda: False, locked=False):
    store = _store(root)
    with _lock(store, locked):
        if cancelled():
            raise CancelledError("GitHub verification cancelled.")
        snapshot = repository_snapshot(root)
        observed = {**_unverified(), "generation": snapshot["generation"]}
        observed["checked_at"] = datetime.now(UTC).isoformat()
        try:
            if store.repository_mode == "no_repo" or store.repository is None:
                raise ValueError("No Repo has no GitHub connection.")
            clues = capture_repository_clues(store.repository)
            name = github_repository_name(clues["remote"])
            if not name:
                raise ValueError("Configure a credential-free GitHub origin for this repository.")
            user = _gh_json("user", store.repository, cancelled=cancelled)
            remote = _gh_json("repos/" + name, store.repository, cancelled=cancelled)
            if not isinstance(user.get("id"), int) or not isinstance(user.get("login"), str):
                raise ValueError("GitHub account identity is unavailable.")
            if (
                not isinstance(remote.get("id"), int)
                or str(remote.get("full_name", "")).lower() != name
            ):
                raise ValueError("GitHub repository identity does not match the bound source.")
            metadata = _metadata(store)
            if metadata.get("github_repository_id") not in (None, str(remote["id"])):
                raise ValueError(
                    "GitHub repository identity changed; explicitly reconnect the project."
                )
            permissions = remote.get("permissions", {})
            if not isinstance(permissions, dict):
                raise ValueError("GitHub did not report effective repository permissions.")
            write = any(permissions.get(key) is True for key in ("push", "maintain", "admin"))
            writable = (
                write and remote.get("archived") is not True and remote.get("disabled") is not True
            )
            role = next(
                (
                    name
                    for name in ("admin", "maintain", "push", "pull")
                    if permissions.get(name) is True
                ),
                "read",
            )
            observed.update(
                {
                    "connected": True,
                    "state": "connected",
                    "account_id": str(user["id"]),
                    "account_login": user["login"],
                    "repository_id": str(remote["id"]),
                    "full_name": remote["full_name"],
                    "role": role,
                    "can_push": writable,
                    "can_open_pr": writable
                    or (not remote.get("private") and not remote.get("archived")),
                    "can_merge": writable,
                    "is_personal_owner": remote.get("owner", {}).get("id") == user["id"],
                }
            )
            if repository_snapshot(root)["generation"] != snapshot["generation"]:
                raise ValueError("Repository mode changed during GitHub verification.")
            if capture_repository_clues(store.repository)["remote"] != clues["remote"]:
                raise ValueError("Repository origin changed during GitHub verification.")
        except CancelledError:
            raise
        except (OSError, ValueError, TimeoutError, CorinthosError):
            observed = {
                **_unverified(),
                "state": "unavailable",
                "generation": snapshot["generation"],
                "checked_at": observed["checked_at"],
                "error": "GitHub connection could not be verified. Check the signed-in account and repository access.",
            }
        with store.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO engine_meta VALUES('github_verification',?)",
                (json.dumps(observed),),
            )
            if observed["connected"]:
                db.execute(
                    "INSERT OR REPLACE INTO engine_meta VALUES('github_repository_id',?)",
                    (observed["repository_id"],),
                )
        return repository_snapshot(root)


def github_command(*arguments):
    from corinthos.providers import validate_command
    from corinthos.runtime_gate import installation_root

    configured = os.environ.get("CORINTHOS_GH")
    if configured:
        target = Path(configured)
        if not target.is_absolute():
            raise ValueError("CORINTHOS_GH must identify an absolute executable path.")
        plain_path(target, file=True)
        return validate_command([str(target), *arguments])
    installed = installation_root()
    if installed:
        target = installed / "toolchains/github/bin/gh.exe"
        plain_path(target, file=True)
        if target.is_file():
            return validate_command([str(target), *arguments])
    return validate_command(["gh", *arguments])


def connect_github(root, *, cancelled=lambda: False, observer=None, locked=False):
    from corinthos.process_control import start_process

    store = _store(root)
    with _lock(store, locked):
        if store.repository_mode == "no_repo" or store.repository is None:
            raise ValueError("Select a connected repository mode before GitHub login.")
        if cancelled():
            raise CancelledError("GitHub connection cancelled.")
        existing = verify_github(root, cancelled=cancelled, locked=True)
        if existing["github"]["connected"]:
            return existing
        command = github_command(
            "auth",
            "login",
            "--hostname",
            "github.com",
            "--web",
            "--git-protocol",
            "https",
            "--skip-ssh-key",
        )
        with (
            tempfile.TemporaryDirectory(prefix="Corinthos-GitHub-") as temporary,
            (Path(temporary) / "login-output").open("wb") as output,
        ):
            output_path = Path(temporary) / "login-output"
            managed = start_process(
                command,
                cwd=store.repository,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
            )
            deadline, seen = time.monotonic() + 600, ""
            try:
                while managed.process.poll() is None:
                    if cancelled():
                        raise CancelledError("GitHub connection cancelled.")
                    if time.monotonic() > deadline:
                        raise TimeoutError("GitHub connection timed out.")
                    with output_path.open("rb") as current_output:
                        raw = current_output.read(64001)
                    if len(raw) > 64000:
                        raise ValueError("GitHub login output exceeds the supported limit.")
                    text = raw.decode("utf-8", errors="replace")
                    if observer and text != seen:
                        code = re.search(r"\b[A-Z0-9]{4}-[A-Z0-9]{4}\b", text)
                        observer(
                            {
                                "phase": "github-login",
                                "message": "Complete GitHub sign-in in your browser.",
                                "login_url": "https://github.com/login/device",
                                "user_code": code[0] if code else None,
                            }
                        )
                    seen = text
                    time.sleep(0.1)
            finally:
                if not managed.finish():
                    raise RuntimeError("GitHub login process cleanup could not be confirmed.")
            if managed.returncode:
                raise ValueError("GitHub login did not complete successfully.")
        return verify_github(root, cancelled=cancelled, locked=True)
