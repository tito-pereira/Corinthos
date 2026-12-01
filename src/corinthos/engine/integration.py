# SPDX-License-Identifier: MPL-2.0
"""Validate isolated group candidates and integrate them serially without force pushes."""

import json
import re
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import CancelledError
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlparse

from corinthos.engine.execution_context import ExecutionContext, new_id
from corinthos.engine.provider import provider_for, validate_response
from corinthos.engine.store import EngineStore, now
from corinthos.filesystem import file_lock, plain_path
from corinthos.process_control import start_process
from corinthos.providers import validate_command
from corinthos.testing import run_checks

_SCHEMA = """
CREATE TABLE IF NOT EXISTS engine_integrations(
 id TEXT PRIMARY KEY, run_id TEXT NOT NULL, group_id TEXT NOT NULL,
 worktree TEXT NOT NULL, head TEXT, base TEXT, candidate TEXT, status TEXT NOT NULL,
 pr_url TEXT, evidence TEXT NOT NULL, error TEXT, created_at TEXT NOT NULL);
"""


def _command(argv, cwd, *, cancelled=lambda: False, timeout=120, owner_fd=None, check=True):
    if cancelled():
        raise CancelledError("Codemaster integration cancelled.")
    argv = validate_command(argv)
    with tempfile.TemporaryFile() as output:
        managed = start_process(
            argv,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            owner_fd=owner_fd,
        )
        deadline = time.monotonic() + timeout
        try:
            while managed.process.poll() is None:
                if cancelled():
                    raise CancelledError("Codemaster integration cancelled.")
                if time.monotonic() >= deadline:
                    raise TimeoutError("Codemaster command timed out.")
                if output.tell() > 2_000_000:
                    raise ValueError("Codemaster command output exceeds the supported limit.")
                time.sleep(0.02)
        finally:
            if not managed.finish():
                raise RuntimeError("Codemaster descendants could not be confirmed stopped.")
        output.seek(0)
        raw = output.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError("Codemaster command output exceeds the supported limit.")
    text = raw.decode("utf-8", errors="replace").strip()
    if check and managed.returncode:
        raise ValueError(f"Command failed ({managed.returncode}): {text[:4000]}")
    return managed.returncode, text


def _git(root, *args, **kwargs):
    plain_path(root)
    return _command(["git", "-C", str(root), *args], root, **kwargs)


def _common(root):
    _, value = _git(root, "rev-parse", "--git-common-dir")
    return (Path(root) / value).resolve()


def create_group(root, idea_id, title, worktree=None):
    store = EngineStore(root)
    if worktree is not None:
        return store.add("group", idea_id=idea_id, title=title, worktree=str(worktree))
    if not store.managed or not store.repository:
        raise ValueError("Register a managed Git repository or supply an existing worktree.")
    store.get("idea", idea_id)
    identity = new_id()
    with file_lock(store.base / "run.lock", blocking=False):
        destination = _group_worktree(store, identity)
        return store._add("group", idea_id=idea_id, title=title, worktree=str(destination))


def _group_worktree(store, identity, *, reuse=False):
    if not store.managed or not store.repository:
        raise ValueError("Group proposals require a managed registered Git repository.")
    destination = store.root / "agents/worktrees" / identity
    plain_path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    branch = "corinthos/group-" + identity
    if reuse and destination.exists():
        if (
            _common(destination) != _common(store.source_root)
            or _git(destination, "symbolic-ref", "--short", "HEAD")[1] != branch
            or _git(destination, "status", "--porcelain")[1]
            or _git(destination, "rev-parse", "HEAD")[1]
            != _git(store.source_root, "rev-parse", "HEAD")[1]
        ):
            raise ValueError("Retained group allocation changed; its worktree was preserved.")
        return destination
    arguments = ["worktree", "add", "-b", branch, str(destination), "HEAD"]
    if (
        reuse
        and _git(store.source_root, "show-ref", "--verify", "refs/heads/" + branch, check=False)[0]
        == 0
    ):
        if (
            _git(store.source_root, "rev-parse", "refs/heads/" + branch)[1]
            != _git(store.source_root, "rev-parse", "HEAD")[1]
        ):
            raise ValueError("Retained group allocation changed; its branch was preserved.")
        arguments = ["worktree", "add", str(destination), branch]
    _git(
        store.source_root,
        *arguments,
    )
    return destination


