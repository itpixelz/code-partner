"""Unit tests for parallel executor module."""

import pytest
from unittest.mock import MagicMock
import time

from code_partner.core.parallel_executor import (
    ParallelExecutor, ParallelExecutionResult, calculate_parallel_batches
)
from code_partner.models.task import Task, TaskType, TaskStatus
from code_partner.models.result import ExecutionResult


class TestParallelExecutionResult:
    """Tests for ParallelExecutionResult dataclass."""

    def test_all_successful_true(self):
        """Test all_successful returns True when no failures."""
        result = ParallelExecutionResult(
            completed=[ExecutionResult("t1", TaskStatus.COMPLETED, "done")],
            failed=[],
            total_cost_usd=0.05
        )
        assert result.all_successful is True

    def test_all_successful_false(self):
        """Test all_successful returns False with failures."""
        result = ParallelExecutionResult(
            completed=[],
            failed=[ExecutionResult("t1", TaskStatus.FAILED, "error")],
            total_cost_usd=0.0
        )
        assert result.all_successful is False

    def test_all_successful_empty(self):
        """Test all_successful with empty lists."""
        result = ParallelExecutionResult(
            completed=[],
            failed=[],
            total_cost_usd=0.0
        )
        assert result.all_successful is True


class TestParallelExecutor:
    """Tests for ParallelExecutor class."""

    @pytest.fixture
    def executor(self):
        """Create ParallelExecutor instance."""
        return ParallelExecutor(max_workers=4)

    @pytest.fixture
    def sample_tasks(self):
        """Create sample tasks for testing."""
        return [
            Task(id="task-1", type=TaskType.FIX, goal="Task 1", depends_on=[]),
            Task(id="task-2", type=TaskType.FIX, goal="Task 2", depends_on=[]),
            Task(id="task-3", type=TaskType.FIX, goal="Task 3", depends_on=["task-1"]),
            Task(id="task-4", type=TaskType.FIX, goal="Task 4", depends_on=["task-2"]),
        ]

    class TestGetIndependentTasks:
        """Tests for get_independent_tasks method."""

        def test_empty_task_list(self):
            """Test with empty task list."""
            executor = ParallelExecutor()
            result = executor.get_independent_tasks([], set())
            assert result == []

        def test_no_dependencies(self):
            """Test tasks with no dependencies."""
            executor = ParallelExecutor(max_workers=4)
            tasks = [
                Task(id="t1", type=TaskType.FIX, goal="T1", depends_on=[]),
                Task(id="t2", type=TaskType.FIX, goal="T2", depends_on=[]),
                Task(id="t3", type=TaskType.FIX, goal="T3", depends_on=[]),
            ]

            result = executor.get_independent_tasks(tasks, set())

            # All 3 can run in parallel
            assert len(result) == 3

        def test_respects_dependencies(self):
            """Test respects dependencies between tasks."""
            executor = ParallelExecutor(max_workers=4)
            tasks = [
                Task(id="t1", type=TaskType.FIX, goal="T1", depends_on=[]),
                Task(id="t2", type=TaskType.FIX, goal="T2", depends_on=["t1"]),
            ]

            result = executor.get_independent_tasks(tasks, set())

            # Only t1 can run (t2 depends on it)
            assert len(result) == 1
            assert result[0].id == "t1"

        def test_satisfied_dependencies(self):
            """Test with satisfied dependencies."""
            executor = ParallelExecutor(max_workers=4)
            tasks = [
                Task(id="t1", type=TaskType.FIX, goal="T1", depends_on=[]),
                Task(id="t2", type=TaskType.FIX, goal="T2", depends_on=["completed"]),
            ]

            # "completed" is already done
            result = executor.get_independent_tasks(tasks, {"completed"})

            # Both can run
            assert len(result) == 2

        def test_limits_to_max_workers(self):
            """Test limits results to max_workers."""
            executor = ParallelExecutor(max_workers=2)
            tasks = [
                Task(id=f"t{i}", type=TaskType.FIX, goal=f"T{i}", depends_on=[])
                for i in range(5)
            ]

            result = executor.get_independent_tasks(tasks, set())

            # Limited to 2
            assert len(result) == 2

        def test_excludes_cross_dependencies(self):
            """Test excludes tasks that would create dependencies."""
            executor = ParallelExecutor(max_workers=4)
            tasks = [
                Task(id="t1", type=TaskType.FIX, goal="T1", depends_on=[]),
                Task(id="t2", type=TaskType.FIX, goal="T2", depends_on=["t1"]),
                Task(id="t3", type=TaskType.FIX, goal="T3", depends_on=[]),
            ]

            result = executor.get_independent_tasks(tasks, set())

            # t1 and t3 can run, but not t2
            ids = [t.id for t in result]
            assert "t1" in ids
            assert "t3" in ids
            assert "t2" not in ids

    class TestExecuteParallel:
        """Tests for execute_parallel method."""

        def test_empty_task_list(self):
            """Test with empty task list."""
            executor = ParallelExecutor()
            result = executor.execute_parallel([], lambda t: None)

            assert result.completed == []
            assert result.failed == []
            assert result.total_cost_usd == 0.0

        def test_successful_execution(self):
            """Test successful parallel execution."""
            executor = ParallelExecutor(max_workers=2)
            tasks = [
                Task(id="t1", type=TaskType.FIX, goal="T1"),
                Task(id="t2", type=TaskType.FIX, goal="T2"),
            ]

            def process(task):
                return ExecutionResult(
                    task_id=task.id,
                    status=TaskStatus.COMPLETED,
                    message="done",
                    total_cost_usd=0.05
                )

            result = executor.execute_parallel(tasks, process)

            assert len(result.completed) == 2
            assert len(result.failed) == 0
            assert result.total_cost_usd == 0.10
            assert result.all_successful is True

        def test_failed_execution(self):
            """Test execution with failures."""
            executor = ParallelExecutor(max_workers=2)
            tasks = [
                Task(id="t1", type=TaskType.FIX, goal="T1"),
                Task(id="t2", type=TaskType.FIX, goal="T2"),
            ]

            def process(task):
                if task.id == "t2":
                    return ExecutionResult(
                        task_id=task.id,
                        status=TaskStatus.FAILED,
                        message="error"
                    )
                return ExecutionResult(
                    task_id=task.id,
                    status=TaskStatus.COMPLETED,
                    message="done"
                )

            result = executor.execute_parallel(tasks, process)

            assert len(result.completed) == 1
            assert len(result.failed) == 1
            assert result.all_successful is False

        def test_exception_handling(self):
            """Test handling of exceptions in process function."""
            executor = ParallelExecutor(max_workers=2)
            tasks = [Task(id="t1", type=TaskType.FIX, goal="T1")]

            def process(task):
                raise ValueError("Test exception")

            result = executor.execute_parallel(tasks, process)

            assert len(result.completed) == 0
            assert len(result.failed) == 1
            assert "Test exception" in result.failed[0].last_error

        def test_on_complete_callback(self):
            """Test on_complete callback is called."""
            executor = ParallelExecutor(max_workers=2)
            tasks = [Task(id="t1", type=TaskType.FIX, goal="T1")]

            callback_called = []

            def on_complete(task, result):
                callback_called.append((task.id, result.status))

            def process(task):
                return ExecutionResult(
                    task_id=task.id,
                    status=TaskStatus.COMPLETED,
                    message="done"
                )

            executor.execute_parallel(tasks, process, on_complete)

            assert len(callback_called) == 1
            assert callback_called[0] == ("t1", TaskStatus.COMPLETED)

        def test_parallel_execution_timing(self):
            """Test that tasks actually run in parallel."""
            executor = ParallelExecutor(max_workers=4)
            tasks = [
                Task(id=f"t{i}", type=TaskType.FIX, goal=f"T{i}")
                for i in range(4)
            ]

            def slow_process(task):
                time.sleep(0.1)
                return ExecutionResult(
                    task_id=task.id,
                    status=TaskStatus.COMPLETED,
                    message="done"
                )

            start = time.time()
            executor.execute_parallel(tasks, slow_process)
            duration = time.time() - start

            # If parallel, should take ~0.1s, not 0.4s
            assert duration < 0.3


