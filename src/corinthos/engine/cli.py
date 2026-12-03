# SPDX-License-Identifier: MPL-2.0
"""Manual and automated entrypoints for the reusable internal engine."""

import argparse
import json
import sqlite3
import subprocess
import sys
from concurrent.futures import CancelledError
from pathlib import Path

from corinthos.engine import api
from corinthos.engine.store import EngineStore
from corinthos.engine.workflow import CoreEngine
from corinthos.errors import CorinthosError


def parser():
    result = argparse.ArgumentParser(prog="corinthos engine")
    commands = result.add_subparsers(dest="action", required=True)
    for action in (
        "init",
        "status",
        "attempt",
        "context",
        "result",
        "export",
        "run",
        "codemaster",
        "integrate",
        "cancel",
        "recover",
        "report",
        "integrations",
        "authorize-integrations",
        "reconcile-integrations",
    ):
        command = commands.add_parser(action)
        command.add_argument("--root", required=True)
        if action == "integrations":
            command.add_argument("--cursor", type=int, default=0)
        if action == "authorize-integrations":
            command.add_argument(
                "--candidate",
                action="append",
                required=True,
                help="Authorize this exact tested owner-mode candidate to merge on GitHub.",
            )
        if action == "reconcile-integrations":
            command.add_argument(
                "--candidate",
                action="append",
                help="Recheck a saved merge outcome without sending a merge request.",
            )
        if action in {"attempt", "export"}:
            command.add_argument("--task", required=True)
        if action == "attempt":
            command.add_argument("--instructions")
        if action == "context":
            command.add_argument("--stage", required=True)
            command.add_argument("--idea")
            command.add_argument("--group")
            command.add_argument("--task")
            command.add_argument("--attempt")
        if action == "result":
            command.add_argument("--request", required=True)
            command.add_argument("--file", required=True)
        if action in {"run", "codemaster", "integrate"}:
            command.add_argument("--group", action="append", required=True)
            execution = command.add_mutually_exclusive_group(required=True)
            execution.add_argument("--command-json")
            execution.add_argument("--provider", choices=("codex", "claude", "gemini", "grok"))
            command.add_argument("--max-attempts", type=int, default=3)
            command.add_argument("--timeout", type=float, default=3600)
        if action in {"codemaster", "integrate"}:
            command.add_argument(
                "--local",
                action="store_true",
                help="Validate a candidate without publishing or updating main.",
            )
            command.add_argument("--remote", default="origin")
            command.add_argument("--base", default="main")
            command.add_argument("--provider-name", default="command")
        if action in {"cancel", "recover", "report"}:
            command.add_argument("--run-id", required=True)
        if action == "report":
            command.add_argument("--budget", type=int)
            command.add_argument(
                "--full", action="store_true", help="Include all local operation details."
            )
    for kind in ("idea", "group", "task", "decision"):
        entity = commands.add_parser(kind)
        sub = entity.add_subparsers(dest="record_action", required=True)
        for action in ("add", "list", "remove", "edit"):
            command = sub.add_parser(action)
            command.add_argument("--root", required=True)
            command.set_defaults(kind=kind)
            if action in {"remove", "edit"}:
                command.add_argument("--id", required=True)
            if action in {"add", "edit"}:
                command.add_argument("--title", required=action == "add")
                if kind != "group":
                    command.add_argument("--description", default="" if action == "add" else None)
                if kind == "group":
                    command.add_argument("--idea", required=action == "add")
                    command.add_argument("--worktree")
                if kind == "task":
                    command.add_argument("--group", required=action == "add")
                    command.add_argument("--acceptance", default="" if action == "add" else None)
            if action == "list" and kind == "task":
                command.add_argument("--group")
            if action == "list" and kind in {"group", "task"}:
                command.add_argument("--include-archived", action="store_true")
        aliases = {
            "idea": {"get-ideas": "list"},
            "group": {"get-groups": "list", "add-group": "add", "rmv-group": "remove"},
            "task": {},
            "decision": {"add-decision": "add", "rmv-decision": "remove"},
        }
        for alias, action in aliases[kind].items():
            command = commands.add_parser(alias, parents=[sub.choices[action]], add_help=False)
            command.set_defaults(kind=kind, record_action=action)
    return result


def _execution_provider(args):
    from corinthos.engine.provider import provider_for
    from corinthos.providers import command_for

    return provider_for(
        command_for(args.provider) if args.provider else json.loads(args.command_json),
        name=args.provider or getattr(args, "provider_name", "command"),
        timeout=args.timeout,
    )