class IntegrationQueue:
    def __init__(self, root, *, publisher=None, cancelled=lambda: False, timeout=3600):
        self.store = EngineStore(root)
        if not self.store.managed or not self.store.repository:
            raise ValueError("Codemaster integration requires a managed registered repository.")
        self.publisher, self.external_cancelled, self.timeout = publisher, cancelled, timeout
        self.run_id, self.owner_fd = None, None
        with self.store.connect() as db:
            db.executescript(_SCHEMA)

    def _cancelled(self):
        return self.external_cancelled() or bool(
            self.run_id and self.store.run(self.run_id)["status"] == "cancel-requested"
        )

    def git(self, root, *args, check=True):
        return _git(
            root,
            *args,
            cancelled=self._cancelled,
            timeout=self.timeout,
            owner_fd=self.owner_fd,
            check=check,
        )

    def preflight(self, group_ids, base="main"):
        self._validate_repository()
        if self._cancelled():
            raise CancelledError("Codemaster integration cancelled.")
        if not group_ids or len(group_ids) != len(set(group_ids)):
            raise ValueError("Select distinct implementation groups.")
        common = _common(self.store.source_root)
        branches, snapshots = set(), {}
        for identity in group_ids:
            group = self.store.get("group", identity)
            worktree = Path(group["worktree"])
            self._validate_source(worktree)
            if (
                worktree.resolve() == self.store.source_root.resolve()
                or _common(worktree) != common
            ):
                raise ValueError("Groups require dedicated worktrees of the registered repository.")
            _, branch = self.git(worktree, "symbolic-ref", "--short", "HEAD")
            if branch in branches or branch in {"main", "master", base}:
                raise ValueError("Groups require distinct working branches, separate from main.")
            branches.add(branch)
            if self.git(worktree, "status", "--porcelain")[1]:
                raise ValueError("Group worktrees must be clean before provider execution.")
            snapshots[identity] = {
                "branch": branch,
                "head": self.git(worktree, "rev-parse", "HEAD")[1],
                "ignored": [
                    item[3:].rstrip("/")
                    for item in self.git(worktree, "status", "--porcelain=v1", "--ignored", "-z")[
                        1
                    ].split("\0")
                    if item.startswith("!! ")
                ],
            }
        return snapshots

    def _validate_source(self, worktree):
        from corinthos.projects import read_project, validate_source

        validate_source(worktree, read_project(self.store.root)["catalog_home"])

    def _validate_repository(self):
        current = EngineStore(self.store.root)
        if (
            current.project_id != self.store.project_id
            or current.source_root.resolve() != self.store.source_root.resolve()
        ):
            raise ValueError("Repository registration changed; prepare a new bound run.")

    def commit_groups(self, snapshots):
        self._validate_repository()
        for identity, snapshot in snapshots.items():
            group = self.store.get("group", identity)
            worktree = Path(group["worktree"])
            self._validate_source(worktree)
            if _common(worktree) != _common(self.store.source_root):
                raise ValueError("The group repository changed during execution.")
            if self.git(worktree, "symbolic-ref", "--short", "HEAD")[1] != snapshot["branch"]:
                raise ValueError("The group working branch changed during execution.")
            if self.git(
                worktree, "merge-base", "--is-ancestor", snapshot["head"], "HEAD", check=False
            )[0]:
                raise ValueError(
                    "The group rewrote its starting history; review the retained work explicitly."
                )
            changed = self.git(worktree, "diff", "--name-only", "-z", snapshot["head"])[1].split(
                "\0"
            )
            changed += self.git(worktree, "ls-files", "--others", "--exclude-standard", "-z")[
                1
            ].split("\0")
            if any(
                name == ignored or name.startswith(ignored + "/")
                for name in changed
                for ignored in snapshot.get("ignored", [])
            ):
                raise ValueError(
                    "The run exposed pre-existing ignored files; review them before any automatic commit."
                )
            if self.git(worktree, "status", "--porcelain")[1]:
                self.git(worktree, "add", "--all")
                self.git(
                    worktree,
                    "-c",
                    "user.name=Corinthos",
                    "-c",
                    "user.email=corinthos@localhost",
                    "commit",
                    "-m",
                    "Implement " + group["title"][:180],
                )

    def _base(self, remote, base, publish):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,200}", remote + "/" + base) or ".." in (
            remote + "/" + base
        ):
            raise ValueError("Use ordinary Git remote and base branch names.")
        exists = self.git(self.store.source_root, "remote", "get-url", remote, check=False)[0] == 0
        if not exists:
            if publish:
                raise ValueError("Configure a Git remote before publishing group pull requests.")
            return self.git(self.store.source_root, "rev-parse", "refs/heads/" + base)[1]
        self.git(self.store.source_root, "fetch", "--no-tags", remote, "refs/heads/" + base)
        return self.git(self.store.source_root, "rev-parse", "FETCH_HEAD")[1]

    def _remote_head(self, remote, base):
        _, output = self.git(
            self.store.source_root, "ls-remote", "--heads", remote, "refs/heads/" + base
        )
        rows = [line.split() for line in output.splitlines() if line.strip()]
        if len(rows) != 1 or not re.fullmatch(r"[a-f0-9]{40,64}", rows[0][0]):
            raise ValueError("Cannot establish the current remote base revision.")
        return rows[0][0]

    def _history(self, group):
        history = []
        for task in self.store.list("task", group_id=group["id"]):
            if task["status"] != "accepted":
                raise ValueError("Every group task must be accepted before integration.")
            history.append(
                {
                    **task,
                    "attempts": [
                        {**attempt, "reports": self.store.reports(attempt["id"])}
                        for attempt in self.store.attempts(task["id"])
                    ],
                }
            )
            self.store.export_task(task["id"])
        if not history:
            raise ValueError("Plan and execute the group's tasks before integration.")
        if len(json.dumps(history)) > 1_000_000:
            raise ValueError(
                "Complete group history exceeds the worker limit; retain it for explicit review."
            )
        return history

    def _persist(self, record):
        with self.store.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO engine_integrations VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    record["id"],
                    self.run_id,
                    record["group_id"],
                    record["worktree"],
                    record.get("head"),
                    record.get("base"),
                    record.get("candidate"),
                    record["status"],
                    record.get("pr_url"),
                    json.dumps(record.get("evidence", {})),
                    record.get("error"),
                    record["created_at"],
                ),
            )

    def _pr(self, record, group, remote, base):
        if self.publisher is None and not shutil.which("gh"):
            raise ValueError(
                "Install and authenticate GitHub CLI (gh) to publish pull requests; candidate data was retained."
            )
        worktree = Path(group["worktree"])
        _, branch = self.git(worktree, "symbolic-ref", "--short", "HEAD")
        self.git(worktree, "push", remote, record["head"] + ":refs/heads/" + branch)
        if self.publisher:
            url = self.publisher(record, group)
        else:
            command = ["gh", "pr", "view", branch, "--json", "url,headRefOid,baseRefName"]
            code, output = _command(
                command,
                worktree,
                cancelled=self._cancelled,
                timeout=self.timeout,
                owner_fd=self.owner_fd,
                check=False,
            )
            if code:
                body = self.store.root / "agents/integration" / (record["id"] + "-pr.md")
                body.parent.mkdir(parents=True, exist_ok=True)
                body.write_text(
                    "Implementation group: "
                    + group["title"]
                    + "\n\nTask attempts and validation evidence are retained by Corinthos.\n",
                    encoding="utf-8",
                )
                _command(
                    [
                        "gh",
                        "pr",
                        "create",
                        "--base",
                        base,
                        "--head",
                        branch,
                        "--title",
                        group["title"][:200],
                        "--body-file",
                        str(body),
                    ],
                    worktree,
                    cancelled=self._cancelled,
                    timeout=self.timeout,
                    owner_fd=self.owner_fd,
                )
                _, output = _command(
                    command,
                    worktree,
                    cancelled=self._cancelled,
                    timeout=self.timeout,
                    owner_fd=self.owner_fd,
                )
            value = json.loads(output)
            if value.get("headRefOid") != record["head"] or value.get("baseRefName") != base:
                raise ValueError("The pull request head or base differs from the validated group.")
            url = value["url"]
        parsed = urlparse(url) if isinstance(url, str) else None
        if (
            parsed is None
            or parsed.scheme != "https"
            or not parsed.netloc
            or "/pull/" not in parsed.path
        ):
            raise ValueError("The publisher did not return a verified pull request URL.")
        return url

    def _review(self, record, group, command, provider_name, reviewer):
        evidence = {key: value for key, value in record.items() if key != "evidence"}
        evidence.update(record["evidence"])
        if reviewer is not None:
            return validate_response(reviewer(evidence))
        if not command:
            raise ValueError("Configure a provider for codemaster's integration assessment.")
        from corinthos.engine.workflow import CoreEngine

        with CoreEngine(self.store.root) as engine:
            engine._provider_name = provider_name
            engine._external_cancelled = self._cancelled
            engine._owner_fd = self.owner_fd
            context = replace(
                ExecutionContext(**json.loads(self.store.run(self.run_id)["context"])),
                worktree=record["worktree"],
                group_id=group["id"],
            )
            request = engine.context(
                "codemaster", group_id=group["id"], context=context, candidate=record["id"]
            )
            request["integration"] = evidence
            with self.store.connect() as db:
                db.execute(
                    "UPDATE engine_requests SET payload=? WHERE id=?",
                    (json.dumps(request), request["request_id"]),
                )
            return engine._dispatch(
                request, context, provider_for(command, name=provider_name, timeout=self.timeout)
            )

    def integrate(
        self,
        group_ids,
        *,
        run_id=None,
        command=None,
        provider_name="command",
        publish=True,
        remote="origin",
        base="main",
        reviewer=None,
        on_started=None,
        _ownership=None,
    ):
        if command is not None and reviewer is None:
            command = provider_for(command, name=provider_name, timeout=self.timeout)
        if not group_ids or len(group_ids) != len(set(group_ids)):
            raise ValueError("Select distinct groups for serial integration.")
        context = None
        if run_id is None:
            context = ExecutionContext(self.store.project_id, new_id(), str(self.store.source_root))
            run_id = context.run_id
        self.run_id = run_id
        records = []
        with (
            nullcontext(_ownership)
            if _ownership is not None
            else file_lock(self.store.base / "run.lock", blocking=False)
        ) as ownership:
            if context is not None:
                self.store.new_run(context)
            self.owner_fd = ownership.fileno()
            try:
                self.preflight(group_ids, base)
                with self.store.connect() as db:
                    db.execute(
                        "UPDATE engine_runs SET status='running',finished_at=NULL WHERE id=?",
                        (run_id,),
                    )
                if on_started:
                    on_started(run_id)
                for identity in group_ids:
                    group = self.store.get("group", identity)
                    record = {
                        "id": new_id(),
                        "group_id": identity,
                        "worktree": "",
                        "status": "validating",
                        "created_at": now(),
                        "evidence": {},
                    }
                    records.append(record)
                    try:
                        self._integrate_one(
                            record, group, command, provider_name, publish, remote, base, reviewer
                        )
                    except CancelledError:
                        record["status"] = "cancelled"
                        self._persist(record)
                        raise
                    except (ValueError, OSError, RuntimeError, TimeoutError) as error:
                        record.update(status="blocked", error=str(error)[:4000])
                        self._persist(record)
                status = (
                    ("success" if publish else "validated")
                    if all(
                        record["status"] in {"integrated", "validated", "already-integrated"}
                        for record in records
                    )
                    else "blocked"
                )
            except BaseException as error:
                self.store.finish_run(
                    run_id, "cancelled" if isinstance(error, CancelledError) else "failed"
                )
                raise
            finally:
                self.owner_fd = None
        self.store.finish_run(run_id, "success" if status == "validated" else status)
        return {"run_id": run_id, "status": status, "groups": records}

    def _integrate_one(
        self, record, group, command, provider_name, publish, remote, base, reviewer
    ):
        self._validate_repository()
        source = self.store.source_root
        worktree = Path(group["worktree"])
        self._validate_source(worktree)
        if worktree.resolve() == source.resolve() or _common(worktree) != _common(source):
            raise ValueError("Integration requires a dedicated group worktree of this repository.")
        if self.git(worktree, "status", "--porcelain")[1]:
            raise ValueError(
                "Commit the group's reviewed changes before integration; worktree is not clean."
            )
        record["head"] = self.git(worktree, "rev-parse", "HEAD")[1]
        record["base"] = self._base(remote, base, publish)
        record["evidence"]["history"] = self._history(group)
        if (
            self.git(
                source, "merge-base", "--is-ancestor", record["head"], record["base"], check=False
            )[0]
            == 0
        ):
            record["status"] = "already-integrated"
            self.store.update("group", group["id"], status="integrated")
            self._persist(record)
            return
        record["evidence"]["group_validation"] = run_checks(
            self.store.root,
            worktree=worktree,
            cancelled=self._cancelled,
            timeout=self.timeout,
            owner_fd=self.owner_fd,
        )
        if record["evidence"]["group_validation"]["status"] != "success":
            raise ValueError(
                record["evidence"]["group_validation"].get("reason", "Group validation failed.")
            )
        if (
            self.git(worktree, "rev-parse", "HEAD")[1] != record["head"]
            or self.git(worktree, "status", "--porcelain")[1]
        ):
            raise ValueError("Group head or source changed during validation.")
        if publish:
            record["pr_url"] = self._pr(record, group, remote, base)
        candidate = self.store.root / "agents/integration" / record["id"]
        candidate.parent.mkdir(parents=True, exist_ok=True)
        plain_path(candidate)
        self.git(source, "worktree", "add", "--detach", str(candidate), record["base"])
        record["worktree"] = str(candidate)
        self._persist(record)
        self.git(
            candidate,
            "-c",
            "user.name=Corinthos",
            "-c",
            "user.email=corinthos@localhost",
            "merge",
            "--no-ff",
            "--no-edit",
            record["head"],
        )
        record["candidate"] = self.git(candidate, "rev-parse", "HEAD")[1]
        record["evidence"]["candidate_validation"] = run_checks(
            self.store.root,
            worktree=candidate,
            cancelled=self._cancelled,
            timeout=self.timeout,
            owner_fd=self.owner_fd,
        )
        if record["evidence"]["candidate_validation"]["status"] != "success":
            raise ValueError(
                record["evidence"]["candidate_validation"].get(
                    "reason", "Merged candidate validation failed."
                )
            )
        self._persist(record)
        response = self._review(record, group, command, provider_name, reviewer)
        record["evidence"]["assessment"] = response
        if response["status"] != "success":
            raise ValueError(response["report"] or "Codemaster assessment requires changes.")
        if (
            self.git(worktree, "rev-parse", "HEAD")[1] != record["head"]
            or self.git(worktree, "status", "--porcelain")[1]
        ):
            raise ValueError("Group head changed after validation; prepare a new candidate.")
        if (
            self.git(candidate, "rev-parse", "HEAD")[1] != record["candidate"]
            or self.git(candidate, "status", "--porcelain")[1]
        ):
            raise ValueError("Integration candidate changed after validation.")
        if publish:
            if self._remote_head(remote, base) != record["base"]:
                raise ValueError(
                    "Remote base changed after validation; revalidate against current main."
                )
            # A concurrent remote advance is also rejected by this ordinary non-force push.
            self.git(source, "push", remote, record["candidate"] + ":refs/heads/" + base)
            record["status"] = "integrated"
            self.store.update("group", group["id"], status="integrated")
        else:
            record["status"] = "validated"
        self._persist(record)


