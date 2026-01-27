"""Topological sort execution order for dependency-aware task processing."""

import logging
from collections import defaultdict, deque
from typing import Optional

from ..models.task import Task, TaskStatus

logger = logging.getLogger("code_partner.dependency_graph")


class DependencyGraph:
    """Manages task dependency graph and execution ordering."""

    def __init__(self, tasks: list[Task]):
        self.tasks = {t.id: t for t in tasks}
        self._graph: dict[str, set[str]] = defaultdict(set)  # task_id -> depends_on
        self._reverse: dict[str, set[str]] = defaultdict(set)  # task_id -> blocked_by_this
        self._build_graph()

    def _build_graph(self) -> None:
        """Build the dependency graph from tasks."""
        for task in self.tasks.values():
            for dep_id in task.depends_on:
                if dep_id in self.tasks:
                    self._graph[task.id].add(dep_id)
                    self._reverse[dep_id].add(task.id)

    def get_execution_waves(self, completed_ids: Optional[set[str]] = None) -> list[list[Task]]:
        """Get tasks organized into parallel execution waves.

        Returns list of waves where all tasks in each wave can run in parallel.
        Tasks in wave N+1 depend on tasks in wave N or earlier.
        """
        completed = set(completed_ids or [])
        remaining = {
            tid: task for tid, task in self.tasks.items()
            if task.status == TaskStatus.PENDING and tid not in completed
        }

        waves = []

        while remaining:
            # Find all tasks whose dependencies are satisfied
            wave = []
            for tid, task in remaining.items():
                deps = self._graph.get(tid, set())
                unsatisfied = deps - completed
                if not unsatisfied:
                    wave.append(task)

            if not wave:
                # Remaining tasks have unsatisfiable dependencies
                blocked_ids = list(remaining.keys())
                logger.warning(
                    f"Dependency deadlock: {len(blocked_ids)} tasks blocked: "
                    f"{blocked_ids[:5]}"
                )
                break

            waves.append(wave)

            # Mark wave tasks as "completed" for next iteration
            for task in wave:
                completed.add(task.id)
                del remaining[task.id]

        return waves

    def get_downstream_tasks(self, task_id: str) -> list[str]:
        """Get all tasks that directly or transitively depend on task_id."""
        downstream = []
        visited = set()
        queue = deque([task_id])

        while queue:
            current = queue.popleft()
            for dependent in self._reverse.get(current, set()):
                if dependent not in visited:
                    visited.add(dependent)
                    downstream.append(dependent)
                    queue.append(dependent)

        return downstream

    def mark_downstream_blocked(self, failed_task_id: str) -> list[str]:
        """Mark all downstream tasks as BLOCKED when a dependency fails.

        Returns list of blocked task IDs.
        """
        downstream = self.get_downstream_tasks(failed_task_id)
        blocked = []

        for tid in downstream:
            task = self.tasks.get(tid)
            if task and task.status == TaskStatus.PENDING:
                task.status = TaskStatus.BLOCKED
                blocked.append(tid)
                logger.info(f"Task {tid} blocked due to failed dependency {failed_task_id}")

        return blocked

    def detect_cycles(self) -> list[list[str]]:
        """Detect circular dependencies. Returns list of cycles found."""
        white, gray, black = 0, 1, 2
        color = dict.fromkeys(self.tasks, white)
        cycles = []
        path = []

        def dfs(node):
            color[node] = gray
            path.append(node)

            for dep in self._graph.get(node, set()):
                if dep not in color:
                    continue
                if color[dep] == gray:
                    # Found a cycle
                    cycle_start = path.index(dep)
                    cycles.append(path[cycle_start:] + [dep])
                elif color[dep] == white:
                    dfs(dep)

            path.pop()
            color[node] = black

        for tid in self.tasks:
            if color[tid] == white:
                dfs(tid)

        return cycles

    def get_critical_path(self) -> list[str]:
        """Get the longest dependency chain (critical path)."""
        memo: dict[str, list[str]] = {}

        def longest_chain(tid: str) -> list[str]:
            if tid in memo:
                return memo[tid]
            deps = self._graph.get(tid, set())
            if not deps:
                memo[tid] = [tid]
                return [tid]

            best: list[str] = []
            for dep in deps:
                if dep in self.tasks:
                    chain = longest_chain(dep)
                    if len(chain) > len(best):
                        best = chain

            result = best + [tid]
            memo[tid] = result
            return result

        all_chains = [longest_chain(tid) for tid in self.tasks]
        return max(all_chains, key=len) if all_chains else []

    def to_text_graph(self) -> str:
        """Generate a text representation of the dependency graph."""
        lines = ["Task Dependency Graph:", "=" * 40]
        waves = self.get_execution_waves()

        for i, wave in enumerate(waves):
            lines.append(f"\nWave {i + 1} ({len(wave)} tasks):")
            for task in wave:
                deps = self._graph.get(task.id, set())
                dep_str = f" <- [{', '.join(deps)}]" if deps else ""
                lines.append(f"  {task.id}{dep_str}")

        return "\n".join(lines)
