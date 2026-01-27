"""Groups compatible tasks for batch execution in a single Claude call."""

import logging

from ..models.task import Task

logger = logging.getLogger("code_partner.task_batcher")


class TaskBatcher:
    """Groups compatible tasks into batches for more efficient execution."""

    # Max combined files per batch
    MAX_FILES_PER_BATCH = 10
    # Max tasks per batch
    MAX_TASKS_PER_BATCH = 5

    def __init__(self, max_batch_size: int = 5):
        self.max_batch_size = min(max_batch_size, self.MAX_TASKS_PER_BATCH)

    def find_batches(self, tasks: list[Task]) -> list[list[Task]]:
        """Group compatible tasks into batches.

        Compatible tasks:
        - Same task type
        - No dependencies on each other
        - Combined scope under MAX_FILES_PER_BATCH
        - All pending status
        """
        batches = []
        used = set()

        for task in tasks:
            if task.id in used:
                continue

            batch = [task]
            used.add(task.id)
            batch_files = set(task.scope.files)
            batch_dirs = set(task.scope.directories)

            # Find compatible tasks to batch with
            for candidate in tasks:
                if candidate.id in used:
                    continue
                if len(batch) >= self.max_batch_size:
                    break

                if self._is_compatible(task, candidate, batch, batch_files, batch_dirs):
                    batch.append(candidate)
                    used.add(candidate.id)
                    batch_files.update(candidate.scope.files)
                    batch_dirs.update(candidate.scope.directories)

            batches.append(batch)

        logger.info(f"Grouped {len(tasks)} tasks into {len(batches)} batches")
        return batches

    def _is_compatible(
        self,
        anchor: Task,
        candidate: Task,
        current_batch: list[Task],
        batch_files: set[str],
        batch_dirs: set[str],
    ) -> bool:
        """Check if a candidate task is compatible with the current batch."""
        # Same type preferred
        if candidate.type != anchor.type:
            return False

        # No dependencies on each other
        batch_ids = {t.id for t in current_batch}
        if any(dep in batch_ids for dep in candidate.depends_on):
            return False
        if any(candidate.id in t.depends_on for t in current_batch):
            return False

        # Check combined file count
        new_files = set(candidate.scope.files) | batch_files
        if len(new_files) > self.MAX_FILES_PER_BATCH:
            return False

        # No overlapping files (avoid conflicts)
        candidate_files = set(candidate.scope.files)
        return not candidate_files & batch_files

    @staticmethod
    def estimate_batch_savings(batches: list[list[Task]]) -> dict:
        """Estimate savings from batching vs individual execution."""
        total_tasks = sum(len(b) for b in batches)
        total_batches = len(batches)
        individual_calls = total_tasks

        return {
            "total_tasks": total_tasks,
            "batch_count": total_batches,
            "individual_calls": individual_calls,
            "savings_pct": round((1 - total_batches / max(1, individual_calls)) * 100, 1),
        }