def run_pipeline(
    root,
    group_ids,
    command,
    *,
    provider_name="command",
    cancelled=lambda: False,
    on_started=None,
    publish=True,
    remote="origin",
    base="main",
    max_attempts=3,
    timeout=3600,
):
    from corinthos.engine.workflow import CoreEngine

    command = provider_for(command, name=provider_name, timeout=timeout)
    queue = IntegrationQueue(root, cancelled=cancelled, timeout=timeout)
    with file_lock(queue.store.base / "run.lock", blocking=False) as ownership:
        snapshots = queue.preflight(group_ids, base)
        with CoreEngine(root) as engine:
            result = engine.run_groups(
                group_ids,
                command,
                max_attempts,
                timeout,
                provider_name=provider_name,
                cancelled=cancelled,
                on_started=on_started,
                _ownership=ownership,
            )
        if result["status"] != "success":
            return result
        queue.run_id = result["run_id"]
        try:
            queue.owner_fd = ownership.fileno()
            with queue.store.connect() as db:
                db.execute(
                    "UPDATE engine_runs SET status='running',finished_at=NULL WHERE id=?",
                    (queue.run_id,),
                )
            queue.commit_groups(snapshots)
            return queue.integrate(
                group_ids,
                run_id=result["run_id"],
                command=command,
                provider_name=provider_name,
                publish=publish,
                remote=remote,
                base=base,
                on_started=on_started,
                _ownership=ownership,
            )
        except BaseException as error:
            queue.store.finish_run(
                queue.run_id, "cancelled" if isinstance(error, CancelledError) else "failed"
            )
            raise
        finally:
            queue.owner_fd = None
