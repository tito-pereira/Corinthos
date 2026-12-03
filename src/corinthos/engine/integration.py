# SPDX-License-Identifier: MPL-2.0
"""Validate isolated group candidates and integrate them serially without force pushes."""

import json
import re
import subprocess
import tempfile
import time
from concurrent.futures import CancelledError
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlencode, urlparse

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
        from corinthos.repositories import repository_snapshot

        self.policy = repository_snapshot(self.store.root)
        self.origin = (
            _git(self.store.source_root, "remote", "get-url", "origin", check=False)[1]
            if self.policy["mode"] != "no_repo"
            else None
        )
        self.account_binding = None
        self.admission = None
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
        cohort_base = self.git(self.store.source_root, "rev-parse", "HEAD")[1]
        branches, snapshots = set(), {}
        for identity in group_ids:
            group = self.store.get("group", identity)
            if group["status"] == "archived":
                raise ValueError("An archived group cannot be executed or integrated again.")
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
                "cohort_base": cohort_base,
                "ignored": [
                    item[3:].rstrip("/")
                    for item in self.git(worktree, "status", "--porcelain=v1", "--ignored", "-z")[
                        1
                    ].split("\0")
                    if item.startswith("!! ")
                ],
            }
        heads = [snapshot["head"] for snapshot in snapshots.values()]
        for index, head in enumerate(heads):
            for other in heads[index + 1 :]:
                shared = self.git(self.store.source_root, "merge-base", head, other)[1]
                if self.git(
                    self.store.source_root,
                    "merge-base",
                    "--is-ancestor",
                    shared,
                    cohort_base,
                    check=False,
                )[0]:
                    raise ValueError(
                        "Parallel groups share unintegrated work; isolate their starting base."
                    )
        if self.admission is None:
            self.admission = snapshots
        return snapshots

    def _validate_source(self, worktree):
        from corinthos.projects import read_project, validate_source

        validate_source(worktree, read_project(self.store.root)["catalog_home"])

    def _validate_repository(self):
        from corinthos.engine.workflow import require_active
        from corinthos.repositories import repository_snapshot

        require_active(self.store)
        current = EngineStore(self.store.root)
        if (
            current.project_id != self.store.project_id
            or current.source_root.resolve() != self.store.source_root.resolve()
        ):
            raise ValueError("Repository registration changed; prepare a new bound run.")
        policy = repository_snapshot(self.store.root)
        if any(policy[key] != self.policy[key] for key in ("mode", "generation", "base_branch")):
            raise ValueError("Repository policy changed; prepare a new bound run.")
        if (
            self.origin is not None
            and self.git(self.store.source_root, "remote", "get-url", "origin", check=False)[1]
            != self.origin
        ):
            raise ValueError("Repository origin changed; prepare a new bound run.")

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
        if self.policy["mode"] == "no_repo":
            return self.git(self.store.source_root, "rev-parse", "refs/heads/" + base)[1]
        if publish and (remote != "origin" or base != self.policy["base_branch"]):
            raise ValueError("Publication must use the bound origin and base branch.")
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
                "INSERT INTO engine_integrations "
                "(id,run_id,group_id,worktree,head,base,candidate,status,pr_url,evidence,error,created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                "run_id=excluded.run_id,group_id=excluded.group_id,worktree=excluded.worktree,"
                "head=excluded.head,base=excluded.base,candidate=excluded.candidate,"
                "status=excluded.status,pr_url=excluded.pr_url,evidence=excluded.evidence,"
                "error=excluded.error,created_at=excluded.created_at",
                (
                    record["id"],
                    record.get("run_id") or self.run_id,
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

    def _gh(self, *arguments, check=True):
        from corinthos.repositories import github_command

        if arguments and arguments[0] == "api":
            arguments = ("api", "--hostname", "github.com", *arguments[1:])
        try:
            return _command(
                github_command(*arguments),
                self.store.source_root,
                cancelled=self._cancelled,
                timeout=self.timeout,
                owner_fd=self.owner_fd,
                check=check,
            )
        except FileNotFoundError as error:
            raise ValueError(
                "Install and authenticate GitHub CLI to publish pull requests."
            ) from error

    @staticmethod
    def _account(policy):
        github = policy["github"]
        return {
            key: github.get(key)
            for key in ("account_id", "account_login", "repository_id", "full_name")
        }

    def _verified_policy(self, *, merge=False, read_only=False):
        from corinthos.repositories import verify_github

        self._validate_repository()
        policy = verify_github(self.store.root, cancelled=self._cancelled, locked=True)
        github = policy["github"]
        if (
            policy["mode"] != self.policy["mode"]
            or policy["generation"] != self.policy["generation"]
            or not github.get("connected")
            or (not read_only and not github.get("can_merge" if merge else "can_open_pr"))
        ):
            raise ValueError(
                "GitHub CLI connection and current repository permissions could not be verified."
            )
        identity = self._account(policy)
        if not all(identity.values()) or not re.fullmatch(
            r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", str(identity["full_name"])
        ):
            raise ValueError("GitHub account and repository identity are incomplete.")
        previous = self.account_binding
        if previous is None and self.policy["github"].get("connected"):
            previous = self._account(self.policy)
        if previous is not None and identity != previous:
            raise ValueError("GitHub account or repository changed; prepare a new bound run.")
        self.account_binding = identity
        return policy

    def _publication_target(self, policy):
        github = policy["github"]
        if github.get("can_push"):
            return github["full_name"], None
        # A readable public upstream may permit a PR through the verified user's fork.
        full_name = github["account_login"] + "/" + github["full_name"].split("/", 1)[1]
        code, output = self._gh("api", "repos/" + full_name, check=False)
        if code:
            self._gh("api", "--method", "POST", "repos/" + github["full_name"] + "/forks")
            _, output = self._gh("api", "repos/" + full_name)
        fork = json.loads(output)
        if (
            not isinstance(fork, dict)
            or str(fork.get("parent", {}).get("id")) != str(github["repository_id"])
            or str(fork.get("owner", {}).get("id")) != str(github["account_id"])
            or not fork.get("permissions", {}).get("push")
            or fork.get("full_name", "").lower() != full_name.lower()
        ):
            raise ValueError("A writable fork owned by the verified account is unavailable.")
        return fork["full_name"], github["account_login"]

    def _pr(self, record, group, remote, base, policy):
        worktree = Path(group["worktree"])
        _, branch = self.git(worktree, "symbolic-ref", "--short", "HEAD")
        if self.publisher:
            self.git(worktree, "push", remote, record["head"] + ":refs/heads/" + branch)
            url = self.publisher(record, group)
        else:
            from corinthos.repositories import github_command

            destination, owner = self._publication_target(policy)
            executable = github_command()[0].replace("\\", "/").replace("'", "'\\''")
            # Clear ambient Git credential helpers; publishing uses the account just checked by gh.
            self.git(
                worktree,
                "-c",
                "credential.helper=",
                "-c",
                "credential.helper=!'" + executable + "' auth git-credential",
                "push",
                "https://github.com/" + destination + ".git",
                record["head"] + ":refs/heads/" + branch,
            )
            self._verified_policy()
            head = (owner + ":" if owner else "") + branch
            endpoint = (
                "repos/"
                + policy["github"]["full_name"]
                + "/pulls?"
                + urlencode(
                    {
                        "head": destination.split("/", 1)[0] + ":" + branch,
                        "base": base,
                        "state": "open",
                        "per_page": 100,
                    }
                )
            )
            _, output = self._gh("api", endpoint)
            values = json.loads(output)
            if not isinstance(values, list):
                raise ValueError("GitHub did not return a pull request list.")
            if not values:
                body = self.store.root / "agents/integration" / (record["id"] + "-pr.md")
                body.parent.mkdir(parents=True, exist_ok=True)
                body.write_text(
                    "Implementation group: "
                    + group["title"]
                    + "\n\nLocal candidate checks and codemaster assessment passed. "
                    + "Hosted GitHub checks remain separate.\n",
                    encoding="utf-8",
                )
                self._gh(
                    "pr",
                    "create",
                    "--repo",
                    "github.com/" + policy["github"]["full_name"],
                    "--base",
                    base,
                    "--head",
                    head,
                    "--title",
                    group["title"][:200],
                    "--body-file",
                    str(body),
                )
                _, output = self._gh("api", endpoint)
                values = json.loads(output)
            if not isinstance(values, list) or len(values) != 1:
                raise ValueError("The published group pull request could not be uniquely verified.")
            value = values[0]
            if not isinstance(value, dict):
                raise ValueError("GitHub returned an invalid pull request record.")
            proposed, target = value.get("head", {}), value.get("base", {})
            if (
                proposed.get("sha") != record["head"]
                or proposed.get("ref") != branch
                or proposed.get("repo", {}).get("full_name", "").lower() != destination.lower()
                or target.get("ref") != base
                or target.get("repo", {}).get("full_name", "").lower()
                != policy["github"]["full_name"].lower()
            ):
                raise ValueError("The pull request head or base differs from the validated group.")
            url = value["html_url"]
        parsed = urlparse(url) if isinstance(url, str) else None
        if (
            parsed is None
            or parsed.scheme != "https"
            or parsed.netloc != "github.com"
            or not re.fullmatch(
                "/" + re.escape(policy["github"]["full_name"]) + r"/pull/[0-9]+",
                parsed.path,
                flags=re.IGNORECASE,
            )
            or parsed.query
            or parsed.fragment
            or parsed.username
            or parsed.password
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
        from corinthos.engine.workflow import require_active

        require_active(self.store)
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
                        "run_id": run_id,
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
                status = self._completion_status(records, publish=publish)
            except BaseException as error:
                self.store.finish_run(
                    run_id, "cancelled" if isinstance(error, CancelledError) else "failed"
                )
                raise
            finally:
                self.owner_fd = None
        self.store.finish_run(run_id, "blocked" if status == "blocked" else "success")
        return {"run_id": run_id, "status": status, "groups": records}

    @staticmethod
    def _completion_status(records, *, publish=True):
        statuses = {record["status"] for record in records}
        if statuses - {
            "validated",
            "already-integrated",
            "integrated_local",
            "merged_remotely",
            "pr_pending",
            "awaiting_authorization",
            "awaiting_github_merge",
        }:
            return "blocked"
        for pending in ("awaiting_authorization", "awaiting_github_merge", "pr_pending"):
            if pending in statuses:
                return pending
        return "success" if publish else "validated"

    def candidate_page(self, cursor=0):
        """Page by exclusive SQLite rowid so new records cannot shift older results."""
        if type(cursor) is not int or not 0 <= cursor <= 2**63 - 1:
            raise ValueError("Supply a nonnegative integration cursor.")
        with self.store.connect() as db:
            rows = db.execute(
                "SELECT rowid AS ordinal,* FROM engine_integrations "
                "WHERE (?=0 OR rowid<?) ORDER BY rowid DESC LIMIT 26",
                (cursor, cursor),
            ).fetchall()
            total = db.execute("SELECT COUNT(*) FROM engine_integrations").fetchone()[0]
        result, ordinals = [], []
        for row in rows:
            record = dict(row)
            ordinals.append(record.pop("ordinal"))
            record["evidence"] = json.loads(record["evidence"])
            result.append(self.summary(record))
        return result, ordinals, total

    @staticmethod
    def summary(record):
        value = {key: item for key, item in record.items() if key not in {"evidence", "worktree"}}
        evidence = record.get("evidence", {})
        value["archived"] = bool(evidence.get("archived"))
        title = evidence.get("title", "")
        value["title"] = title[:512]
        value["title_truncated"] = len(title) > 512
        if value.get("error"):
            value["error"] = value["error"][:4000]
        value["checks"] = {
            key: evidence.get(key, {}).get("status")
            for key in ("group_validation", "candidate_validation", "assessment")
        }
        return value

    def _load(self, identity):
        with self.store.connect() as db:
            row = db.execute("SELECT * FROM engine_integrations WHERE id=?", (identity,)).fetchone()
        if row is None:
            raise ValueError("Unknown integration candidate for this project.")
        record = dict(row)
        record["evidence"] = json.loads(record["evidence"])
        return record

    def _merge_pr(self, record, policy):
        repository = "github.com/" + policy["github"]["full_name"]
        _, output = self._gh(
            "pr",
            "view",
            record["pr_url"],
            "--repo",
            repository,
            "--json",
            "state,headRefOid,baseRefName",
        )
        value = json.loads(output)
        if (
            not isinstance(value, dict)
            or value.get("state") != "OPEN"
            or value.get("headRefOid") != record["head"]
            or value.get("baseRefName") != policy["base_branch"]
            or self._remote_head(record["evidence"]["remote"], policy["base_branch"])
            != record["base"]
        ):
            raise ValueError("Pull request head or base changed; revalidate before authorizing.")
        # GitHub enforces its own reviews/checks/rules. No administrative bypass is requested.
        # Its API can match the head, but cannot atomically compare the base SHA as well.
        record["status"] = "merge_requested"
        self._persist(record)
        self._gh(
            "pr",
            "merge",
            record["pr_url"],
            "--repo",
            repository,
            "--merge",
            "--match-head-commit",
            record["head"],
        )
        merged = self._read_merge_revision(record, policy)
        if merged is None:
            record["status"] = "awaiting_github_merge"
        return merged

    def _read_merge_revision(self, record, policy):
        parsed = urlparse(record["pr_url"])
        if (
            parsed.scheme != "https"
            or parsed.netloc != "github.com"
            or parsed.query
            or parsed.fragment
            or not re.fullmatch(
                "/" + re.escape(policy["github"]["full_name"]) + r"/pull/[1-9][0-9]*",
                parsed.path,
                re.IGNORECASE,
            )
        ):
            raise ValueError("The saved pull request does not match the bound repository.")
        _, output = self._gh(
            "pr",
            "view",
            record["pr_url"],
            "--repo",
            "github.com/" + policy["github"]["full_name"],
            "--json",
            "state,mergeCommit,headRefOid,baseRefName",
        )
        value = json.loads(output)
        if (
            not isinstance(value, dict)
            or value.get("headRefOid") != record["head"]
            or value.get("baseRefName") != policy["base_branch"]
            or value.get("state") not in {"OPEN", "CLOSED", "MERGED"}
        ):
            raise ValueError("The pull request identity or merge outcome could not be verified.")
        record["evidence"]["last_github_observation"] = {
            "at": now(),
            "state": value["state"],
            "head": value["headRefOid"],
            "base": value["baseRefName"],
        }
        record["evidence"]["github_merge_boundary"] = (
            "GitHub checks and rules apply. Head is matched atomically; base freshness is checked "
            "before merge and the resulting tree verified afterwards, not an atomic base compare."
        )
        if value.get("state") != "MERGED":
            if value["state"] == "CLOSED":
                record["status"] = "blocked"
                raise ValueError("GitHub reports that the pull request closed without merging.")
            return None
        merged = (value.get("mergeCommit") or {}).get("oid")
        if not isinstance(merged, str) or not re.fullmatch(r"[a-f0-9]{40,64}", merged):
            raise ValueError("GitHub reported a merge without a verifiable merge revision.")
        record["evidence"]["remote_merge"] = merged
        self._persist(record)
        return merged

    def _verify_remote_merge(self, record, merged):
        record["evidence"]["remote_merge"] = merged
        self._persist(record)
        self.git(self.store.source_root, "fetch", "--no-tags", "origin", merged)
        expected = self.git(self.store.source_root, "rev-parse", record["candidate"] + "^{tree}")[1]
        observed = self.git(self.store.source_root, "rev-parse", merged + "^{tree}")[1]
        if (
            observed != expected
            or self.git(
                self.store.source_root,
                "merge-base",
                "--is-ancestor",
                record["head"],
                merged,
                check=False,
            )[0]
        ):
            record["status"] = "merged_unverified"
            raise ValueError(
                "GitHub merged, but the result differs from the tested tree; review required."
            )
        record.update(status="merged_remotely", error=None)
        # A delayed remote result verifies this candidate, not any newer group work.
        current = False
        try:
            group = self.store.get("group", record["group_id"])
            self._validate_source(Path(group["worktree"]))
            current = (
                _common(group["worktree"]) == _common(self.store.source_root)
                and self.git(group["worktree"], "rev-parse", "HEAD")[1] == record["head"]
                and not self.git(group["worktree"], "status", "--porcelain")[1]
                and self._history(group) == record["evidence"]["history"]
            )
        except (ValueError, KeyError, OSError, RuntimeError, TimeoutError):
            pass
        record["evidence"]["group_completion_current"] = current
        if current:
            self.store.update("group", record["group_id"], status="integrated")

    def reconcile(self, candidate_ids=None):
        """Verify already requested merges without sending a new merge request."""
        self._validate_repository()
        if self.policy["mode"] != "repo_owner":
            raise ValueError("Only Repo Owner projects have remote merge outcomes to reconcile.")
        pending = {
            "merge_requested",
            "merge_outcome_unknown",
            "awaiting_github_merge",
            "merged_unverified",
        }
        records = []
        with file_lock(self.store.base / "run.lock", blocking=False) as ownership:
            self.owner_fd = ownership.fileno()
            try:
                if candidate_ids is None:
                    with self.store.connect() as db:
                        candidate_ids = [
                            row[0]
                            for row in db.execute(
                                "SELECT id FROM engine_integrations "
                                "WHERE status IN (?,?,?,?) "
                                "AND COALESCE(json_extract(evidence,'$.archived'),0)=0 "
                                "ORDER BY COALESCE(json_extract(evidence,'$.last_reconciled_at'),''),rowid LIMIT 100",
                                tuple(sorted(pending)),
                            )
                        ]
                elif (
                    not candidate_ids
                    or len(candidate_ids) != len(set(candidate_ids))
                    or len(candidate_ids) > 100
                ):
                    raise ValueError("Select distinct integration candidates to reconcile.")
                for identity in candidate_ids:
                    if self._cancelled():
                        raise CancelledError("Merge outcome reconciliation cancelled.")
                    record = self._load(identity)
                    if record["evidence"].get("archived"):
                        raise ValueError("Archived integration candidates cannot be reconciled.")
                    if record["status"] == "merged_remotely":
                        records.append(record)
                        continue
                    if record["status"] not in pending:
                        raise ValueError("Candidate has no pending or uncertain merge outcome.")
                    previous = record["status"]
                    records.append(record)
                    try:
                        policy = self._verified_policy(read_only=True)
                        if any(
                            value != policy[key]
                            for key, value in record["evidence"]["policy"].items()
                        ) or record["evidence"]["account"] != self._account(policy):
                            raise ValueError(
                                "GitHub account or repository policy changed; outcome was retained."
                            )
                        merged = self._read_merge_revision(record, policy)
                        if merged:
                            self._verify_remote_merge(record, merged)
                        elif previous == "merge_requested":
                            record.update(
                                status="merge_outcome_unknown",
                                error="GitHub has not reported a completed merge; no new request was sent.",
                            )
                        else:
                            record["error"] = (
                                None
                                if previous == "awaiting_github_merge"
                                else "GitHub has not verified the retained merge outcome."
                            )
                    except CancelledError:
                        raise
                    except (ValueError, KeyError, OSError, RuntimeError, TimeoutError) as error:
                        record.update(
                            status="merged_unverified"
                            if record["evidence"].get("remote_merge")
                            else "blocked"
                            if record["status"] == "blocked"
                            else "merge_outcome_unknown"
                            if previous == "merge_requested"
                            else previous,
                            error=str(error)[:4000],
                        )
                    record["evidence"]["last_reconciled_at"] = now()
                    self._persist(record)
            finally:
                self.owner_fd = None
        return {
            "status": "blocked"
            if any(record.get("error") for record in records)
            else self._completion_status(records),
            "groups": records,
        }

    def authorize(self, candidate_ids):
        """An explicit user action authorizes only the selected, still-exact owner candidates."""
        self._validate_repository()
        if self.policy["mode"] != "repo_owner":
            raise ValueError("Only Repo Owner projects permit main integration authorization.")
        if (
            not candidate_ids
            or len(candidate_ids) != len(set(candidate_ids))
            or len(candidate_ids) > 100
        ):
            raise ValueError("Select distinct integration candidates to authorize.")
        records = []
        with file_lock(self.store.base / "run.lock", blocking=False) as ownership:
            self.owner_fd = ownership.fileno()
            try:
                for identity in candidate_ids:
                    record = self._load(identity)
                    if record["evidence"].get("archived"):
                        raise ValueError("Archived integration candidates cannot be authorized.")
                    if record["status"] != "awaiting_authorization":
                        raise ValueError("Candidate is not awaiting user authorization.")
                    records.append(record)
                    try:
                        policy = self._verified_policy(merge=True)
                        binding = record["evidence"]["policy"]
                        if any(binding[key] != policy[key] for key in binding):
                            raise ValueError("Repository policy changed; prepare a new candidate.")
                        if record["evidence"]["account"] != self._account(policy):
                            raise ValueError("GitHub account changed; prepare a new candidate.")
                        group = self.store.get("group", record["group_id"])
                        if self._history(group) != record["evidence"]["history"]:
                            raise ValueError(
                                "Accepted task history changed; revalidate before authorizing."
                            )
                        for location, revision, label in (
                            (group["worktree"], record["head"], "Group head"),
                            (record["worktree"], record["candidate"], "Candidate"),
                        ):
                            self._validate_source(Path(location))
                            if (
                                _common(location) != _common(self.store.source_root)
                                or self.git(location, "rev-parse", "HEAD")[1] != revision
                                or self.git(location, "status", "--porcelain")[1]
                            ):
                                raise ValueError(label + " changed; revalidate before authorizing.")
                        if (
                            self._remote_head(record["evidence"]["remote"], policy["base_branch"])
                            != record["base"]
                        ):
                            raise ValueError("Remote base changed; revalidate before authorizing.")
                        record["evidence"]["authorization"] = {
                            "at": now(),
                            "project_id": self.store.project_id,
                            "generation": policy["generation"],
                            "account": self._account(policy),
                            "group_head": record["head"],
                            "base": record["base"],
                            "candidate": record["candidate"],
                        }
                        self._persist(record)
                        merged = self._merge_pr(record, policy)
                        if merged:
                            self._verify_remote_merge(record, merged)
                        self._persist(record)
                    except CancelledError:
                        raise
                    except (ValueError, KeyError, OSError, RuntimeError, TimeoutError) as error:
                        record.update(
                            status=(
                                "merged_unverified"
                                if record["evidence"].get("remote_merge")
                                else "merge_outcome_unknown"
                                if record["status"] == "merge_requested"
                                else "blocked"
                            ),
                            error=str(error)[:4000],
                        )
                        self._persist(record)
            finally:
                self.owner_fd = None
        return {"status": self._completion_status(records), "groups": records}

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
        record["evidence"]["policy"] = {
            key: self.policy[key] for key in ("mode", "generation", "repository", "base_branch")
        }
        record["evidence"]["remote"] = remote
        record["evidence"]["title"] = group["title"]
        admitted = self.admission[group["id"]]
        record["evidence"]["cohort"] = {
            "source_base": admitted["cohort_base"],
            "starting_head": admitted["head"],
            "group_branch": admitted["branch"],
        }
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
        candidate = self.store.root / "agents/integration" / record["id"]
        candidate.parent.mkdir(parents=True, exist_ok=True)
        plain_path(candidate)
        validation_base = record["base"]
        record["evidence"]["validation_base"] = validation_base
        self.git(source, "worktree", "add", "--detach", str(candidate), validation_base)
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
        self._validate_repository()
        if publish and self.policy["mode"] == "no_repo":
            if (
                self.git(source, "symbolic-ref", "--short", "HEAD")[1] != base
                or self.git(source, "status", "--porcelain")[1]
                or self.git(source, "rev-parse", "HEAD")[1] != record["base"]
            ):
                raise ValueError(
                    "Local main changed or is dirty; retain and revalidate the candidate."
                )
            self.git(source, "merge", "--ff-only", "--no-overwrite-ignore", record["candidate"])
            record["evidence"]["local_main_advanced"] = record["candidate"]
            self._persist(record)
            if (
                self.git(source, "rev-parse", "HEAD")[1] != record["candidate"]
                or self.git(source, "status", "--porcelain")[1]
            ):
                raise ValueError(
                    "Local main advanced, but its checkout changed concurrently; review retained files."
                )
            record["status"] = "integrated_local"
            self.store.update("group", group["id"], status="integrated")
        elif publish:
            if self._remote_head(remote, base) != record["base"]:
                raise ValueError(
                    "Remote base changed after validation; revalidate against current main."
                )
            policy = self._verified_policy()
            record["evidence"]["account"] = self._account(policy)
            record["pr_url"] = self._pr(record, group, remote, base, policy)
            if self._remote_head(remote, base) != record["base"]:
                raise ValueError(
                    "Remote base changed during publication; the PR requires revalidation."
                )
            if self.policy["mode"] == "repo_owner":
                record["status"] = "awaiting_authorization"
            else:
                record["status"] = "pr_pending"
            self.store.update("group", group["id"], status=record["status"])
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
