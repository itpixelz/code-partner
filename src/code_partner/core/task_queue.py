"""Task queue loading, filtering, and persistence."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Optional

from ..models.exceptions import TaskNotFoundError
from ..models.task import Priority, Task, TaskStatus


class TaskQueue:
    """Manages the task queue with persistence to JSON."""

    def __init__(self, tasks_file: Path):
        self.tasks_file = tasks_file
        self._tasks: dict[str, Task] = {}
        self._load()

    def _load(self) -> None:
        """Load tasks from JSON file."""
        if not self.tasks_file.exists():
            # Create empty tasks file if it doesn't exist
            self._tasks = {}
            self.save()
            return

        with open(self.tasks_file) as f:
            data = json.load(f)

        for task_data in data.get("tasks", []):
            task = Task.model_validate(task_data)
            self._tasks[task.id] = task

    def save(self) -> None:
        """Persist current task states to JSON."""
        data = {
            "version": "1.0",
            "tasks": [
                task.model_dump(mode="json")
                for task in self._tasks.values()
            ]
        }
        # Ensure parent directory exists
        self.tasks_file.parent.mkdir(parents=True, exist_ok=True)

        with open(self.tasks_file, "w") as f:
            json.dump(data, f, indent=2, default=str)

    def get(self, task_id: str) -> Task:
        """Get a task by ID.

        Raises:
            TaskNotFoundError: If task doesn't exist
        """
        task = self._tasks.get(task_id)
        if task is None:
            raise TaskNotFoundError(task_id)
        return task

    def get_optional(self, task_id: str) -> Optional[Task]:
        """Get a task by ID, returning None if not found."""
        return self._tasks.get(task_id)

    def add(self, task: Task) -> None:
        """Add a new task to the queue."""
        self._tasks[task.id] = task
        self.save()

    def get_next_task(self, exclude_ids: Optional[set[str]] = None) -> Optional[Task]:
        """Get the highest priority pending task with satisfied dependencies.

        Args:
            exclude_ids: Optional set of task IDs to exclude (used in dry-run mode)
        """
        completed_ids = {
            t.id for t in self._tasks.values()
            if t.status == TaskStatus.COMPLETED
        }

        # For dependency resolution in dry-run mode, treat excluded IDs as completed
        effective_completed = completed_ids | (exclude_ids or set())

        pending = [
            t for t in self._tasks.values()
            if t.status == TaskStatus.PENDING
            and t.can_start(effective_completed)
            and (exclude_ids is None or t.id not in exclude_ids)
        ]

        if not pending:
            return None

        # Sort by priority (critical first), then by creation time
        priority_order = {
            Priority.CRITICAL: 0,
            Priority.HIGH: 1,
            Priority.MEDIUM: 2,
            Priority.LOW: 3,
        }
        pending.sort(
            key=lambda t: (
                priority_order[t.priority],
                t.metadata.created_at
            )
        )

        return pending[0]

    def update_status(
        self,
        task_id: str,
        status: TaskStatus,
        error: Optional[str] = None,
    ) -> None:
        """Update a task's status.

        Raises:
            TaskNotFoundError: If task doesn't exist
        """
        task = self.get(task_id)
        task.status = status
        if error:
            task.metadata.last_error = error
        self.save()

    def iter_by_status(self, status: TaskStatus) -> Iterator[Task]:
        """Iterate over tasks with a specific status."""
        for task in self._tasks.values():
            if task.status == status:
                yield task

    def iter_all(self) -> Iterator[Task]:
        """Iterate over all tasks."""
        yield from self._tasks.values()

    def get_stats(self) -> dict[str, int]:
        """Get task count by status."""
        stats = {s.value: 0 for s in TaskStatus}
        for task in self._tasks.values():
            stats[task.status.value] += 1
        return stats

    def get_completed_ids(self) -> set[str]:
        """Get set of completed task IDs."""
        return {
            t.id for t in self._tasks.values()
            if t.status == TaskStatus.COMPLETED
        }

    def reload(self) -> None:
        """Reload tasks from disk."""
        self._tasks.clear()
        self._load()

    def __len__(self) -> int:
        """Return total number of tasks."""
        return len(self._tasks)


def create_initial_tasks_file(path: Path) -> None:
    """Create an initial tasks.json template with examples of all task types."""
    template = {
        "version": "1.0",
        "tasks": [
            {
                "id": "setup-app-structure",
                "type": "feature",
                "status": "pending",
                "priority": "critical",
                "goal": "Create the app directory structure with __init__.py, models, views, and urls modules",
                "scope": {
                    "files": [],
                    "directories": ["src/myapp/"],
                    "exclude": []
                },
                "constraints": [
                    "Follow existing project patterns",
                    "Include proper module docstrings"
                ],
                "done_when": [
                    "src/myapp/__init__.py exists",
                    "src/myapp/models.py exists",
                    "src/myapp/views.py exists",
                    "src/myapp/urls.py exists"
                ],
                "validators": ["ruff"],
                "safety": "safe-auto",
                "max_retries": 2,
                "timeout_minutes": 10,
                "depends_on": []
            },
            {
                "id": "add-user-model",
                "type": "feature",
                "status": "pending",
                "priority": "high",
                "goal": "Create a User model with email, name, and created_at fields",
                "scope": {
                    "files": ["src/myapp/models.py"],
                    "directories": ["src/myapp/"],
                    "exclude": ["**/migrations/**"]
                },
                "constraints": [
                    "Use the project's base model class if one exists",
                    "Add proper field validators"
                ],
                "done_when": [
                    "User class exists in models.py",
                    "Model has email, name, and created_at fields",
                    "No syntax errors"
                ],
                "validators": ["ruff", "pytest"],
                "safety": "safe-auto",
                "max_retries": 3,
                "timeout_minutes": 15,
                "depends_on": ["setup-app-structure"]
            },
            {
                "id": "fix-auth-validation",
                "type": "fix",
                "status": "pending",
                "priority": "high",
                "goal": "Fix email validation to reject invalid formats and handle edge cases",
                "scope": {
                    "files": ["src/myapp/validators.py", "tests/test_validators.py"],
                    "directories": ["src/myapp/"],
                    "exclude": []
                },
                "constraints": [
                    "Do not change the function signature",
                    "Add proper error messages"
                ],
                "done_when": [
                    "pytest passes for test_validators.py",
                    "No ruff warnings"
                ],
                "validators": ["pytest", "ruff"],
                "safety": "safe-auto",
                "max_retries": 3,
                "timeout_minutes": 15,
                "depends_on": ["add-user-model"]
            },
            {
                "id": "add-user-tests",
                "type": "test",
                "status": "pending",
                "priority": "medium",
                "goal": "Write unit tests for the User model covering creation, validation, and edge cases",
                "scope": {
                    "files": ["tests/test_models.py"],
                    "directories": ["tests/"],
                    "exclude": []
                },
                "constraints": [
                    "Use pytest fixtures",
                    "Cover happy path and error cases",
                    "Test field validation"
                ],
                "done_when": [
                    "tests/test_models.py exists",
                    "pytest passes with all tests green"
                ],
                "validators": ["pytest"],
                "safety": "safe-auto",
                "max_retries": 3,
                "timeout_minutes": 15,
                "depends_on": ["add-user-model"]
            },
            {
                "id": "add-api-docs",
                "type": "docs",
                "status": "pending",
                "priority": "low",
                "goal": "Add docstrings to all public methods in the views module",
                "scope": {
                    "files": ["src/myapp/views.py"],
                    "directories": [],
                    "exclude": []
                },
                "constraints": [
                    "Follow Google-style docstrings",
                    "Do not change any code logic"
                ],
                "done_when": [
                    "All public methods have docstrings"
                ],
                "validators": ["ruff"],
                "safety": "safe-auto",
                "max_retries": 2,
                "timeout_minutes": 10,
                "depends_on": ["setup-app-structure"]
            }
        ]
    }

    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        json.dump(template, f, indent=2)