class TestCalculateParallelBatches:
    """Tests for calculate_parallel_batches function."""

    def test_no_dependencies(self):
        """Test batching with no dependencies."""
        tasks = [
            Task(id="t1", type=TaskType.FIX, goal="T1", depends_on=[]),
            Task(id="t2", type=TaskType.FIX, goal="T2", depends_on=[]),
            Task(id="t3", type=TaskType.FIX, goal="T3", depends_on=[]),
        ]

        batches = calculate_parallel_batches(tasks, set())

        # All in one batch
        assert len(batches) == 1
        assert len(batches[0]) == 3

    def test_sequential_dependencies(self):
        """Test batching with sequential dependencies."""
        tasks = [
            Task(id="t1", type=TaskType.FIX, goal="T1", depends_on=[]),
            Task(id="t2", type=TaskType.FIX, goal="T2", depends_on=["t1"]),
            Task(id="t3", type=TaskType.FIX, goal="T3", depends_on=["t2"]),
        ]

        batches = calculate_parallel_batches(tasks, set())

        # Three batches, one task each
        assert len(batches) == 3
        assert batches[0][0].id == "t1"
        assert batches[1][0].id == "t2"
        assert batches[2][0].id == "t3"

    def test_mixed_dependencies(self):
        """Test batching with mixed dependencies."""
        tasks = [
            Task(id="t1", type=TaskType.FIX, goal="T1", depends_on=[]),
            Task(id="t2", type=TaskType.FIX, goal="T2", depends_on=[]),
            Task(id="t3", type=TaskType.FIX, goal="T3", depends_on=["t1"]),
            Task(id="t4", type=TaskType.FIX, goal="T4", depends_on=["t2"]),
            Task(id="t5", type=TaskType.FIX, goal="T5", depends_on=["t3", "t4"]),
        ]

        batches = calculate_parallel_batches(tasks, set())

        # Batch 1: t1, t2
        # Batch 2: t3, t4
        # Batch 3: t5
        assert len(batches) == 3
        batch1_ids = {t.id for t in batches[0]}
        assert batch1_ids == {"t1", "t2"}

    def test_with_completed_tasks(self):
        """Test batching with already completed tasks."""
        tasks = [
            Task(id="t2", type=TaskType.FIX, goal="T2", depends_on=["t1"]),
        ]

        # t1 is already completed
        batches = calculate_parallel_batches(tasks, {"t1"})

        # t2 can run immediately
        assert len(batches) == 1
        assert batches[0][0].id == "t2"

    def test_unsatisfiable_dependencies(self):
        """Test handling of unsatisfiable dependencies."""
        tasks = [
            Task(id="t1", type=TaskType.FIX, goal="T1", depends_on=["nonexistent"]),
        ]

        batches = calculate_parallel_batches(tasks, set())

        # Task can't run, no batches
        assert len(batches) == 0

    def test_empty_task_list(self):
        """Test with empty task list."""
        batches = calculate_parallel_batches([], set())
        assert batches == []
