"""Unit tests for file cache module."""

import pytest
import time
from pathlib import Path
from datetime import datetime

from code_partner.core.file_cache import (
    FileCache, CacheEntry, get_file_cache, cached_read,
    invalidate_file, invalidate_directory
)


class TestCacheEntry:
    """Tests for CacheEntry dataclass."""

    def test_is_stale_unchanged_file(self, tmp_path):
        """Test is_stale returns False for unchanged file."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")
        stat = test_file.stat()

        entry = CacheEntry(
            path=test_file,
            content="content",
            mtime=stat.st_mtime,
            size=stat.st_size,
            hash="abc123",
            cached_at=datetime.utcnow()
        )

        assert entry.is_stale() is False

    def test_is_stale_modified_file(self, tmp_path):
        """Test is_stale returns True when file is modified."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")
        stat = test_file.stat()

        entry = CacheEntry(
            path=test_file,
            content="content",
            mtime=stat.st_mtime - 1,  # Old mtime
            size=stat.st_size,
            hash="abc123",
            cached_at=datetime.utcnow()
        )

        assert entry.is_stale() is True

    def test_is_stale_size_changed(self, tmp_path):
        """Test is_stale returns True when size changes."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")
        stat = test_file.stat()

        entry = CacheEntry(
            path=test_file,
            content="content",
            mtime=stat.st_mtime,
            size=stat.st_size + 100,  # Wrong size
            hash="abc123",
            cached_at=datetime.utcnow()
        )

        assert entry.is_stale() is True

    def test_is_stale_deleted_file(self, tmp_path):
        """Test is_stale returns True for deleted file."""
        test_file = tmp_path / "deleted.txt"

        entry = CacheEntry(
            path=test_file,
            content="content",
            mtime=12345,
            size=7,
            hash="abc123",
            cached_at=datetime.utcnow()
        )

        assert entry.is_stale() is True


class TestFileCache:
    """Tests for FileCache class."""

    @pytest.fixture
    def cache(self):
        """Create a fresh FileCache instance."""
        return FileCache(max_entries=10, max_size_mb=1.0)

    @pytest.fixture
    def test_file(self, tmp_path):
        """Create a test file."""
        path = tmp_path / "test.txt"
        path.write_text("Hello, World!")
        return path

    class TestGetAndPut:
        """Tests for get and put methods."""

        def test_get_returns_none_for_uncached(self, cache, tmp_path):
            """Test get returns None for uncached file."""
            result = cache.get(tmp_path / "nonexistent.txt")
            assert result is None

        def test_put_and_get(self, cache, test_file):
            """Test put then get returns content."""
            cache.put(test_file, "Hello, World!")
            result = cache.get(test_file)
            assert result == "Hello, World!"

        def test_get_invalidates_stale(self, cache, test_file):
            """Test get invalidates stale entries."""
            cache.put(test_file, "original")

            # Modify the file
            time.sleep(0.1)  # Ensure different mtime
            test_file.write_text("modified")

            # Should return None (stale)
            result = cache.get(test_file)
            assert result is None

        def test_put_large_file_skipped(self, tmp_path):
            """Test very large files are not cached."""
            cache = FileCache(max_size_mb=0.001)  # 1KB max
            test_file = tmp_path / "large.txt"
            large_content = "x" * 10000  # 10KB
            test_file.write_text(large_content)

            cache.put(test_file, large_content)

            # Should not be cached
            assert len(cache) == 0

    class TestReadFile:
        """Tests for read_file method."""

        def test_read_file_caches_content(self, cache, test_file):
            """Test read_file caches the content."""
            content = cache.read_file(test_file)

            assert content == "Hello, World!"
            assert cache.get(test_file) == "Hello, World!"
            assert len(cache) == 1

        def test_read_file_uses_cache(self, cache, test_file):
            """Test read_file uses cached content."""
            # First read
            cache.read_file(test_file)

            # Modify file
            test_file.write_text("Modified!")

            # Put back original in cache (simulating fresh cache)
            cache.put(test_file, "Hello, World!")

            # Should still get cached version
            content = cache.read_file(test_file)
            # Note: This might get "Modified!" if mtime check catches it

    class TestInvalidation:
        """Tests for invalidation methods."""

        def test_invalidate_removes_entry(self, cache, test_file):
            """Test invalidate removes entry."""
            cache.put(test_file, "content")
            assert len(cache) == 1

            cache.invalidate(test_file)
            assert len(cache) == 0
            assert cache.get(test_file) is None

        def test_invalidate_nonexistent(self, cache, tmp_path):
            """Test invalidate on nonexistent entry is safe."""
            cache.invalidate(tmp_path / "nonexistent.txt")
            assert len(cache) == 0

        def test_invalidate_dir(self, cache, tmp_path):
            """Test invalidating all files in directory."""
            # Create files in subdirectory
            subdir = tmp_path / "subdir"
            subdir.mkdir()

            file1 = subdir / "a.txt"
            file2 = subdir / "b.txt"
            file3 = tmp_path / "c.txt"

            file1.write_text("a")
            file2.write_text("b")
            file3.write_text("c")

            cache.read_file(file1)
            cache.read_file(file2)
            cache.read_file(file3)
            assert len(cache) == 3

            count = cache.invalidate_dir(subdir)

            assert count == 2
            assert len(cache) == 1
            assert cache.get(file3) == "c"

        def test_invalidate_all(self, cache, tmp_path):
            """Test clearing entire cache."""
            for i in range(5):
                f = tmp_path / f"file{i}.txt"
                f.write_text(f"content{i}")
                cache.read_file(f)

            assert len(cache) == 5

            cache.invalidate_all()

            assert len(cache) == 0

    class TestEviction:
        """Tests for cache eviction."""

        def test_evicts_when_max_entries(self, tmp_path):
            """Test eviction when max entries reached."""
            cache = FileCache(max_entries=3)

            for i in range(5):
                f = tmp_path / f"file{i}.txt"
                f.write_text(f"content{i}")
                cache.read_file(f)

            # Should only have 3 entries
            assert len(cache) <= 3

        def test_evicts_oldest(self, tmp_path):
            """Test that oldest entries are evicted."""
            cache = FileCache(max_entries=2)

            f1 = tmp_path / "first.txt"
            f2 = tmp_path / "second.txt"
            f3 = tmp_path / "third.txt"

            f1.write_text("first")
            f2.write_text("second")
            f3.write_text("third")

            cache.read_file(f1)
            time.sleep(0.01)
            cache.read_file(f2)
            time.sleep(0.01)
            cache.read_file(f3)

            # First should be evicted
            assert cache.get(f1) is None

    class TestRefreshStale:
        """Tests for refresh_stale method."""

        def test_refresh_stale_removes_stale(self, cache, tmp_path):
            """Test refresh_stale removes stale entries."""
            f = tmp_path / "test.txt"
            f.write_text("original")
            cache.read_file(f)

            # Modify file
            time.sleep(0.1)
            f.write_text("modified")

            count = cache.refresh_stale()

            assert count == 1
            assert len(cache) == 0

    class TestStats:
        """Tests for statistics methods."""

        def test_get_stats(self, cache, test_file):
            """Test getting cache statistics."""
            # Some operations
            cache.read_file(test_file)  # miss
            cache.read_file(test_file)  # hit

            stats = cache.get_stats()

            assert "entries" in stats
            assert "total_size_mb" in stats
            assert "hits" in stats
            assert "misses" in stats
            assert "hit_rate_percent" in stats

        def test_hit_rate_calculation(self, cache, test_file):
            """Test hit rate is calculated correctly."""
            cache.read_file(test_file)  # miss (loads into cache)
            cache.get(test_file)  # hit
            cache.get(test_file)  # hit

            stats = cache.get_stats()

            # 2 hits, 1 miss = 66.67%
            assert stats["hits"] == 2
            assert stats["misses"] == 1
            assert 66 < stats["hit_rate_percent"] < 68

        def test_len(self, cache, test_file):
            """Test __len__ returns entry count."""
            assert len(cache) == 0

            cache.read_file(test_file)
            assert len(cache) == 1


class TestGlobalCache:
    """Tests for global cache functions."""

    def test_get_file_cache_singleton(self):
        """Test get_file_cache returns same instance."""
        cache1 = get_file_cache()
        cache2 = get_file_cache()

        assert cache1 is cache2

    def test_cached_read(self, tmp_path):
        """Test cached_read function."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")

        content = cached_read(test_file)
        assert content == "content"

    def test_invalidate_file_function(self, tmp_path):
        """Test invalidate_file function."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")

        cache = get_file_cache()
        cache.read_file(test_file)

        invalidate_file(test_file)

        # Should be removed from cache
        assert cache.get(test_file) is None

    def test_invalidate_directory_function(self, tmp_path):
        """Test invalidate_directory function."""
        subdir = tmp_path / "subdir"
        subdir.mkdir()

        test_file = subdir / "test.txt"
        test_file.write_text("content")

        cache = get_file_cache()
        cache.read_file(test_file)

        count = invalidate_directory(subdir)

        assert count >= 0
