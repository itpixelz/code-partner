"""Unit tests for DependencyGraph class."""

from typing import Optional

import pytest

from code_partner.core.dependency_graph import DependencyGraph
from code_partner.models.task import Priority, Task, TaskScope, TaskStatus, TaskType


def _make_task(
    task_id: str,
    depends_on: Optional[list[str]] = None,
    status: TaskStatus = TaskStatus.PENDING,
    task_type: TaskType = TaskType.FIX,
) -> Task:
    """Helper to create a minimal task for graph tests."""
    return Task(
        id=task_id,
        type=task_type,
        status=status,
        priority=Priority.MEDIUM,
        goal=f"Goal for {task_id}",
        scope=TaskScope(files=[f"src/{task_id}.py"]),
        depends_on=depends_on or [],
    )


class TestDependencyGraphConstruction:
    """Tests for DependencyGraph initialisation."""

    def test_empty_task_list(self):
        """Test creating a graph with no tasks."""
        graph = DependencyGraph([])
        assert graph.tasks == {}

    def test_single_task(self):
        """Test creating a graph with one task."""
        task = _make_task("task-a")
        graph = DependencyGraph([task])
        assert "task-a" in graph.tasks

    def test_builds_forward_and_reverse_edges(self):
        """Test that the graph correctly builds dependency edges."""
        task_a = _make_task("task-a")
        task_b = _make_task("task-b", depends_on=["task-a"])
        graph = DependencyGraph([task_a, task_b])

        assert "task-a" in graph._graph["task-b"]
        assert "task-b" in graph._reverse["task-a"]


class TestGetExecutionWaves:
    """Tests for get_execution_waves()."""

    @pytest.fixture
    def linear_tasks(self):
        """Create a linear chain: a -> b -> c."""
        return [
            _make_task("task-a"),
            _make_task("task-b", depends_on=["task-a"]),
            _make_task("task-c", depends_on=["task-b"]),
        ]

    @pytest.fixture
    def parallel_tasks(self):
        """Create independent tasks that can all run in wave 1."""
        return [
            _make_task("task-x"),
            _make_task("task-y"),
            _make_task("task-z"),
        ]

    def test_independent_tasks_in_single_wave(self, parallel_tasks):
        """Test that tasks with no dependencies all land in wave 1."""
        graph = DependencyGraph(parallel_tasks)
        waves = graph.get_execution_waves()

        assert len(waves) == 1
        wave_ids = {t.id for t in waves[0]}
        assert wave_ids == {"task-x", "task-y", "task-z"}

    def test_linear_chain_produces_sequential_waves(self, linear_tasks):
        """Test that a linear dependency chain produces one task per wave."""
        graph = DependencyGraph(linear_tasks)
        waves = graph.get_execution_waves()

        assert len(waves) == 3
        assert waves[0][0].id == "task-a"
        assert waves[1][0].id == "task-b"
        assert waves[2][0].id == "task-c"

    def test_diamond_dependency(self):
        """Test diamond pattern: a -> b, a -> c, b & c -> d."""
        tasks = [
            _make_task("task-a"),
            _make_task("task-b", depends_on=["task-a"]),
            _make_task("task-c", depends_on=["task-a"]),
            _make_task("task-d", depends_on=["task-b", "task-c"]),
        ]
        graph = DependencyGraph(tasks)
        waves = graph.get_execution_waves()

        assert len(waves) == 3
        assert waves[0][0].id == "task-a"
        wave2_ids = {t.id for t in waves[1]}
        assert wave2_ids == {"task-b", "task-c"}
        assert waves[2][0].id == "task-d"

    def test_completed_ids_skips_already_done(self, linear_tasks):
        """Test that completed_ids causes those tasks to be treated as done."""
        graph = DependencyGraph(linear_tasks)
        waves = graph.get_execution_waves(completed_ids={"task-a"})

        # task-a should not appear; task-b should be in wave 1 since dep is satisfied
        all_ids = {t.id for wave in waves for t in wave}
        assert "task-a" not in all_ids
        assert waves[0][0].id == "task-b"

    def test_excludes_non_pending_tasks(self):
        """Test that non-PENDING tasks are excluded from waves."""
        tasks = [
            _make_task("task-done", status=TaskStatus.COMPLETED),
            _make_task("task-pending"),
        ]
        graph = DependencyGraph(tasks)
        waves = graph.get_execution_waves()

        assert len(waves) == 1
        assert waves[0][0].id == "task-pending"

    def test_unknown_deps_are_ignored(self):
        """Test that dependencies on non-existent tasks are ignored (not in graph)."""
        tasks = [
            _make_task("task-orphan", depends_on=["nonexistent-task"]),
        ]
        graph = DependencyGraph(tasks)
        waves = graph.get_execution_waves()

        # Unknown dep IDs are not added to _graph, so the task has no blocking deps
        assert len(waves) == 1
        assert waves[0][0].id == "task-orphan"


