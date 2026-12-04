# SPDX-License-Identifier: MPL-2.0
"""Managed project catalog, external repositories and recoverable static imports."""

import hashlib
import json
import os
import sqlite3
from contextlib import ExitStack, closing, contextmanager, nullcontext
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

from corinthos.engine.execution_context import new_id
from corinthos.engine.store import EngineStore, now
from corinthos.errors import ConflictError, IntegrityError
from corinthos.filesystem import atomic_json, file_lock, plain_path, read_json
from corinthos.user_state import read_state, state_root

CONTEXT_FILES = ("PROJECT.md", "DECISIONS.md", "ARCHITECTURE.md", "CURRENT_STATE.md", "ANALYSIS.md")
ATLAS_CAPACITY = 48
_PROJECT_SCHEMA = """
CREATE TABLE IF NOT EXISTS project_files(path TEXT PRIMARY KEY, sha256 TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS project_import_jobs(
 id TEXT PRIMARY KEY, status TEXT NOT NULL, stage TEXT NOT NULL,
 started_at TEXT NOT NULL, finished_at TEXT, error TEXT, metadata TEXT);
"""
_INSTRUCTIONS = """# Project instructions

Use the registered external repository for source work. Its authoritative path is
stored in agents/state/application.sqlite3 and supplied by Corinthos. Preserve the
repository's own instructions and user-authored context. Do not modify Corinthos
engine code. Put additional runtime material under agents/.

## Model Potency

High:
Medium:
Low:
"""


def projects_list():
    recent = read_state("recent-projects.json", {"version": 1, "projects": []}).get("projects", [])
    catalog = ProjectCatalog()
    hidden = {
        row["project_id"]
        for row in catalog.list(include_trashed=True)
        if row["lifecycle"] != "active"
    }
    recent = [
        row for row in recent if isinstance(row, dict) and row.get("project_id") not in hidden
    ]
    known = {row.get("project_id") for row in recent if isinstance(row, dict)}
    rows = [
        *recent,
        *(project for project in catalog.list() if project["project_id"] not in known),
    ]
    return {"projects": rows[:64]}


def _text(value, label, limit=16_384, *, empty=True):
    if not isinstance(value, str) or len(value) > limit or (not empty and not value.strip()):
        raise ValueError(f"Supply a bounded {label}.")
    return value


def validate_source(path, home=None):
    """Keep registered source/worker paths outside protected application binaries."""
    plain_path(path)
    path = Path(os.path.abspath(path))
    roots = [Path(os.path.abspath(home)) / "engine"] if home is not None else []
    if os.environ.get("LOCALAPPDATA"):
        roots.append(Path(os.environ["LOCALAPPDATA"]) / "Programs/Corinthos")
    if os.environ.get("ProgramFiles"):
        roots.append(Path(os.environ["ProgramFiles"]) / "Corinthos")
    for protected in roots:
        protected = Path(os.path.abspath(protected))
        installed = (protected / "installation.json").is_file() or (
            protected / "engine/installation.json"
        ).is_file()
        if (
            path == protected
            or protected in path.parents
            or (installed and path in protected.parents)
        ):
            raise ValueError("The protected Corinthos engine cannot be a project source/worktree.")
    return path


def _id(value):
    try:
        text = str(value)
        UUID(text)
        return text
    except (ValueError, AttributeError, TypeError) as error:
        raise ValueError("Select a valid project identity.") from error


