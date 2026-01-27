"""Thread-safe file and git locking for parallel task execution.

This module provides locking mechanisms to ensure safe concurrent execution of tasks
that may modify files or perform git operations. It prevents race conditions and
data corruption when multiple tasks run in parallel.

Key features:
- Per-file locks: Prevent concurrent modifications to the same file
- Global git lock: Serialize all git operations (commits, pulls, etc.)
- Deadlock prevention: Locks are acquired in sorted order to prevent circular waits
- Scope overlap detection: Check if task scopes conflict before execution

Example usage:
    lock_manager = FileLockManager()

    # Lock multiple files safely
    with lock_manager.lock_files(["file1.py", "file2.py"]):
        # Perform modifications to locked files
        pass

    # Lock git operations
    with lock_manager.git_lock():
        # Perform git operations (commit, push, etc.)
        pass
"""

import logging
import threading
from contextlib import contextmanager

logger = logging.getLogger("code_partner.file_lock")


class FileLockManager:
    """Manages per-file locks and a global git lock for safe parallel execution."""

    def __init__(self):
        self._file_locks: dict[str, threading.Lock] = {}
        self._file_locks_lock = threading.Lock()  # Meta-lock for the dict
        self._git_lock = threading.Lock()

    def get_file_lock(self, file_path: str) -> threading.Lock:
        """Get or create a lock for a specific file."""
        with self._file_locks_lock:
            if file_path not in self._file_locks:
                self._file_locks[file_path] = threading.Lock()
            return self._file_locks[file_path]

    @contextmanager
    def lock_files(self, file_paths: list[str]):
        """Context manager to lock multiple files in sorted order (prevents deadlocks)."""
        sorted_paths = sorted(set(file_paths))
        locks = [self.get_file_lock(p) for p in sorted_paths]

        # Acquire all locks in order
        acquired = []
        try:
            for lock in locks:
                lock.acquire()
                acquired.append(lock)
            yield
        finally:
            # Release in reverse order
            for lock in reversed(acquired):
                lock.release()

    @contextmanager
    def git_lock(self):
        """Context manager for git operations (only one at a time)."""
        self._git_lock.acquire()
        try:
            yield
        finally:
            self._git_lock.release()

    def check_scope_overlap(self, scope_a: list[str], scope_b: list[str]) -> list[str]:
        """Check if two task scopes overlap. Returns overlapping paths."""
        set_a = set(scope_a)
        set_b = set(scope_b)

        # Direct file overlap
        overlapping = list(set_a & set_b)

        # Check directory containment
        for path_a in scope_a:
            for path_b in scope_b:
                if path_a != path_b:
                    if path_a.startswith(path_b.rstrip('/') + '/'):
                        overlapping.append(path_a)
                    elif path_b.startswith(path_a.rstrip('/') + '/'):
                        overlapping.append(path_b)

        return list(set(overlapping))

    def get_task_scope_files(self, task) -> list[str]:
        """Get all file paths in a task's scope."""
        paths = list(task.scope.files)
        paths.extend(task.scope.directories)
        return paths