class TestGetDownstreamTasks:
    """Tests for get_downstream_tasks()."""

    def test_no_downstream(self):
        """Test task with no dependents returns empty list."""
        tasks = [_make_task("task-a")]
        graph = DependencyGraph(tasks)

        assert graph.get_downstream_tasks("task-a") == []

    def test_direct_downstream(self):
        """Test task with direct dependents."""
        tasks = [
            _make_task("task-a"),
            _make_task("task-b", depends_on=["task-a"]),
        ]
        graph = DependencyGraph(tasks)

        downstream = graph.get_downstream_tasks("task-a")
        assert "task-b" in downstream

    def test_transitive_downstream(self):
        """Test that transitive dependents are returned."""
        tasks = [
            _make_task("task-a"),
            _make_task("task-b", depends_on=["task-a"]),
            _make_task("task-c", depends_on=["task-b"]),
        ]
        graph = DependencyGraph(tasks)

        downstream = graph.get_downstream_tasks("task-a")
        assert set(downstream) == {"task-b", "task-c"}

    def test_fan_out_downstream(self):
        """Test that all branches of fan-out are returned."""
        tasks = [
            _make_task("root"),
            _make_task("child-1", depends_on=["root"]),
            _make_task("child-2", depends_on=["root"]),
            _make_task("grandchild", depends_on=["child-1"]),
        ]
        graph = DependencyGraph(tasks)

        downstream = graph.get_downstream_tasks("root")
        assert set(downstream) == {"child-1", "child-2", "grandchild"}


class TestMarkDownstreamBlocked:
    """Tests for mark_downstream_blocked()."""

    def test_marks_pending_tasks_as_blocked(self):
        """Test that pending downstream tasks are marked BLOCKED."""
        tasks = [
            _make_task("failed-task"),
            _make_task("downstream-1", depends_on=["failed-task"]),
            _make_task("downstream-2", depends_on=["downstream-1"]),
        ]
        graph = DependencyGraph(tasks)

        blocked = graph.mark_downstream_blocked("failed-task")

        assert set(blocked) == {"downstream-1", "downstream-2"}
        assert graph.tasks["downstream-1"].status == TaskStatus.BLOCKED
        assert graph.tasks["downstream-2"].status == TaskStatus.BLOCKED

    def test_does_not_mark_completed_tasks(self):
        """Test that completed downstream tasks are not changed."""
        tasks = [
            _make_task("failed-task"),
            _make_task("already-done", depends_on=["failed-task"], status=TaskStatus.COMPLETED),
        ]
        graph = DependencyGraph(tasks)

        blocked = graph.mark_downstream_blocked("failed-task")

        assert blocked == []
        assert graph.tasks["already-done"].status == TaskStatus.COMPLETED

    def test_returns_empty_when_no_downstream(self):
        """Test that leaf task returns no blocked tasks."""
        tasks = [_make_task("leaf-task")]
        graph = DependencyGraph(tasks)

        blocked = graph.mark_downstream_blocked("leaf-task")
        assert blocked == []


