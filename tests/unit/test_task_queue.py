"""Unit tests for TaskQueue class."""

import json
from pathlib import Path
from datetime import datetime

import pytest

from code_partner.core.task_queue import TaskQueue
from code_partner.models.task import Task, TaskType, TaskStatus, Priority, TaskScope, TaskMetadata
from code_partner.models.exceptions import TaskNotFoundError


@pytest.fixture
def sample_task():
    """Create a sample task for testing."""
    return Task(
        id="test-task-001",
        type=TaskType.FIX,
        status=TaskStatus.PENDING,
        priority=Priority.MEDIUM,
        goal="Fix the bug in the login function",
        scope=TaskScope(files=["src/auth.py"], directories=["src/"]),
        constraints=["Do not change the function signature"],
        done_when=["pytest passes"],
        validators=["pytest", "ruff"],
        depends_on=[]
    )


@pytest.fixture
def sample_tasks():
    """Create multiple sample tasks for testing."""
    return [
        Task(
            id="task-low-priority",
            type=TaskType.FIX,
            status=TaskStatus.PENDING,
            priority=Priority.LOW,
            goal="Low priority task",
            metadata=TaskMetadata(created_at=datetime(2024, 1, 1, 12, 0, 0))
        ),
        Task(
            id="task-high-priority",
            type=TaskType.FIX,
            status=TaskStatus.PENDING,
            priority=Priority.HIGH,
            goal="High priority task",
            metadata=TaskMetadata(created_at=datetime(2024, 1, 1, 11, 0, 0))
        ),
        Task(
            id="task-completed",
            type=TaskType.FIX,
            status=TaskStatus.COMPLETED,
            priority=Priority.MEDIUM,
            goal="Already completed task"
        ),
        Task(
            id="task-with-dependency",
            type=TaskType.TEST,
            status=TaskStatus.PENDING,
            priority=Priority.CRITICAL,
            goal="Task with dependency",
            depends_on=["task-completed"]
        ),
        Task(
            id="task-blocked-dependency",
            type=TaskType.TEST,
            status=TaskStatus.PENDING,
            priority=Priority.CRITICAL,
            goal="Task with unmet dependency",
            depends_on=["task-not-completed"]
        )
    ]


@pytest.fixture
def task_queue(tmp_path, sample_task):
    """Create a TaskQueue with a sample task."""
    tasks_file = tmp_path / "tasks.json"
    queue = TaskQueue(tasks_file)
    queue.add(sample_task)
    return queue


def test_load_creates_empty_file_if_not_exists(tmp_path):
    """Test that load creates an empty tasks file if it doesn't exist."""
    tasks_file = tmp_path / "tasks.json"
    assert not tasks_file.exists()

    queue = TaskQueue(tasks_file)

    assert tasks_file.exists()
    assert len(queue) == 0

    # Verify file structure
    with open(tasks_file, "r") as f:
        data = json.load(f)
    assert data["version"] == "1.0"
    assert data["tasks"] == []


def test_load_existing_file(tmp_path, sample_task):
    """Test loading tasks from an existing file."""
    tasks_file = tmp_path / "tasks.json"

    # Create a tasks file
    data = {
        "version": "1.0",
        "tasks": [sample_task.model_dump(mode="json")]
    }
    with open(tasks_file, "w") as f:
        json.dump(data, f)

    # Load the queue
    queue = TaskQueue(tasks_file)

    assert len(queue) == 1
    loaded_task = queue.get(sample_task.id)
    assert loaded_task.id == sample_task.id
    assert loaded_task.goal == sample_task.goal
    assert loaded_task.status == TaskStatus.PENDING


def test_load_empty_tasks_list(tmp_path):
    """Test loading a file with an empty tasks list."""
    tasks_file = tmp_path / "tasks.json"

    data = {
        "version": "1.0",
        "tasks": []
    }
    with open(tasks_file, "w") as f:
        json.dump(data, f)

    queue = TaskQueue(tasks_file)
    assert len(queue) == 0


def test_save_persists_tasks(tmp_path, sample_task):
    """Test that save correctly persists tasks to file."""
    tasks_file = tmp_path / "tasks.json"
    queue = TaskQueue(tasks_file)
    queue.add(sample_task)

    # Verify file was written
    assert tasks_file.exists()

    with open(tasks_file, "r") as f:
        data = json.load(f)

    assert data["version"] == "1.0"
    assert len(data["tasks"]) == 1
    assert data["tasks"][0]["id"] == sample_task.id
    assert data["tasks"][0]["goal"] == sample_task.goal


def test_save_creates_parent_directory(tmp_path):
    """Test that save creates parent directory if it doesn't exist."""
    tasks_file = tmp_path / "nested" / "dir" / "tasks.json"
    assert not tasks_file.parent.exists()

    queue = TaskQueue(tasks_file)

    assert tasks_file.parent.exists()
    assert tasks_file.exists()


def test_get_next_task_returns_highest_priority(tmp_path, sample_tasks):
    """Test that get_next_task returns the highest priority pending task."""
    tasks_file = tmp_path / "tasks.json"
    queue = TaskQueue(tasks_file)

    for task in sample_tasks:
        queue.add(task)

    next_task = queue.get_next_task()

    # Should return the critical priority task with satisfied dependency
    assert next_task is not None
    assert next_task.id == "task-with-dependency"
    assert next_task.priority == Priority.CRITICAL


