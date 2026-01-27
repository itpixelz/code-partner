"""Unit tests for TaskBatcher class."""

from typing import Optional

import pytest

from code_partner.core.task_batcher import TaskBatcher
from code_partner.models.task import Priority, Task, TaskScope, TaskStatus, TaskType


def _make_task(
    task_id: str,
    task_type: TaskType = TaskType.FIX,
    files: Optional[list[str]] = None,
    directories: Optional[list[str]] = None,
    depends_on: Optional[list[str]] = None,
    status: TaskStatus = TaskStatus.PENDING,
) -> Task:
    """Helper to create a minimal task for batcher tests."""
    return Task(
        id=task_id,
        type=task_type,
        status=status,
        priority=Priority.MEDIUM,
        goal=f"Goal for {task_id}",
        scope=TaskScope(
            files=files or [f"src/{task_id}.py"],
            directories=directories or [],
        ),
        depends_on=depends_on or [],
    )


@pytest.fixture
def batcher():
    """Create a TaskBatcher with default settings."""
    return TaskBatcher()


@pytest.fixture
def batcher_small():
    """Create a TaskBatcher with max_batch_size of 2."""
    return TaskBatcher(max_batch_size=2)


class TestTaskBatcherInit:
    """Tests for TaskBatcher construction."""

    def test_default_batch_size(self):
        """Test that default max_batch_size is 5."""
        batcher = TaskBatcher()
        assert batcher.max_batch_size == 5

    def test_custom_batch_size(self):
        """Test setting a custom max_batch_size."""
        batcher = TaskBatcher(max_batch_size=3)
        assert batcher.max_batch_size == 3

    def test_batch_size_capped_at_max(self):
        """Test that max_batch_size is capped at MAX_TASKS_PER_BATCH."""
        batcher = TaskBatcher(max_batch_size=100)
        assert batcher.max_batch_size == TaskBatcher.MAX_TASKS_PER_BATCH