def execute(args):
    if args.action == "init":
        store = EngineStore.initialize(args.root)
        return {"project_id": store.project_id, "root": str(store.root), "initialized": True}
    if args.action == "status":
        return api.status(args.root)
    if args.action == "integrations":
        return api.integrations(args.root, cursor=args.cursor)
    if args.action == "authorize-integrations":
        return api.authorize_integrations(args.root, args.candidate)
    if args.action == "reconcile-integrations":
        return api.reconcile_integrations(args.root, args.candidate)
    if args.action == "report":
        if args.full:
            with CoreEngine(args.root) as engine:
                return engine.performance(args.run_id, args.budget)
        return api.report(args.root, args.run_id, args.budget)
    if args.action in {"run", "codemaster", "integrate"}:
        command = getattr(args, "admitted_provider", None) or _execution_provider(args)
    store = EngineStore(args.root)
    if getattr(args, "kind", None):
        if args.record_action == "list":
            filters = {"group_id": args.group} if getattr(args, "group", None) else {}
            rows = store.list(args.kind, **filters)
            if args.kind in {"group", "task"} and not args.include_archived:
                rows = [row for row in rows if row["status"] != "archived"]
            return {"items": rows}
        from corinthos.engine.workflow import require_active

        require_active(store)
        if args.record_action == "remove":
            return store.remove(args.kind, args.id)
        fields = {
            key: value
            for key, value in vars(args).items()
            if key in {"title", "description", "acceptance", "worktree", "idea", "group"}
            and value is not None
        }
        for old, new in (("idea", "idea_id"), ("group", "group_id")):
            if old in fields:
                fields[new] = fields.pop(old)
        if args.record_action == "edit":
            return store.update(args.kind, args.id, **fields)
        if args.kind == "group" and "worktree" not in fields:
            from corinthos.engine.integration import create_group

            return create_group(args.root, fields["idea_id"], fields["title"])
        return store.add(args.kind, **fields)
    if args.action == "attempt":
        return store.attempt(args.task, args.instructions)
    if args.action == "export":
        return {name: str(path) for name, path in store.export_task(args.task).items()}
    if args.action in {"codemaster", "integrate"}:
        from corinthos.engine.integration import IntegrationQueue, run_pipeline

        options = dict(
            command=command,
            provider_name=args.provider or args.provider_name,
            publish=not args.local,
            remote=args.remote,
            base=args.base,
        )
        if args.action == "integrate":
            return IntegrationQueue(args.root, timeout=args.timeout).integrate(
                args.group, **options
            )
        return run_pipeline(
            args.root, args.group, max_attempts=args.max_attempts, timeout=args.timeout, **options
        )
    with CoreEngine(args.root) as engine:
        if args.action == "context":
            return engine.context(
                args.stage,
                idea_id=args.idea,
                group_id=args.group,
                task_id=args.task,
                attempt_id=args.attempt,
            )
        if args.action == "result":
            source = Path(args.file)
            if source.stat().st_size > 2_000_000:
                raise ValueError("Result file exceeds the supported limit.")
            return engine.result(args.request, json.loads(source.read_text(encoding="utf-8")))
        if args.action == "cancel":
            return engine.cancel(args.run_id)
        if args.action == "recover":
            return engine.recover(args.run_id)
        if args.action == "run":
            return engine.run_groups(
                args.group,
                command,
                args.max_attempts,
                args.timeout,
                provider_name=args.provider or "command",
            )
    raise ValueError("Unsupported engine operation.")


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        from corinthos.provider_service import require_access

        if args.action not in {"cancel", "recover", "report"}:
            require_access()
        if args.action in {"run", "codemaster", "integrate"}:
            args.admitted_provider = _execution_provider(args)
        value = execute(args)
        print(json.dumps(value, ensure_ascii=True, indent=2))
        return (
            2
            if args.action
            in {
                "run",
                "codemaster",
                "integrate",
                "authorize-integrations",
                "reconcile-integrations",
            }
            and value.get("status")
            not in {
                "success",
                "validated",
                "pr_pending",
                "awaiting_authorization",
                "integrated_local",
                "merged_remotely",
                "awaiting_github_merge",
            }
            else 0
        )
    except (
        CorinthosError,
        ValueError,
        OSError,
        RuntimeError,
        sqlite3.Error,
        subprocess.SubprocessError,
        CancelledError,
    ) as error:
        print(str(error) or type(error).__name__, file=sys.stderr)
        return 1


def standalone(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["project"]:
        from corinthos.project_cli import main as project_main

        return project_main(argv[1:])
    return main(argv[1:] if argv[:1] == ["engine"] else argv)