def test_get_next_task_empty_queue(tmp_path):
    """Test that get_next_task returns None for empty queue."""
    tasks_file = tmp_path / "tasks.json"
    queue = TaskQueue(tasks_file)

    assert queue.get_next_task() is None


def test_get_next_task_no_pending_tasks(tmp_path):
    """Test that get_next_task returns None when no pending tasks."""
    tasks_file = tmp_path / "tasks.json"
    queue = TaskQueue(tasks_file)

    completed_task = Task(
        id="completed-1",
        type=TaskType.FIX,
        status=TaskStatus.COMPLETED,
        priority=Priority.HIGH,
        goal="Already done"
    )
    queue.add(completed_task)

    assert queue.get_next_task() is None


def test_get_next_task_respects_dependencies(tmp_path):
    """Test that get_next_task respects task dependencies."""
    tasks_file = tmp_path / "tasks.json"
    queue = TaskQueue(tasks_file)

    # Task with unmet dependency
    dependent_task = Task(
        id="dependent",
        type=TaskType.TEST,
        status=TaskStatus.PENDING,
        priority=Priority.CRITICAL,
        goal="Depends on another task",
        depends_on=["blocker"]
    )

    # Blocker task that's still pending
    blocker_task = Task(
        id="blocker",
        type=TaskType.FIX,
        status=TaskStatus.PENDING,
        priority=Priority.LOW,
        goal="Must complete first"
    )

    queue.add(dependent_task)
    queue.add(blocker_task)

    next_task = queue.get_next_task()

    # Should return blocker, not dependent task
    assert next_task is not None
    assert next_task.id == "blocker"


def test_get_next_task_priority_ordering(tmp_path):
    """Test that get_next_task correctly orders by priority."""
    tasks_file = tmp_path / "tasks.json"
    queue = TaskQueue(tasks_file)

    priorities = [
        (Priority.LOW, "low-task"),
        (Priority.CRITICAL, "critical-task"),
        (Priority.MEDIUM, "medium-task"),
        (Priority.HIGH, "high-task"),
    ]

    for priority, task_id in priorities:
        task = Task(
            id=task_id,
            type=TaskType.FIX,
            status=TaskStatus.PENDING,
            priority=priority,
            goal=f"Task with {priority} priority"
        )
        queue.add(task)

    # Should get critical first
    assert queue.get_next_task().id == "critical-task"

    # Mark critical as completed and get next
    queue.update_status("critical-task", TaskStatus.COMPLETED)
    assert queue.get_next_task().id == "high-task"

    # Mark high as completed and get next
    queue.update_status("high-task", TaskStatus.COMPLETED)
    assert queue.get_next_task().id == "medium-task"


def test_update_status_changes_task_status(task_queue, sample_task):
    """Test that update_status correctly changes task status."""
    task_queue.update_status(sample_task.id, TaskStatus.IN_PROGRESS)

    updated_task = task_queue.get(sample_task.id)
    assert updated_task.status == TaskStatus.IN_PROGRESS


def test_update_status_sets_error(task_queue, sample_task):
    """Test that update_status can set error message."""
    error_msg = "Test execution failed"
    task_queue.update_status(sample_task.id, TaskStatus.FAILED, error=error_msg)

    updated_task = task_queue.get(sample_task.id)
    assert updated_task.status == TaskStatus.FAILED
    assert updated_task.metadata.last_error == error_msg


def test_update_status_persists_changes(tmp_path, sample_task):
    """Test that update_status persists changes to disk."""
    tasks_file = tmp_path / "tasks.json"
    queue = TaskQueue(tasks_file)
    queue.add(sample_task)

    queue.update_status(sample_task.id, TaskStatus.COMPLETED)

    # Load a new queue from the same file
    new_queue = TaskQueue(tasks_file)
    loaded_task = new_queue.get(sample_task.id)

    assert loaded_task.status == TaskStatus.COMPLETED


def test_update_status_raises_on_missing_task(task_queue):
    """Test that update_status raises TaskNotFoundError for missing task."""
    with pytest.raises(TaskNotFoundError) as exc_info:
        task_queue.update_status("nonexistent-task", TaskStatus.COMPLETED)

    assert "nonexistent-task" in str(exc_info.value)


def test_get_raises_on_missing_task(task_queue):
    """Test that get raises TaskNotFoundError for missing task."""
    with pytest.raises(TaskNotFoundError) as exc_info:
        task_queue.get("nonexistent-task")

    assert "nonexistent-task" in str(exc_info.value)


def test_reload_refreshes_from_disk(tmp_path, sample_task):
    """Test that reload refreshes tasks from disk."""
    tasks_file = tmp_path / "tasks.json"
    queue1 = TaskQueue(tasks_file)
    queue1.add(sample_task)

    # Create another queue instance
    queue2 = TaskQueue(tasks_file)

    # Modify task in queue1
    queue1.update_status(sample_task.id, TaskStatus.COMPLETED)

    # queue2 should still have old status
    assert queue2.get(sample_task.id).status == TaskStatus.PENDING

    # After reload, queue2 should have new status
    queue2.reload()
    assert queue2.get(sample_task.id).status == TaskStatus.COMPLETED
