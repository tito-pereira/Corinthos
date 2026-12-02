# SPDX-License-Identifier: MPL-2.0
from dataclasses import replace

from corinthos.engine.execution_context import ExecutionContext


def test_child_operation_preserves_execution_binding(tmp_path):
    parent = ExecutionContext(project_id="project", run_id="run", worktree=str(tmp_path))
    child = parent.child(task_id="task", attempt_id="attempt", agent_run_id="worker")
    assert child.project_id == parent.project_id
    assert child.run_id == parent.run_id
    assert child.worktree == parent.worktree
    assert child.execution_owner == parent.execution_owner
    assert child.owner_epoch == parent.owner_epoch
    assert child.parent_operation_id == parent.operation_id
    assert child.operation_id != parent.operation_id
    assert child.task_id == "task"
    assert child.agent_run_id == "worker"
    assert replace(child, task_id="another").task_id == "another"