def _hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _write(path, body):
    path = Path(path)
    plain_path(path, file=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, prefix=".corinthos-", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(body.encode("utf-8") if isinstance(body, str) else body)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            plain_path(path, file=True)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def _metadata(store):
    with store.connect() as db:
        return dict(db.execute("SELECT key,value FROM engine_meta"))


def _set_metadata(store, **values):
    with store.connect() as db:
        db.executemany(
            "INSERT INTO engine_meta(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            [(key, str(value) if value is not None else "") for key, value in values.items()],
        )


def is_managed(root):
    path = Path(root).absolute() / "agents/state/project.json"
    plain_path(path, file=True)
    return path.is_file()


def read_project(root):
    root = Path(root).absolute()
    plain_path(root)
    marker = read_json(root / "agents/state/project.json")
    if not marker or marker.get("version") != 1 or marker.get("root") != str(root):
        raise ValueError("Select a registered managed Corinthos project.")
    store = EngineStore(root)
    if not store.managed or marker.get("project_id") != store.project_id:
        raise ValueError("Managed project identity disagrees with its application database.")
    metadata = _metadata(store)
    return {
        "project_id": store.project_id,
        "root": str(root),
        "name": metadata.get("name", root.name),
        "description": metadata.get("description", ""),
        "repository": metadata.get("repository") or None,
        "status": metadata.get("status", "created"),
        "import_error": metadata.get("import_error") or None,
        "import_stage": metadata.get("import_stage") or None,
        "import_job_id": metadata.get("import_job_id") or None,
        "catalog_home": marker["catalog_home"],
        "lifecycle": metadata.get("lifecycle", "active"),
        "repository_mode": store.repository_mode,
        "source_kind": store.source_kind,
    }


class ProjectCatalog:
    def __init__(self, home=None):
        chosen = home if home is not None else os.environ.get("CORINTHOS_HOME")
        self.home = validate_source(chosen if chosen else state_root())
        plain_path(self.home)
        self.database = self.home / "state/corinthos.sqlite3"
        self.directory = self.home / "projects"
        plain_path(self.database, file=True)
        self.database.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript(
                "CREATE TABLE IF NOT EXISTS projects("
                "project_id TEXT PRIMARY KEY,root TEXT NOT NULL UNIQUE,"
                "name TEXT NOT NULL,created_at TEXT NOT NULL);"
                "CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);"
                "CREATE TABLE IF NOT EXISTS atlas_slots("
                "project_id TEXT PRIMARY KEY,slot INTEGER NOT NULL UNIQUE CHECK(slot>=0 AND slot<48));"
                "CREATE TABLE IF NOT EXISTS atlas_registered_projects("
                "project_id TEXT PRIMARY KEY,root TEXT NOT NULL,name TEXT NOT NULL,"
                "workspace_format INTEGER NOT NULL);"
                "CREATE TABLE IF NOT EXISTS project_lifecycle("
                "project_id TEXT PRIMARY KEY,state TEXT NOT NULL DEFAULT 'active',"
                "trashed_at TEXT,previous_status TEXT,clues TEXT,source_updated INTEGER DEFAULT 0);"
                "CREATE TABLE IF NOT EXISTS project_operation_reservations("
                "owner TEXT PRIMARY KEY,project_id TEXT NOT NULL UNIQUE,source TEXT NOT NULL,"
                "slot INTEGER UNIQUE CHECK(slot>=0 AND slot<48),additional_source TEXT);"
            )

    @contextmanager
    def _connect(self):
        plain_path(self.database, file=True)
        db = sqlite3.connect(self.database, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def _rows(self):
        with self._connect() as db:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT p.*,COALESCE(l.state,'active') AS lifecycle FROM projects p "
                    "LEFT JOIN project_lifecycle l ON p.project_id=l.project_id ORDER BY p.rowid"
                )
            ]

    def _root(self, project_id):
        return self.directory / _id(project_id)

    def _repository(self, repository):
        path = validate_source(repository, self.home)
        plain_path(path)
        if not path.is_dir():
            raise ValueError("Select an existing repository directory.")
        if path == self.home or self.home in path.parents or path in self.home.parents:
            raise ValueError("Select an external repository outside managed Corinthos data.")
        if path == self.home / "engine" or (self.home / "engine") in path.parents:
            raise ValueError("The protected Corinthos engine cannot be a project repository.")
        return str(path)

    def get(self, project_id, include_trashed=False):
        project_id = _id(project_id)
        rows = [row for row in self._rows() if row["project_id"] == project_id]
        if not rows:
            raise ValueError("Unknown managed project identity.")
        if Path(rows[0]["root"]) != self._root(project_id):
            raise ValueError("Catalog entry is outside its owned project directory.")
        if not include_trashed and rows[0]["lifecycle"] != "active":
            raise ValueError("Project is in Trash or a lifecycle operation; restore it first.")
        try:
            project = read_project(rows[0]["root"])
        except (ValueError, OSError, sqlite3.DatabaseError):
            if not include_trashed or rows[0]["lifecycle"] == "active":
                raise
            return {
                "project_id": project_id,
                "root": rows[0]["root"],
                "name": rows[0]["name"],
                "description": "",
                "repository": None,
                "status": "unavailable",
                "import_error": "Managed project is unavailable.",
                "lifecycle": rows[0]["lifecycle"],
                "catalog_home": str(self.home),
            }
        if Path(project["catalog_home"]) != self.home:
            raise ValueError("Managed project belongs to another catalog.")
        if not include_trashed and project["lifecycle"] != "active":
            raise ValueError("Project is in Trash or a lifecycle operation; restore it first.")
        project["lifecycle"] = (
            rows[0]["lifecycle"] if rows[0]["lifecycle"] != "active" else project["lifecycle"]
        )
        return project

    def list(self, include_trashed=False):
        values = []
        for row in self._rows():
            if not include_trashed and row["lifecycle"] != "active":
                continue
            try:
                project = self.get(row["project_id"], include_trashed=True)
                if include_trashed or project["lifecycle"] == "active":
                    values.append(project)
            except (ValueError, OSError, sqlite3.DatabaseError):
                if not include_trashed and row["lifecycle"] != "active":
                    continue
                values.append(
                    {
                        "project_id": row["project_id"],
                        "root": row["root"],
                        "name": row["name"],
                        "description": "",
                        "repository": None,
                        "status": "unavailable",
                        "import_error": "Managed project is unavailable.",
                        "lifecycle": row["lifecycle"],
                    }
                )
        return values

    def _atlas_projects(self):
        projects = self.list()
        hidden = {
            row["project_id"]
            for row in self.list(include_trashed=True)
            if row["lifecycle"] != "active"
        }
        known = {project["project_id"] for project in projects}
        recent = read_state("recent-projects.json", {"version": 1, "projects": []})
        with self._connect() as db:
            for identity in known | hidden:
                db.execute("DELETE FROM atlas_registered_projects WHERE project_id=?", (identity,))
            for project in recent.get("projects", []):
                if (
                    not isinstance(project, dict)
                    or not isinstance(project.get("project_id"), str)
                    or not isinstance(project.get("root"), str)
                    or project["project_id"] in known | hidden
                ):
                    continue
                # Discarded managed imports remain outside the registered catalog.
                if Path(project["root"]).parent == self.directory:
                    continue
                db.execute(
                    "INSERT INTO atlas_registered_projects VALUES(?,?,?,?) "
                    "ON CONFLICT(project_id) DO UPDATE SET root=excluded.root,name=excluded.name,"
                    "workspace_format=excluded.workspace_format",
                    (
                        project["project_id"],
                        project["root"],
                        project.get("name") or Path(project["root"]).name,
                        project.get("workspace_format", 1),
                    ),
                )
                known.add(project["project_id"])
            projects.extend(
                {**dict(row), "description": ""}
                for row in db.execute("SELECT * FROM atlas_registered_projects ORDER BY rowid")
                if row["project_id"] not in hidden
            )
        return projects

    def _source_recovery_pending(self, project_id):
        base = self._root(project_id) / "agents/state"
        for filename, complete in (
            ("source-replacement.json", {"complete", "rolled_back"}),
            ("source-update.json", {"complete", "aborted"}),
        ):
            try:
                value = read_json(base / filename, default=...)
            except (OSError, IntegrityError):
                return True
            if value is not ... and (
                not isinstance(value, dict) or value.get("status") not in complete
            ):
                return True
        return False

    def _reconcile_reservations(self, db):
        for row in db.execute("SELECT * FROM project_operation_reservations").fetchall():
            try:
                with file_lock(
                    self.home / "state/project-operations" / f"{_id(row['owner'])}.lock",
                    blocking=False,
                ):
                    if self._source_recovery_pending(row["project_id"]):
                        # Recovery retains source ownership until a lifecycle retry owns its locks.
                        db.execute(
                            "UPDATE project_operation_reservations SET slot=NULL WHERE owner=?",
                            (row["owner"],),
                        )
                    else:
                        db.execute(
                            "DELETE FROM project_operation_reservations WHERE owner=?",
                            (row["owner"],),
                        )
                    db.execute(
                        "UPDATE project_lifecycle SET state='trashed' WHERE project_id=? AND state='restoring'",
                        (row["project_id"],),
                    )
            except ConflictError:
                continue

    @staticmethod
    def _overlapping_sources(left, right):
        left, right = Path(os.path.normcase(left)), Path(os.path.normcase(right))
        return left == right or left in right.parents or right in left.parents

    def _source_available(self, source, owner=None):
        with self._connect() as db:
            self._reconcile_reservations(db)
            for row in db.execute(
                "SELECT owner,source,additional_source FROM project_operation_reservations"
            ):
                if row["owner"] != owner and any(
                    bound and self._overlapping_sources(str(source), bound)
                    for bound in (row["source"], row["additional_source"])
                ):
                    raise ConflictError(
                        "Another project operation owns this source tree; wait for it to finish."
                    )

    @contextmanager
    def _operation(
        self,
        project_id,
        source,
        *,
        atlas_slot=None,
        reserve_slot=False,
        additional_source=None,
        recover=False,
    ):
        owner = new_id()
        source = str(validate_source(source, self.home))
        additional_source = (
            str(validate_source(additional_source, self.home))
            if additional_source is not None
            else None
        )
        with file_lock(self.home / "state/project-operations" / f"{owner}.lock", blocking=False):
            with file_lock(self.home / "state/catalog.lock"):
                with self._connect() as db:
                    self._reconcile_reservations(db)
                    previous = db.execute(
                        "SELECT owner FROM project_operation_reservations WHERE project_id=?",
                        (project_id,),
                    ).fetchone()
                previous_owner = previous["owner"] if previous else None
                if previous_owner and not recover:
                    raise ConflictError("This project already has an active project operation.")
                with ExitStack() as previous_lock:
                    if previous_owner:
                        previous_lock.enter_context(
                            file_lock(
                                self.home
                                / "state/project-operations"
                                / f"{_id(previous_owner)}.lock",
                                blocking=False,
                            )
                        )
                    self._source_available(source, previous_owner)
                    if additional_source:
                        self._source_available(additional_source, previous_owner)
                    projects = self._atlas_projects() if reserve_slot else None
                    with self._connect() as db:
                        if previous_owner:
                            db.execute(
                                "DELETE FROM project_operation_reservations WHERE owner=? AND project_id=?",
                                (previous_owner, project_id),
                            )
                        slot = None
                        if reserve_slot:
                            positions = self._sync_atlas(db, projects)
                            reserved = [
                                row[0]
                                for row in db.execute(
                                    "SELECT slot FROM project_operation_reservations WHERE slot IS NOT NULL"
                                )
                            ]
                            slot = self._new_atlas_slot(
                                positions, projects, self._atlas_slot(atlas_slot), reserved
                            )
                        db.execute(
                            "INSERT INTO project_operation_reservations VALUES(?,?,?,?,?)",
                            (owner, project_id, source, slot, additional_source),
                        )
            try:
                yield owner, slot
            finally:
                with file_lock(self.home / "state/catalog.lock"), self._connect() as db:
                    if self._source_recovery_pending(project_id):
                        db.execute(
                            "UPDATE project_operation_reservations SET slot=NULL WHERE owner=?",
                            (owner,),
                        )
                    else:
                        db.execute(
                            "DELETE FROM project_operation_reservations WHERE owner=?", (owner,)
                        )

    def _sync_atlas(self, db, projects):
        self._reconcile_reservations(db)
        known = {project["project_id"] for project in projects}
        positions = {}
        for row in db.execute("SELECT project_id,slot FROM atlas_slots"):
            if row["project_id"] in known:
                positions[row["project_id"]] = row["slot"]
            else:
                db.execute("DELETE FROM atlas_slots WHERE project_id=?", (row["project_id"],))
        reserved = {
            row[0]
            for row in db.execute(
                "SELECT slot FROM project_operation_reservations WHERE slot IS NOT NULL"
            )
        }
        free = iter(
            slot
            for slot in range(ATLAS_CAPACITY)
            if slot not in positions.values() and slot not in reserved
        )
        for project in projects:
            identity = project["project_id"]
            if identity not in positions:
                slot = next(free, None)
                if slot is not None:
                    db.execute("INSERT INTO atlas_slots VALUES(?,?)", (identity, slot))
                    positions[identity] = slot
        return positions

    def atlas(self):
        with file_lock(self.home / "state/catalog.lock"):
            projects = self._atlas_projects()
            with self._connect() as db:
                positions = self._sync_atlas(db, projects)
                reserved = sorted(
                    row[0]
                    for row in db.execute(
                        "SELECT slot FROM project_operation_reservations WHERE slot IS NOT NULL"
                    )
                )
        return {
            "projects": [
                {
                    **project,
                    "atlas_slot": positions.get(project["project_id"]),
                    "available": project.get("status") != "unavailable"
                    and Path(project["root"]).is_dir(),
                }
                for project in sorted(
                    projects,
                    key=lambda project: (
                        positions.get(project["project_id"], ATLAS_CAPACITY),
                        project["project_id"],
                    ),
                )
            ],
            "base": str(self.directory),
            "capacity": ATLAS_CAPACITY,
            "reserved_slots": reserved,
        }

    @staticmethod
    def _atlas_slot(slot):
        if slot is not None and (type(slot) is not int or not 0 <= slot < ATLAS_CAPACITY):
            raise ValueError("Select an Atlas slot from 0 to 47.")
        return slot

    def _new_atlas_slot(self, positions, projects, requested, reserved=()):
        if len(projects) + len(reserved) >= ATLAS_CAPACITY:
            raise ValueError("Atlas has reached its limit of 48 projects.")
        occupied = set(positions.values()) | set(reserved)
        limit = next(
            limit for limit in (8, 24, 48) if any(slot not in occupied for slot in range(limit))
        )
        if requested is None:
            return next(slot for slot in range(limit) if slot not in occupied)
        if requested in occupied:
            raise ValueError("This Atlas slot is already occupied.")
        if requested >= limit:
            raise ValueError("Fill the current Atlas ring before selecting the next ring.")
        return requested

    def _own(self, store, path):
        relative = str(Path(path).relative_to(store.root).as_posix())
        with store.connect() as db:
            db.execute("INSERT OR REPLACE INTO project_files VALUES(?,?)", (relative, _hash(path)))

    def _ensure(self, root, project_id, name, description):
        plain_path(root)
        root.mkdir(parents=True, exist_ok=True)
        for name_ in ("context", "testing", "agents/state", "agents/cache"):
            directory = root / name_
            plain_path(directory)
            directory.mkdir(parents=True, exist_ok=True)
        store = EngineStore.initialize(root, managed=True, project_id=project_id)
        with store.connect() as db:
            db.executescript(_PROJECT_SCHEMA)
        marker_path = store.base / "project.json"
        marker = {
            "version": 1,
            "project_id": project_id,
            "root": str(root),
            "catalog_home": str(self.home),
        }
        existing = read_json(marker_path)
        if existing is not None and existing != marker:
            raise ValueError("Existing managed marker was preserved because its identity differs.")
        if existing is None:
            atomic_json(marker_path, marker)
            self._own(store, marker_path)
        metadata = _metadata(store)
        if "name" not in metadata:
            _set_metadata(store, name=name, description=description, status="created")
        for filename in CONTEXT_FILES:
            path = root / "context" / filename
            plain_path(path, file=True)
            if not path.exists():
                title = filename.removesuffix(".md").replace("_", " ").title()
                body = f"# {title}\n"
                if filename == "PROJECT.md":
                    body = f"# {name}\n\n## User description\n\n{description}\n"
                _write(path, body)
                self._own(store, path)
        for filename in ("AGENTS.md", "CLAUDE.md"):
            path = root / filename
            plain_path(path, file=True)
            if not path.exists():
                _write(path, _INSTRUCTIONS)
                self._own(store, path)
        checkpoints = store.base / "checkpoints.sqlite3"
        plain_path(checkpoints, file=True)
        if not checkpoints.exists():
            with closing(sqlite3.connect(checkpoints)):
                pass
        return store

    def create(
        self,
        name,
        description="",
        repository=None,
        project_id=None,
        *,
        atlas_slot=None,
        repository_mode=None,
        _operation_owner=None,
    ):
        _text(name, "project name", 255, empty=False)
        _text(description, "project description")
        atlas_slot = self._atlas_slot(atlas_slot)
        repository = self._repository(repository) if repository is not None else None
        with file_lock(self.home / "state/catalog.lock"):
            if repository:
                self._source_available(repository, _operation_owner)
            existing = [
                row
                for row in self._rows()
                if (
                    row["project_id"] == str(project_id)
                    if project_id
                    else row["name"].casefold() == name.casefold()
                )
            ]
            if any(row["lifecycle"] != "active" for row in existing):
                raise ValueError(
                    "A project with this identity/name is in Trash; restore it explicitly."
                )
            if not existing and repository:
                matching = {
                    p["project_id"]
                    for p in self.list()
                    if os.path.normcase(p["repository"] or "") == os.path.normcase(repository)
                }
                existing = [row for row in self._rows() if row["project_id"] in matching]
            projects = self._atlas_projects()
            with self._connect() as db:
                positions = self._sync_atlas(db, projects)
                reserved = [
                    row[0]
                    for row in db.execute(
                        "SELECT slot FROM project_operation_reservations WHERE slot IS NOT NULL"
                    )
                ]
            if not existing:
                atlas_slot = self._new_atlas_slot(positions, projects, atlas_slot, reserved)
            identity = (
                existing[0]["project_id"]
                if existing
                else (_id(project_id) if project_id else new_id())
            )
            root = self._root(identity)
            if not existing and root.exists():
                raise ValueError("An unregistered destination already exists and was preserved.")
            with self._connect() as db:
                claim = db.execute(
                    "SELECT owner FROM project_operation_reservations WHERE project_id=?",
                    (identity,),
                ).fetchone()
                if claim and claim["owner"] != _operation_owner:
                    raise ConflictError("This project already has an active project operation.")
            with ExitStack() as ownership:
                if existing:
                    ownership.enter_context(
                        file_lock(root / "agents/state/project.lock", blocking=False)
                    )
                    ownership.enter_context(
                        file_lock(root / "agents/state/run.lock", blocking=False)
                    )
                store = self._ensure(root, identity, name, description)
                current = _metadata(store)
                if (
                    repository
                    and current.get("repository")
                    and os.path.normcase(current["repository"]) != os.path.normcase(repository)
                ):
                    raise ValueError("Project already has another repository; use explicit relink.")
                if repository:
                    _set_metadata(store, repository=repository)
                from corinthos.repositories import configure_repository

                mode = repository_mode or ("repo_collaborator" if repository else None)
                if not existing or repository_mode is not None:
                    configure_repository(
                        root,
                        mode or "no_repo",
                        repository=repository,
                        catalog_locked=True,
                        operation_owner=_operation_owner,
                        locked=bool(existing),
                    )
                    store = EngineStore(root)
                with self._connect() as db:
                    db.execute(
                        "INSERT OR IGNORE INTO projects VALUES(?,?,?,?)",
                        (identity, str(root), name, now()),
                    )
                    if not existing:
                        db.execute("INSERT INTO atlas_slots VALUES(?,?)", (identity, atlas_slot))
        return self.get(identity)

    def register_repository(self, root, repository):
        project = read_project(root)
        registered = self.get(project["project_id"])
        if registered["root"] != str(Path(root).absolute()):
            raise ValueError("Repository registration has another project root.")
        repository = self._repository(repository)
        store = EngineStore(root)
        with (
            file_lock(self.home / "state/catalog.lock"),
            file_lock(store.base / "run.lock", blocking=False),
        ):
            self._source_available(repository)
            from corinthos.repositories import configure_repository

            configure_repository(
                root,
                store.repository_mode
                if store.repository_mode != "no_repo"
                else "repo_collaborator",
                repository,
                locked=True,
                catalog_locked=True,
            )
            previous = str(store.repository) if store.repository else ""
            with store.connect() as db:
                db.execute(
                    "INSERT OR REPLACE INTO engine_meta VALUES('repository',?)", (repository,)
                )
                if os.path.normcase(previous) != os.path.normcase(repository):
                    db.execute(
                        "UPDATE engine_requests SET status='interrupted' WHERE status IN ('prepared','dispatched')"
                    )
                    db.execute(
                        "UPDATE engine_runs SET status='interrupted',finished_at=? WHERE status IN ('prepared','running','cancel-requested')",
                        (now(),),
                    )
        return self.get(project["project_id"])

    def relink(self, project_id, repository):
        return self.register_repository(self.get(project_id)["root"], repository)

    def _matching_repository(self, repository):
        return next(
            (
                p
                for p in self.list()
                if os.path.normcase(p["repository"] or "") == os.path.normcase(repository)
            ),
            None,
        )

    def import_project(
        self,
        repository,
        name=None,
        description="",
        analyzer=None,
        *,
        atlas_slot=None,
        repository_mode=None,
        progress=None,
    ):
        """Import without source writes; analyzer runs while Python owns run.lock."""
        repository = self._repository(repository)
        _text(description, "project description")
        project = self._matching_repository(repository)
        if any(
            row.get("repository") == repository and row.get("lifecycle") != "active"
            for row in self.list(include_trashed=True)
        ):
            raise ValueError(
                "This repository belongs to a project in Trash; restore it explicitly."
            )
        reserved_id = project["project_id"] if project else new_id()
        with self._operation(reserved_id, repository) as (owner, _):
            newly_created = project is None
            if project is None:
                project = self.create(
                    name or Path(repository).name,
                    description,
                    None if repository_mode == "no_repo" else repository,
                    project_id=reserved_id,
                    atlas_slot=atlas_slot,
                    repository_mode=repository_mode,
                    _operation_owner=owner,
                )
                newly_created = project["project_id"] == reserved_id
                if project["project_id"] != reserved_id:
                    with file_lock(self.home / "state/catalog.lock"), self._connect() as db:
                        db.execute(
                            "UPDATE project_operation_reservations SET project_id=? WHERE owner=?",
                            (project["project_id"], owner),
                        )
                if repository_mode == "no_repo":
                    from corinthos.lifecycle import seed_local_source

                    seed_local_source(project, Path(repository))
            return self._import(
                project,
                analyzer,
                newly_created=newly_created,
                progress=progress,
                _operation_owner=owner,
            )

    def retry_import(self, project_id, analyzer=None, *, progress=None):
        project = self.get(project_id)
        if not project["repository"]:
            raise ValueError("Relink the missing repository before retrying import.")
        if project.get("source_kind") != "managed-local":
            self._repository(project["repository"])
        return self._import(project, analyzer, progress=progress)

    def trashed(self):
        return [row for row in self.list(include_trashed=True) if row.get("lifecycle") != "active"]

    def trash(self, project_id, *, exclude_operation=None):
        from corinthos.lifecycle import trash

        return trash(self, project_id, exclude_operation=exclude_operation)

    def inspect_restore(self, project_id, repository=None, *, cancelled=lambda: False):
        from corinthos.lifecycle import inspect_restore

        return inspect_restore(self, project_id, repository, cancelled=cancelled)

    def restore(
        self,
        project_id,
        strategy="maintain",
        repository=None,
        atlas_slot=None,
        analyzer=None,
        *,
        cancelled=lambda: False,
        phase=None,
        exclude_operation=None,
    ):
        from corinthos.lifecycle import restore

        return restore(
            self,
            project_id,
            strategy,
            repository,
            atlas_slot,
            analyzer,
            cancelled=cancelled,
            phase=phase,
            exclude_operation=exclude_operation,
        )

    def purge(self, project_id, *, exclude_operation=None):
        from corinthos.lifecycle import purge

        return purge(self, project_id, exclude_operation=exclude_operation)

    def _import(
        self,
        project,
        analyzer,
        *,
        newly_created=False,
        locked=False,
        progress=None,
        _operation_owner=None,
    ):
        progress = progress or (lambda phase, percentage: None)
        store = EngineStore(project["root"])
        with (
            nullcontext()
            if _operation_owner
            else self._operation(store.project_id, store.source_root),
            nullcontext() if locked else file_lock(store.base / "project.lock", blocking=False),
            nullcontext() if locked else file_lock(store.base / "run.lock", blocking=False),
        ):
            self._recover_import(store)
            previous = _metadata(store)
            job = new_id()
            with store.connect() as db:
                db.execute(
                    "INSERT INTO project_import_jobs VALUES(?,?,?,?,NULL,NULL,NULL)",
                    (job, "running", "analysis", now()),
                )
                db.executemany(
                    "INSERT OR REPLACE INTO engine_meta VALUES(?,?)",
                    {
                        "import_job_id": job,
                        "import_stage": "analysis",
                        "import_error": "",
                        "import_previous_status": previous.get("status", "created"),
                        "status": "importing",
                        "import_new": "1" if newly_created else previous.get("import_new", "0"),
                    }.items(),
                )
            try:
                progress("Preparing project analysis", 20)
                if analyzer is None:
                    raise ValueError(
                        "Project analysis is required; retry when an analyzer is available."
                    )
                supplied = read_project(store.root)
                if locked:
                    supplied["_restoring_analysis"] = True
                result = analyzer(supplied)
                documents, metadata = self._documents(result)
                progress("Publishing", 90)
                _set_metadata(store, import_stage="publication")
                proposals = self._publish(store, job, documents)
                with store.connect() as db:
                    db.execute(
                        "UPDATE project_import_jobs SET status='ready',stage='complete',"
                        "finished_at=?,metadata=? WHERE id=?",
                        (now(), json.dumps({"analysis": metadata, "proposals": proposals}), job),
                    )
                _set_metadata(
                    store, status="ready", import_stage="complete", import_error="", import_new="0"
                )
                progress("Project ready", 95)
            except Exception as error:
                message = str(error)[:2048] or type(error).__name__
                status = "ready" if previous.get("status") == "ready" else "failed"
                with store.connect() as db:
                    db.execute(
                        "UPDATE project_import_jobs SET status='failed',finished_at=?,error=? WHERE id=?",
                        (now(), message, job),
                    )
                _set_metadata(store, status=status, import_stage="failed", import_error=message)
        return self.get(project["project_id"], include_trashed=locked)

    def _recover_import(self, store):
        metadata = _metadata(store)
        if metadata.get("status") != "importing" or not metadata.get("import_job_id"):
            return
        job = metadata["import_job_id"]
        _id(job)
        with store.connect() as db:
            row = db.execute("SELECT * FROM project_import_jobs WHERE id=?", (job,)).fetchone()
        if row is None:
            raise ValueError("Interrupted import has no matching durable job record.")
        committed = row["stage"] in {"published", "complete"} or row["status"] == "ready"
        journal = store.root / "agents/imports" / job / "publication.json"
        if journal.exists() and not committed:
            self._restore_publication(store, journal)
        status = (
            "ready" if committed or metadata.get("import_previous_status") == "ready" else "failed"
        )
        with store.connect() as db:
            db.execute(
                "UPDATE project_import_jobs SET status=?,finished_at=?,error=? WHERE id=?",
                (
                    "ready" if committed else "failed",
                    now(),
                    None if committed else "Interrupted import recovered",
                    job,
                ),
            )
        _set_metadata(
            store,
            status=status,
            import_stage="complete" if committed else "recovered",
            import_error="" if committed else "Interrupted import recovered; retry is available.",
        )

    def _restore_publication(self, store, journal):
        value = read_json(journal, max_bytes=12_000_000)
        if not isinstance(value, dict) or value.get("version") != 1:
            raise ValueError("Import publication journal is invalid and was preserved.")
        entries = value.get("entries")
        if not isinstance(entries, list) or len(entries) > len(CONTEXT_FILES):
            raise ValueError("Import publication journal is invalid and was preserved.")
        for entry in entries:
            if not isinstance(entry, dict) or entry.get("file") not in CONTEXT_FILES:
                raise ValueError("Import publication journal names an unsupported document.")
            if any(
                not isinstance(entry.get(key), str) or len(entry[key]) > 1_000_000
                for key in ("old", "new")
            ):
                raise ValueError("Import publication journal contains invalid Markdown.")
        for entry in reversed(entries):
            path = store.root / "context" / entry["file"]
            plain_path(path, file=True)
            current = path.read_text(encoding="utf-8") if path.exists() else ""
            if current == entry["old"]:
                continue
            if current != entry["new"]:
                raise ValueError(
                    "Context changed after interrupted import; user edits were preserved."
                )
            _write(path, entry["old"])
        value["status"] = "rolled-back"
        atomic_json(journal, value, max_bytes=12_000_000)
        self._own(store, journal)

    def _documents(self, result):
        if not isinstance(result, dict):
            raise ValueError("Analysis must return permitted Markdown documents.")
        metadata = result.get("metadata", {}) if "documents" in result else {}
        documents = result["documents"] if "documents" in result else result
        if not isinstance(documents, dict) or not documents or set(documents) - set(CONTEXT_FILES):
            raise ValueError("Analysis may update only the five fixed context documents.")
        if any(not isinstance(body, str) or len(body) > 1_000_000 for body in documents.values()):
            raise ValueError("Analysis documents must be bounded Markdown text.")
        json.dumps(metadata, allow_nan=False)
        return documents, metadata

    def _publish(self, store, job, documents):
        with store.connect() as db:
            owned = dict(db.execute("SELECT path,sha256 FROM project_files"))
        replacements, proposals = [], []
        for filename, body in documents.items():
            path = store.root / "context" / filename
            plain_path(path, file=True)
            relative = path.relative_to(store.root).as_posix()
            current = path.read_text(encoding="utf-8") if path.exists() else ""
            user_description = filename == "PROJECT.md" and _metadata(store).get("description")
            if current and (owned.get(relative) != _hash(path) or user_description):
                if current != body:
                    proposal = store.root / "agents/imports" / job / filename
                    _write(proposal, body)
                    proposals.append(str(proposal.relative_to(store.root)))
                continue
            replacements.append((path, body, current))
        journal = store.root / "agents/imports" / job / "publication.json"
        publication = {
            "version": 1,
            "status": "pending",
            "entries": [
                {"file": path.name, "old": current, "new": body}
                for path, body, current in replacements
            ],
        }
        atomic_json(journal, publication, max_bytes=12_000_000)
        self._own(store, journal)
        try:
            for path, body, current in replacements:
                if path.read_text(encoding="utf-8") != current:
                    raise ValueError("Context changed during import; user edits were preserved.")
                _write(path, body)
            with store.connect() as db:
                for path, _, _ in replacements:
                    db.execute(
                        "INSERT OR REPLACE INTO project_files VALUES(?,?)",
                        (path.relative_to(store.root).as_posix(), _hash(path)),
                    )
                db.execute("UPDATE project_import_jobs SET stage='published' WHERE id=?", (job,))
            publication["status"] = "published"
            atomic_json(journal, publication, max_bytes=12_000_000)
            self._own(store, journal)
        except Exception:
            with store.connect() as db:
                stage = db.execute(
                    "SELECT stage FROM project_import_jobs WHERE id=?", (job,)
                ).fetchone()[0]
            if stage != "published":
                self._restore_publication(store, journal)
            raise
        return proposals

    def discard_import(self, project_id):
        project = self.get(project_id)
        store = EngineStore(project["root"])
        with (
            self._operation(store.project_id, store.source_root) as (owner, _),
            file_lock(store.base / "project.lock", blocking=False),
        ):
            project = self.get(project_id)
            metadata = _metadata(store)
            if project["status"] != "failed" or metadata.get("import_new") != "1":
                raise ValueError("Only a newly created incomplete import may be discarded.")
            with store.connect() as db:
                files = list(db.execute("SELECT path,sha256 FROM project_files"))
                data_added = bool(metadata.get("description")) or any(
                    db.execute(f"SELECT 1 FROM engine_{name} LIMIT 1").fetchone()
                    for name in (
                        "ideas",
                        "groups",
                        "tasks",
                        "decisions",
                        "runs",
                        "reports",
                        "attempts",
                        "requests",
                    )
                )
                tables = {
                    row[0]
                    for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
                }
                known_tables = {"engine_meta", "project_files", "project_import_jobs"} | {
                    "engine_" + name
                    for name in (
                        "ideas",
                        "groups",
                        "tasks",
                        "decisions",
                        "runs",
                        "reports",
                        "attempts",
                        "requests",
                    )
                }
                data_added = data_added or bool(tables - known_tables)
            owned = dict(files)
            internal = {
                "agents/state/" + name
                for name in (
                    "application.sqlite3",
                    "checkpoints.sqlite3",
                    ".gitignore",
                    "project.lock",
                    "run.lock",
                )
            }
            for path in store.root.rglob("*"):
                if path.is_file():
                    plain_path(path, file=True)
                    relative = path.relative_to(store.root).as_posix()
                    if relative not in internal and (
                        relative not in owned or _hash(path) != owned[relative]
                    ):
                        data_added = True
            checkpoints = store.base / "checkpoints.sqlite3"
            data_added = data_added or (checkpoints.exists() and checkpoints.stat().st_size > 0)
            for relative, digest in files:
                path = store.root / relative
                if not path.is_relative_to(store.root) or ".." in Path(relative).parts:
                    raise ValueError("Discard ownership entry is outside the managed project.")
                plain_path(path, file=True)
                if data_added and path == store.base / "project.json":
                    continue
                if metadata.get("description") and relative == "context/PROJECT.md":
                    continue
                if path.is_file() and _hash(path) == digest:
                    path.unlink()
            with file_lock(self.home / "state/catalog.lock"), self._connect() as db:
                db.execute("DELETE FROM projects WHERE project_id=?", (project_id,))
                db.execute("DELETE FROM atlas_slots WHERE project_id=?", (project_id,))
                db.execute("DELETE FROM project_operation_reservations WHERE owner=?", (owner,))
        if not data_added:
            for filename in (
                "application.sqlite3",
                "checkpoints.sqlite3",
                ".gitignore",
                "project.lock",
            ):
                path = store.base / filename
                plain_path(path, file=True)
                path.unlink(missing_ok=True)
        for directory in sorted(
            (p for p in store.root.rglob("*") if p.is_dir()),
            key=lambda p: len(p.parts),
            reverse=True,
        ):
            plain_path(directory)
            try:
                directory.rmdir()
            except OSError:
                pass
        try:
            store.root.rmdir()
        except OSError:
            pass
        return {"project_id": project_id, "root": str(store.root), "status": "discarded"}

    def migrate(self, root):
        """Copy compatible legacy history explicitly; keep the original workspace intact."""
        root = Path(root).absolute()
        legacy = EngineStore(root)
        if legacy.managed:
            return self.get(legacy.project_id)
        try:
            project = self.get(legacy.project_id)
        except ValueError:
            project = None
        if project:
            metadata = _metadata(EngineStore(project["root"]))
            if metadata.get("migrated_from") != str(root):
                raise ValueError("Existing project identity belongs to another managed project.")
            if metadata.get("status") == "ready":
                return project
        with file_lock(legacy.base / "run.lock", blocking=False):
            destination = self._root(legacy.project_id)
            if project is None:
                repository = self._repository(legacy.source_root)
                intent_path = self.home / "state/migrations" / (legacy.project_id + ".json")
                intent = {
                    "version": 1,
                    "project_id": legacy.project_id,
                    "source": str(root),
                    "repository": repository,
                    "destination": str(destination),
                }
                with file_lock(self.home / "state/catalog.lock"):
                    if any(row["project_id"] == legacy.project_id for row in self._rows()):
                        raise ValueError("Catalog changed during migration; retry.")
                    matching = self._matching_repository(repository)
                    if matching and matching["project_id"] != legacy.project_id:
                        raise ValueError(
                            "Repository is already registered to another project identity."
                        )
                    previous_intent = read_json(intent_path)
                    if (
                        destination.exists() or previous_intent is not None
                    ) and previous_intent != intent:
                        raise ValueError("Migration destination already exists and was preserved.")
                    atomic_json(intent_path, intent)
                    target = self._ensure(destination, legacy.project_id, root.name, "")
                    _set_metadata(
                        target, repository=repository, migrated_from=str(root), status="migrating"
                    )
                    with self._connect() as db:
                        db.execute(
                            "INSERT INTO projects VALUES(?,?,?,?)",
                            (legacy.project_id, str(destination), root.name, now()),
                        )
                project = self.get(legacy.project_id)
            target = EngineStore(project["root"])
            with file_lock(target.base / "run.lock", blocking=False):
                _set_metadata(target, migrated_from=str(root), status="migrating")
                with target.connect() as db:
                    owned = list(db.execute("SELECT path,sha256 FROM project_files"))
                for name in ("checkpoints.sqlite3", "application.sqlite3"):
                    source = legacy.base / name
                    if not source.exists():
                        continue
                    plain_path(source, file=True)
                    with NamedTemporaryFile(
                        dir=target.base, prefix=".migration-", delete=False
                    ) as stream:
                        temporary = Path(stream.name)
                    try:
                        with (
                            closing(sqlite3.connect(source)) as reader,
                            closing(sqlite3.connect(temporary)) as writer,
                        ):
                            reader.backup(writer)
                            if name == "application.sqlite3":
                                writer.executescript(_PROJECT_SCHEMA)
                                writer.executemany(
                                    "INSERT OR IGNORE INTO project_files VALUES(?,?)", owned
                                )
                                values = {
                                    "root": str(destination),
                                    "layout": "managed",
                                    "name": root.name,
                                    "repository": str(legacy.source_root),
                                    "status": "migrating",
                                    "description": "",
                                    "migrated_from": str(root),
                                }
                                writer.executemany(
                                    "INSERT OR REPLACE INTO engine_meta VALUES(?,?)", values.items()
                                )
                                writer.execute(
                                    "UPDATE engine_requests SET status='interrupted' WHERE status IN ('prepared','dispatched')"
                                )
                                writer.execute(
                                    "UPDATE engine_runs SET status='interrupted',finished_at=? WHERE status IN ('running','cancel-requested')",
                                    (now(),),
                                )
                                writer.execute(
                                    "UPDATE engine_groups SET status='interrupted' WHERE status='running'"
                                )
                                writer.execute(
                                    "UPDATE engine_tasks SET status='interrupted' WHERE status='running'"
                                )
                                writer.commit()
                        plain_path(target.base / name, file=True)
                        temporary.replace(target.base / name)
                    finally:
                        temporary.unlink(missing_ok=True)
                with target.connect() as db:
                    owned_files = dict(db.execute("SELECT path,sha256 FROM project_files"))
                sources = [
                    (root / "context" / filename, Path("context") / filename)
                    for filename in CONTEXT_FILES
                ]
                sources.extend(
                    (root / filename, Path(filename)) for filename in ("AGENTS.md", "CLAUDE.md")
                )
                for source, relative in sources:
                    plain_path(source, file=True)
                    if not source.is_file():
                        continue
                    output = destination / relative
                    plain_path(output, file=True)
                    content = source.read_text(encoding="utf-8")
                    if output.is_file() and output.read_text(encoding="utf-8") == content:
                        continue
                    if output.exists() and owned_files.get(relative.as_posix()) != _hash(output):
                        output = destination / "agents/migration/proposals" / relative
                    _write(output, content)
                    with target.connect() as db:
                        db.execute("DELETE FROM project_files WHERE path=?", (relative.as_posix(),))
                old_context = root / "context"
                plain_path(old_context)
                if old_context.is_dir():
                    for source in old_context.rglob("*"):
                        plain_path(source, file=source.is_file())
                        if (
                            source.is_file()
                            and source.relative_to(old_context).as_posix() not in CONTEXT_FILES
                        ):
                            output = (
                                destination
                                / "agents/migration/context"
                                / source.relative_to(old_context)
                            )
                            if not output.exists():
                                _write(output, source.read_bytes())
                _set_metadata(target, status="ready")
        return self.get(legacy.project_id)
