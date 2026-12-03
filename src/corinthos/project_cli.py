# SPDX-License-Identifier: MPL-2.0
"""Shared managed-project operations for terminal and standalone engine users."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from corinthos.analysis import analyze_project
from corinthos.errors import CorinthosError
from corinthos.projects import ProjectCatalog, projects_list, read_project


def parser():
    result = argparse.ArgumentParser(prog="corinthos project")
    commands = result.add_subparsers(dest="action", required=True)
    for action in (
        "create",
        "import",
        "retry",
        "discard",
        "relink",
        "show",
        "list",
        "migrate",
        "analyze",
        "validate",
        "testing",
        "trashed",
        "trash",
        "restore-inspect",
        "restore",
        "purge",
        "repository",
    ):
        command = commands.add_parser(action)
        command.add_argument("--home")
        if action in {"create", "import"}:
            command.add_argument("--name", required=action == "create")
            command.add_argument("--description", default="")
            command.add_argument("--mode", choices=("repo_owner", "repo_collaborator", "no_repo"))
        if action in {"create", "import", "relink"}:
            command.add_argument("--repository", required=action != "create")
        if action in {
            "retry",
            "discard",
            "relink",
            "show",
            "trash",
            "restore-inspect",
            "restore",
            "purge",
        }:
            command.add_argument("--project-id", required=True)
        if action in {"analyze", "migrate", "validate", "testing", "repository"}:
            command.add_argument("--root", required=True)
        if action in {"import", "retry", "analyze", "restore"}:
            command.add_argument("--provider")
        if action in {"restore-inspect", "restore"}:
            command.add_argument("--repository")
        if action == "restore":
            command.add_argument("--strategy", choices=("maintain", "update"), default="maintain")
            command.add_argument("--atlas-slot", type=int)
        if action == "purge":
            command.add_argument(
                "--confirm",
                action="store_true",
                help="Permanently delete the managed project, including No Repo source.",
            )
        if action == "repository":
            command.add_argument("operation", choices=("get", "set", "verify", "connect"))
            command.add_argument("--mode", choices=("repo_owner", "repo_collaborator", "no_repo"))
            command.add_argument("--repository")
        if action == "validate":
            command.add_argument("--group")
        if action == "testing":
            command.add_argument("operation", choices=("list", "set", "remove", "sync"))
            command.add_argument("--name")
            command.add_argument("--command-json")
            command.add_argument("--path", action="append", default=[])
    return result


def execute(args):
    if args.action == "repository":
        from corinthos.engine.store import EngineStore
        from corinthos.engine.workflow import require_active
        from corinthos.repositories import (
            configure_repository,
            connect_github,
            repository_snapshot,
            verify_github,
        )

        require_active(EngineStore(args.root))
        if args.operation == "set":
            if not args.mode:
                raise ValueError("Select --mode before changing repository policy.")
            return configure_repository(args.root, args.mode, args.repository)
        if args.operation == "connect":
            return connect_github(args.root)
        if args.operation == "verify":
            return verify_github(args.root)
        return repository_snapshot(args.root)
    if args.action == "testing":
        from corinthos import testing

        if args.operation == "set":
            return testing.set_check(args.root, args.name, json.loads(args.command_json or "null"))
        if args.operation == "remove":
            return testing.remove_check(args.root, args.name)
        if args.operation == "sync":
            return testing.sync_ci(args.root, args.path)
        return {"checks": testing.checks(args.root)}
    if args.action == "validate":
        from corinthos.engine.store import EngineStore
        from corinthos.testing import run_checks

        worktree = (
            EngineStore(args.root).get("group", args.group)["worktree"] if args.group else None
        )
        return run_checks(args.root, worktree=worktree)
    if args.action == "list" and args.home is None:
        return projects_list()
    catalog = ProjectCatalog(args.home)
    if args.action == "create":
        return catalog.create(
            args.name, args.description, args.repository, repository_mode=args.mode
        )
    if args.action == "list":
        return {"projects": catalog.list()}
    if args.action == "show":
        return catalog.get(args.project_id)
    if args.action == "discard":
        return catalog.discard_import(args.project_id)
    if args.action == "relink":
        return catalog.relink(args.project_id, args.repository)
    if args.action == "migrate":
        return catalog.migrate(args.root)
    if args.action == "trashed":
        return {"projects": catalog.trashed()}
    if args.action == "trash":
        return catalog.trash(args.project_id)
    if args.action == "restore-inspect":
        return catalog.inspect_restore(args.project_id, args.repository)
    if args.action == "purge":
        if not args.confirm:
            raise ValueError(
                "Permanent deletion requires --confirm; external repositories are preserved."
            )
        return catalog.purge(args.project_id)

    def analyzer(project):
        return analyze_project(project, args.provider)

    if args.action == "import":
        return catalog.import_project(
            args.repository, args.name, args.description, analyzer, repository_mode=args.mode
        )
    if args.action == "restore":
        return catalog.restore(
            args.project_id,
            strategy=args.strategy,
            repository=args.repository,
            atlas_slot=args.atlas_slot,
            analyzer=analyzer,
        )
    if args.action == "retry":
        return catalog.retry_import(args.project_id, analyzer)
    if args.action == "analyze":
        project = read_project(Path(args.root).absolute())
        catalog = ProjectCatalog(project["catalog_home"])
        return catalog.retry_import(project["project_id"], analyzer)
    raise ValueError("Unsupported managed-project operation.")


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        from corinthos.provider_service import require_access

        require_access()
        value = execute(args)
        print(json.dumps(value, ensure_ascii=True, indent=2))
        return (
            1
            if isinstance(value, dict)
            and (
                value.get("import_error")
                or value.get("analysis_incomplete")
                or value.get("identified") is False
                or value.get("status") in {"failed", "changes-needed", "blocked"}
            )
            else 0
        )
    except (CorinthosError, ValueError, OSError, RuntimeError, sqlite3.Error) as error:
        print(str(error) or type(error).__name__, file=sys.stderr)
        return 1
