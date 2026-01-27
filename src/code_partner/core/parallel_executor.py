"""Parallel task execution using ThreadPoolExecutor."""

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Callable, Optional

from ..models.result import ExecutionResult
from ..models.task import Task, TaskStatus

logger = logging.getLogger("code_partner.parallel_executor")


@dataclass
class ParallelExecutionResult:
    """Result of parallel task execution."""
    completed: list[ExecutionResult]
    failed: list[ExecutionResult]
    total_cost_usd: float

    @property
    def all_successful(self) -> bool:
        return len(self.failed) == 0


class ParallelExecutor:
    """Execute independent tasks in parallel."""

    def __init__(self, max_workers: int = 4):
        """
        Initialize parallel executor.

        Args:
            max_workers: Maximum number of concurrent tasks
        """
        self.max_workers = max_workers

    def get_independent_tasks(
        self,
        tasks: list[Task],
        completed_ids: set[str],
    ) -> list[Task]:
        """
        Find tasks that can run in parallel (no dependencies and no scope overlap).

        Args:
            tasks: List of pending tasks
            completed_ids: Set of already completed task IDs

        Returns:
            List of tasks that can be executed in parallel
        """
        # Filter to tasks that can start (all dependencies satisfied)
        runnable = [t for t in tasks if t.can_start(completed_ids)]

        if not runnable:
            return []

        # Group by independence - no dependencies AND no scope overlap
        independent = [runnable[0]]
        independent_ids = {runnable[0].id}
        independent_scope = self._get_scope_set(runnable[0])

        for task in runnable[1:]:
            # Check dependency independence
            if (any(dep in independent_ids for dep in task.depends_on)
                    or any(task.id in t.depends_on for t in independent)):
                continue

            # Check scope overlap (no shared files)
            task_scope = self._get_scope_set(task)
            if task_scope & independent_scope:
                logger.debug(f"Skipping {task.id} - scope overlap with running tasks")
                continue

            independent.append(task)
            independent_ids.add(task.id)
            independent_scope.update(task_scope)

            # Limit to max_workers
            if len(independent) >= self.max_workers:
                break

        return independent

    @staticmethod
    def _get_scope_set(task: Task) -> set[str]:
        """Get all paths in a task's scope as a set."""
        paths = set(task.scope.files)
        paths.update(task.scope.directories)
        return paths

    def execute_parallel(
        self,
        tasks: list[Task],
        process_func: Callable[[Task], ExecutionResult],
        on_complete: Optional[Callable[[Task, ExecutionResult], None]] = None,
    ) -> ParallelExecutionResult:
        """
        Execute tasks in parallel using ThreadPoolExecutor.

        Args:
            tasks: List of tasks to execute
            process_func: Function to process each task
            on_complete: Optional callback when each task completes

        Returns:
            ParallelExecutionResult with completed and failed tasks
        """
        completed_results: list[ExecutionResult] = []
        failed_results: list[ExecutionResult] = []
        total_cost = 0.0

        if not tasks:
            return ParallelExecutionResult(
                completed=completed_results,
                failed=failed_results,
                total_cost_usd=total_cost,
            )

        logger.info(f"Executing {len(tasks)} tasks in parallel with {self.max_workers} workers")

        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            # Submit all tasks
            future_to_task = {
                executor.submit(process_func, task): task
                for task in tasks
            }

            # Process results as they complete
            for future in as_completed(future_to_task):
                task = future_to_task[future]

                try:
                    result = future.result()
                    total_cost += result.total_cost_usd

                    if result.status == TaskStatus.COMPLETED:
                        completed_results.append(result)
                        logger.info(f"Task {task.id} completed successfully")
                    else:
                        failed_results.append(result)
                        logger.warning(f"Task {task.id} failed: {result.status.value}")

                    if on_complete:
                        on_complete(task, result)

                except Exception as e:
                    logger.error(f"Task {task.id} raised exception: {e}")
                    error_result = ExecutionResult(
                        task_id=task.id,
                        status=TaskStatus.FAILED,
                        message=str(e),
                        last_error=str(e),
                    )
                    failed_results.append(error_result)

                    if on_complete:
                        on_complete(task, error_result)

        return ParallelExecutionResult(
            completed=completed_results,
            failed=failed_results,
            total_cost_usd=total_cost,
        )


def calculate_parallel_batches(
    tasks: list[Task],
    completed_ids: set[str],
) -> list[list[Task]]:
    """
    Calculate optimal batches for parallel execution based on dependencies.

    Args:
        tasks: All pending tasks
        completed_ids: Already completed task IDs

    Returns:
        List of task batches, where each batch can run in parallel
    """
    batches: list[list[Task]] = []
    remaining = list(tasks)
    done_ids = set(completed_ids)

    while remaining:
        # Find all tasks that can run now
        runnable = [t for t in remaining if t.can_start(done_ids)]

        if not runnable:
            # Remaining tasks have unsatisfiable dependencies
            logger.warning(f"{len(remaining)} tasks have unsatisfiable dependencies")
            break

        batches.append(runnable)

        # Assume all runnable tasks will complete
        for task in runnable:
            done_ids.add(task.id)
            remaining.remove(task)

    return batches
