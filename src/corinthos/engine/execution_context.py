# SPDX-License-Identifier: MPL-2.0
"""Immutable execution identity shared by workflows, tooling and observations."""

from dataclasses import asdict, dataclass, field, replace
from uuid import uuid4


def new_id():
    return uuid4().hex


@dataclass(frozen=True, slots=True)
class ExecutionContext:
    project_id: str
    run_id: str
    worktree: str
    group_id: str | None = None
    task_id: str | None = None
    attempt_id: str | None = None
    agent_run_id: str | None = None
    operation_id: str = field(default_factory=new_id)
    parent_operation_id: str | None = None
    execution_owner: str = field(default_factory=new_id)
    owner_epoch: str = field(default_factory=new_id)

    def child(self, **changes):
        return replace(
            self,
            operation_id=new_id(),
            parent_operation_id=self.operation_id,
            **changes,
        )

    def metadata(self):
        return asdict(self)