class TestDetectCycles:
    """Tests for detect_cycles()."""

    def test_acyclic_graph_returns_empty(self):
        """Test that an acyclic graph has no cycles."""
        tasks = [
            _make_task("task-a"),
            _make_task("task-b", depends_on=["task-a"]),
            _make_task("task-c", depends_on=["task-b"]),
        ]
        graph = DependencyGraph(tasks)

        cycles = graph.detect_cycles()
        assert cycles == []

    def test_self_cycle_detected(self):
        """Test that a self-referencing dependency is detected."""
        task = _make_task("self-ref", depends_on=["self-ref"])
        graph = DependencyGraph([task])

        cycles = graph.detect_cycles()
        assert len(cycles) >= 1

    def test_two_node_cycle_detected(self):
        """Test that a two-node cycle (a -> b -> a) is detected."""
        tasks = [
            _make_task("cycle-a", depends_on=["cycle-b"]),
            _make_task("cycle-b", depends_on=["cycle-a"]),
        ]
        graph = DependencyGraph(tasks)

        cycles = graph.detect_cycles()
        assert len(cycles) >= 1
        # At least one cycle should contain both nodes
        all_cycle_nodes = {node for cycle in cycles for node in cycle}
        assert "cycle-a" in all_cycle_nodes
        assert "cycle-b" in all_cycle_nodes

    def test_independent_tasks_no_cycles(self):
        """Test that independent tasks produce no cycles."""
        tasks = [_make_task("ind-a"), _make_task("ind-b"), _make_task("ind-c")]
        graph = DependencyGraph(tasks)

        assert graph.detect_cycles() == []


class TestGetCriticalPath:
    """Tests for get_critical_path()."""

    def test_single_task_path(self):
        """Test that a single task is its own critical path."""
        tasks = [_make_task("only-task")]
        graph = DependencyGraph(tasks)

        path = graph.get_critical_path()
        assert path == ["only-task"]

    def test_linear_chain_is_critical_path(self):
        """Test that a linear chain is the critical path."""
        tasks = [
            _make_task("step-1"),
            _make_task("step-2", depends_on=["step-1"]),
            _make_task("step-3", depends_on=["step-2"]),
        ]
        graph = DependencyGraph(tasks)

        path = graph.get_critical_path()
        assert path == ["step-1", "step-2", "step-3"]

    def test_chooses_longest_branch(self):
        """Test that the longest branch is selected when paths diverge."""
        tasks = [
            _make_task("root"),
            _make_task("short-branch", depends_on=["root"]),
            _make_task("long-1", depends_on=["root"]),
            _make_task("long-2", depends_on=["long-1"]),
        ]
        graph = DependencyGraph(tasks)

        path = graph.get_critical_path()
        assert len(path) == 3
        assert path == ["root", "long-1", "long-2"]

    def test_empty_graph_returns_empty(self):
        """Test that an empty graph returns an empty path."""
        graph = DependencyGraph([])
        assert graph.get_critical_path() == []


class TestToTextGraph:
    """Tests for to_text_graph()."""

    def test_returns_string(self):
        """Test that to_text_graph returns a string."""
        tasks = [_make_task("task-a")]
        graph = DependencyGraph(tasks)

        result = graph.to_text_graph()
        assert isinstance(result, str)

    def test_contains_header(self):
        """Test that the output contains the header."""
        tasks = [_make_task("task-a")]
        graph = DependencyGraph(tasks)

        result = graph.to_text_graph()
        assert "Task Dependency Graph:" in result

    def test_contains_task_ids(self):
        """Test that the output contains the task IDs."""
        tasks = [
            _make_task("task-alpha"),
            _make_task("task-beta", depends_on=["task-alpha"]),
        ]
        graph = DependencyGraph(tasks)

        result = graph.to_text_graph()
        assert "task-alpha" in result
        assert "task-beta" in result

    def test_shows_wave_numbering(self):
        """Test that wave numbers appear in the output."""
        tasks = [
            _make_task("first"),
            _make_task("second", depends_on=["first"]),
        ]
        graph = DependencyGraph(tasks)

        result = graph.to_text_graph()
        assert "Wave 1" in result
        assert "Wave 2" in result

    def test_shows_dependency_arrows(self):
        """Test that dependencies are shown with arrow notation."""
        tasks = [
            _make_task("dep-source"),
            _make_task("dep-target", depends_on=["dep-source"]),
        ]
        graph = DependencyGraph(tasks)

        result = graph.to_text_graph()
        assert "<-" in result
        assert "dep-source" in result