class TestFindBatches:
    """Tests for find_batches()."""

    def test_empty_task_list(self, batcher):
        """Test that an empty task list returns no batches."""
        batches = batcher.find_batches([])
        assert batches == []

    def test_single_task_becomes_single_batch(self, batcher):
        """Test that a single task becomes a batch of one."""
        task = _make_task("task-a")
        batches = batcher.find_batches([task])

        assert len(batches) == 1
        assert len(batches[0]) == 1
        assert batches[0][0].id == "task-a"

    def test_compatible_tasks_grouped_together(self, batcher):
        """Test that compatible tasks (same type, no deps, no file overlap) are batched."""
        tasks = [
            _make_task("fix-1", files=["src/a.py"]),
            _make_task("fix-2", files=["src/b.py"]),
            _make_task("fix-3", files=["src/c.py"]),
        ]
        batches = batcher.find_batches(tasks)

        assert len(batches) == 1
        assert len(batches[0]) == 3

    def test_different_types_not_batched(self, batcher):
        """Test that tasks of different types are placed in separate batches."""
        tasks = [
            _make_task("fix-task", task_type=TaskType.FIX, files=["src/a.py"]),
            _make_task("test-task", task_type=TaskType.TEST, files=["src/b.py"]),
            _make_task("docs-task", task_type=TaskType.DOCS, files=["src/c.py"]),
        ]
        batches = batcher.find_batches(tasks)

        assert len(batches) == 3

    def test_overlapping_files_not_batched(self, batcher):
        """Test that tasks with overlapping files are in separate batches."""
        tasks = [
            _make_task("task-a", files=["src/shared.py", "src/a.py"]),
            _make_task("task-b", files=["src/shared.py", "src/b.py"]),
        ]
        batches = batcher.find_batches(tasks)

        assert len(batches) == 2

    def test_dependent_tasks_not_batched(self, batcher):
        """Test that tasks with dependencies on each other are not batched."""
        tasks = [
            _make_task("parent-task", files=["src/parent.py"]),
            _make_task("child-task", files=["src/child.py"], depends_on=["parent-task"]),
        ]
        batches = batcher.find_batches(tasks)

        assert len(batches) == 2

    def test_reverse_dependency_not_batched(self, batcher):
        """Test that a candidate depending on a batch member is excluded."""
        tasks = [
            _make_task("task-a", files=["src/a.py"], depends_on=["task-b"]),
            _make_task("task-b", files=["src/b.py"]),
        ]
        batches = batcher.find_batches(tasks)

        # task-a anchors first batch; task-b depends on task-a via reverse check
        assert len(batches) == 2

    def test_respects_max_batch_size(self, batcher_small):
        """Test that batches do not exceed max_batch_size."""
        tasks = [
            _make_task(f"task-{i}", files=[f"src/file{i}.py"])
            for i in range(5)
        ]
        batches = batcher_small.find_batches(tasks)

        for batch in batches:
            assert len(batch) <= 2

    def test_respects_max_files_per_batch(self, batcher):
        """Test that batches do not exceed MAX_FILES_PER_BATCH file count."""
        # Create tasks each with multiple files so combined exceeds the limit
        files_per_task = 4
        tasks = [
            _make_task(
                f"task-{i}",
                files=[f"src/mod{i}/file{j}.py" for j in range(files_per_task)],
            )
            for i in range(5)
        ]
        batches = batcher.find_batches(tasks)

        for batch in batches:
            total_files = set()
            for task in batch:
                total_files.update(task.scope.files)
            assert len(total_files) <= TaskBatcher.MAX_FILES_PER_BATCH

    def test_all_tasks_appear_in_exactly_one_batch(self, batcher):
        """Test that every task appears in exactly one batch."""
        tasks = [
            _make_task("a", files=["src/a.py"]),
            _make_task("b", files=["src/b.py"], task_type=TaskType.TEST),
            _make_task("c", files=["src/c.py"]),
            _make_task("d", files=["src/a.py"]),  # overlaps with a
        ]
        batches = batcher.find_batches(tasks)

        all_ids = [t.id for batch in batches for t in batch]
        assert sorted(all_ids) == ["a", "b", "c", "d"]
        assert len(all_ids) == len(set(all_ids))  # no duplicates


class TestEstimateBatchSavings:
    """Tests for estimate_batch_savings()."""

    def test_single_task_per_batch_zero_savings(self):
        """Test that one task per batch gives 0% savings."""
        batches = [[_make_task("a")], [_make_task("b")], [_make_task("c")]]
        result = TaskBatcher.estimate_batch_savings(batches)

        assert result["total_tasks"] == 3
        assert result["batch_count"] == 3
        assert result["individual_calls"] == 3
        assert result["savings_pct"] == 0.0

    def test_all_tasks_in_one_batch(self):
        """Test that all tasks in one batch gives maximum savings."""
        tasks = [_make_task(f"t-{i}") for i in range(4)]
        batches = [tasks]
        result = TaskBatcher.estimate_batch_savings(batches)

        assert result["total_tasks"] == 4
        assert result["batch_count"] == 1
        assert result["individual_calls"] == 4
        assert result["savings_pct"] == 75.0

    def test_mixed_batch_sizes(self):
        """Test savings calculation with varying batch sizes."""
        batches = [
            [_make_task("a"), _make_task("b")],
            [_make_task("c")],
        ]
        result = TaskBatcher.estimate_batch_savings(batches)

        assert result["total_tasks"] == 3
        assert result["batch_count"] == 2
        assert result["individual_calls"] == 3
        # (1 - 2/3) * 100 = 33.3%
        assert result["savings_pct"] == pytest.approx(33.3, abs=0.1)

    def test_empty_batches(self):
        """Test savings with no batches."""
        result = TaskBatcher.estimate_batch_savings([])

        assert result["total_tasks"] == 0
        assert result["batch_count"] == 0
        # Formula: (1 - 0/max(1, 0)) * 100 = 100.0
        assert result["savings_pct"] == 100.0
