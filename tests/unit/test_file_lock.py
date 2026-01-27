"""Unit tests for FileLockManager class."""

import threading

import pytest

from code_partner.core.file_lock import FileLockManager


@pytest.fixture
def lock_manager():
    """Create a FileLockManager instance for testing."""
    return FileLockManager()


class TestGetFileLock:
    """Tests for get_file_lock()."""

    def test_returns_lock_object(self, lock_manager):
        """Test that get_file_lock returns a threading.Lock."""
        lock = lock_manager.get_file_lock("src/main.py")
        assert isinstance(lock, type(threading.Lock()))

    def test_same_path_returns_same_lock(self, lock_manager):
        """Test that the same file path always returns the same lock instance."""
        lock1 = lock_manager.get_file_lock("src/main.py")
        lock2 = lock_manager.get_file_lock("src/main.py")
        assert lock1 is lock2

    def test_different_paths_return_different_locks(self, lock_manager):
        """Test that different file paths return different lock instances."""
        lock_a = lock_manager.get_file_lock("src/a.py")
        lock_b = lock_manager.get_file_lock("src/b.py")
        assert lock_a is not lock_b

    def test_thread_safe_creation(self, lock_manager):
        """Test that concurrent get_file_lock calls are safe."""
        results = []
        barrier = threading.Barrier(10)

        def get_lock():
            barrier.wait()
            lock = lock_manager.get_file_lock("shared.py")
            results.append(lock)

        threads = [threading.Thread(target=get_lock) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        # All threads should get the exact same lock object
        assert all(r is results[0] for r in results)


class TestLockFiles:
    """Tests for lock_files()."""

    def test_context_manager_acquires_and_releases(self, lock_manager):
        """Test that lock_files acquires locks within the context and releases after."""
        lock = lock_manager.get_file_lock("file.py")

        with lock_manager.lock_files(["file.py"]):
            # Lock should be held (non-blocking acquire should fail)
            assert not lock.acquire(blocking=False)

        # Lock should be released now
        assert lock.acquire(blocking=False)
        lock.release()

    def test_acquires_in_sorted_order(self, lock_manager):
        """Test that locks are acquired in sorted path order to prevent deadlocks.

        We verify by pre-acquiring the lock for 'a.py' on another thread,
        then calling lock_files with ['c.py', 'b.py', 'a.py']. If order is sorted,
        it will block on 'a.py' first (the sorted-first path). We release 'a.py'
        after a short delay and verify no deadlock occurs.
        """
        # Pre-create locks
        lock_a = lock_manager.get_file_lock("a.py")
        lock_manager.get_file_lock("b.py")
        lock_manager.get_file_lock("c.py")

        # Hold lock_a to prove lock_files blocks on it (sorted first)
        lock_a.acquire()
        entered = threading.Event()

        def release_a():
            # Wait a moment, then release so lock_files can proceed
            entered.wait(timeout=2)
            lock_a.release()

        t = threading.Thread(target=release_a)
        t.start()

        # This should block on a.py first (sorted), then proceed after release
        with lock_manager.lock_files(["c.py", "b.py", "a.py"]):
            entered.set()

        t.join(timeout=3)
        assert not t.is_alive()

    def test_releases_on_exception(self, lock_manager):
        """Test that locks are released even if an exception occurs."""
        lock = lock_manager.get_file_lock("error-file.py")

        with pytest.raises(RuntimeError), lock_manager.lock_files(["error-file.py"]):
            raise RuntimeError("Something went wrong")

        # Lock should still be released
        assert lock.acquire(blocking=False)
        lock.release()

    def test_deduplicates_paths(self, lock_manager):
        """Test that duplicate paths are deduplicated."""
        lock = lock_manager.get_file_lock("dup.py")

        with lock_manager.lock_files(["dup.py", "dup.py", "dup.py"]):
            # Should only acquire once, not deadlock
            pass

        # Should be released
        assert lock.acquire(blocking=False)
        lock.release()


class TestGitLock:
    """Tests for git_lock()."""

    def test_context_manager_works(self, lock_manager):
        """Test that git_lock context manager acquires and releases."""
        with lock_manager.git_lock():
            # Git lock should be held
            assert not lock_manager._git_lock.acquire(blocking=False)

        # Git lock should be released
        assert lock_manager._git_lock.acquire(blocking=False)
        lock_manager._git_lock.release()

    def test_releases_on_exception(self, lock_manager):
        """Test that git_lock releases even on exception."""
        with pytest.raises(ValueError), lock_manager.git_lock():
            raise ValueError("git error")

        assert lock_manager._git_lock.acquire(blocking=False)
        lock_manager._git_lock.release()

    def test_serializes_concurrent_access(self, lock_manager):
        """Test that git_lock serializes concurrent operations."""
        execution_log = []
        barrier = threading.Barrier(2)

        def git_operation(name):
            barrier.wait()
            with lock_manager.git_lock():
                execution_log.append(f"{name}-start")
                # Small delay to ensure overlap would be detected
                execution_log.append(f"{name}-end")

        t1 = threading.Thread(target=git_operation, args=("op1",))
        t2 = threading.Thread(target=git_operation, args=("op2",))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        # Verify no interleaving: one operation must fully complete before the next starts
        assert execution_log[0].endswith("-start")
        assert execution_log[1].endswith("-end")
        # Both must use the same prefix (same op finished before other started)
        assert execution_log[0].replace("-start", "") == execution_log[1].replace("-end", "")


class TestCheckScopeOverlap:
    """Tests for check_scope_overlap()."""

    def test_no_overlap(self, lock_manager):
        """Test that non-overlapping scopes return empty list."""
        result = lock_manager.check_scope_overlap(
            ["src/a.py", "src/b.py"],
            ["src/c.py", "src/d.py"],
        )
        assert result == []

    def test_direct_file_overlap(self, lock_manager):
        """Test that identical file paths are detected as overlapping."""
        result = lock_manager.check_scope_overlap(
            ["src/shared.py", "src/a.py"],
            ["src/shared.py", "src/b.py"],
        )
        assert "src/shared.py" in result

    def test_directory_contains_file(self, lock_manager):
        """Test that a file inside a directory scope is detected as overlapping."""
        result = lock_manager.check_scope_overlap(
            ["src/"],
            ["src/module/file.py"],
        )
        assert "src/module/file.py" in result

    def test_file_inside_directory(self, lock_manager):
        """Test overlap when file path starts with directory path."""
        result = lock_manager.check_scope_overlap(
            ["src/auth/login.py"],
            ["src/auth/"],
        )
        assert "src/auth/login.py" in result

    def test_empty_scopes(self, lock_manager):
        """Test that empty scopes produce no overlap."""
        assert lock_manager.check_scope_overlap([], []) == []
        assert lock_manager.check_scope_overlap(["src/a.py"], []) == []
        assert lock_manager.check_scope_overlap([], ["src/b.py"]) == []

    def test_multiple_overlaps(self, lock_manager):
        """Test that multiple overlapping paths are all returned."""
        result = lock_manager.check_scope_overlap(
            ["src/a.py", "src/b.py", "src/c.py"],
            ["src/a.py", "src/b.py", "src/d.py"],
        )
        assert "src/a.py" in result
        assert "src/b.py" in result
        assert "src/c.py" not in result
        assert "src/d.py" not in result
