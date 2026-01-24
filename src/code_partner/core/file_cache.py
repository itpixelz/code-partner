"""File content caching to avoid redundant reads."""

import hashlib
import logging
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger("code_partner.file_cache")


@dataclass
class CacheEntry:
    """A cached file entry."""
    path: Path
    content: str
    mtime: float
    size: int
    hash: str
    cached_at: datetime

    def is_stale(self) -> bool:
        """Check if the file has been modified since caching."""
        try:
            stat = self.path.stat()
            return stat.st_mtime != self.mtime or stat.st_size != self.size
        except OSError:
            return True


class FileCache:
    """
    In-memory file cache with modification tracking.

    Caches file contents and invalidates when files are modified.
    Useful for avoiding redundant file reads between tasks.
    """

    def __init__(self, max_entries: int = 100, max_size_mb: float = 50.0):
        """
        Initialize file cache.

        Args:
            max_entries: Maximum number of files to cache
            max_size_mb: Maximum total cache size in MB
        """
        self.max_entries = max_entries
        self.max_size_bytes = int(max_size_mb * 1024 * 1024)
        self._cache: dict[Path, CacheEntry] = {}
        self._total_size = 0
        self._hits = 0
        self._misses = 0

    def get(self, path: Path) -> Optional[str]:
        """
        Get file content from cache if available and fresh.

        Args:
            path: Path to the file

        Returns:
            File content if cached and fresh, None otherwise
        """
        path = path.resolve()
        entry = self._cache.get(path)

        if entry is None:
            self._misses += 1
            return None

        if entry.is_stale():
            self._invalidate(path)
            self._misses += 1
            return None

        self._hits += 1
        return entry.content

    def put(self, path: Path, content: str) -> None:
        """
        Add or update a file in the cache.

        Args:
            path: Path to the file
            content: File content to cache
        """
        path = path.resolve()

        # Don't cache very large files
        content_size = len(content.encode('utf-8'))
        if content_size > self.max_size_bytes * 0.1:  # 10% of max cache size
            logger.debug(f"File too large to cache: {path} ({content_size} bytes)")
            return

        # Remove existing entry if present
        if path in self._cache:
            self._invalidate(path)

        # Evict entries if needed
        while (len(self._cache) >= self.max_entries or
               self._total_size + content_size > self.max_size_bytes):
            if not self._evict_oldest():
                break

        # Get file stats
        try:
            stat = path.stat()
        except OSError:
            return

        # Create cache entry
        entry = CacheEntry(
            path=path,
            content=content,
            mtime=stat.st_mtime,
            size=stat.st_size,
            hash=hashlib.md5(content.encode()).hexdigest(),
            cached_at=datetime.utcnow(),
        )

        self._cache[path] = entry
        self._total_size += content_size
        logger.debug(f"Cached file: {path} ({content_size} bytes)")

    def read_file(self, path: Path) -> str:
        """
        Read a file, using cache if available.

        Args:
            path: Path to the file

        Returns:
            File content
        """
        # Try cache first
        content = self.get(path)
        if content is not None:
            return content

        # Read from disk
        with open(path, 'r', encoding='utf-8') as f:
            content = f.read()

        # Cache for future use
        self.put(path, content)

        return content

    def invalidate(self, path: Path) -> None:
        """Invalidate a specific file from cache."""
        path = path.resolve()
        self._invalidate(path)

    def _invalidate(self, path: Path) -> None:
        """Internal invalidation."""
        entry = self._cache.pop(path, None)
        if entry:
            self._total_size -= len(entry.content.encode('utf-8'))
            logger.debug(f"Invalidated cache: {path}")

    def invalidate_dir(self, directory: Path) -> int:
        """
        Invalidate all files in a directory.

        Args:
            directory: Directory path

        Returns:
            Number of entries invalidated
        """
        directory = directory.resolve()
        to_invalidate = [
            path for path in self._cache.keys()
            if path.is_relative_to(directory)
        ]

        for path in to_invalidate:
            self._invalidate(path)

        return len(to_invalidate)

    def invalidate_all(self) -> None:
        """Clear the entire cache."""
        count = len(self._cache)
        self._cache.clear()
        self._total_size = 0
        logger.debug(f"Cleared cache ({count} entries)")

    def _evict_oldest(self) -> bool:
        """Evict the oldest cache entry. Returns True if evicted."""
        if not self._cache:
            return False

        # Find oldest entry
        oldest_path = min(
            self._cache.keys(),
            key=lambda p: self._cache[p].cached_at
        )

        self._invalidate(oldest_path)
        return True

    def refresh_stale(self) -> int:
        """
        Check all entries and invalidate stale ones.

        Returns:
            Number of stale entries invalidated
        """
        stale = [
            path for path, entry in self._cache.items()
            if entry.is_stale()
        ]

        for path in stale:
            self._invalidate(path)

        return len(stale)

    def get_stats(self) -> dict:
        """Get cache statistics."""
        total_requests = self._hits + self._misses
        hit_rate = (self._hits / total_requests * 100) if total_requests > 0 else 0

        return {
            "entries": len(self._cache),
            "total_size_mb": self._total_size / (1024 * 1024),
            "max_entries": self.max_entries,
            "max_size_mb": self.max_size_bytes / (1024 * 1024),
            "hits": self._hits,
            "misses": self._misses,
            "hit_rate_percent": hit_rate,
        }

    def __len__(self) -> int:
        return len(self._cache)


# Global cache instance
_global_cache: Optional[FileCache] = None


def get_file_cache() -> FileCache:
    """Get or create the global file cache."""
    global _global_cache
    if _global_cache is None:
        _global_cache = FileCache()
    return _global_cache


def cached_read(path: Path) -> str:
    """Read a file using the global cache."""
    return get_file_cache().read_file(path)


def invalidate_file(path: Path) -> None:
    """Invalidate a file from the global cache."""
    cache = get_file_cache()
    cache.invalidate(path)


def invalidate_directory(path: Path) -> int:
    """Invalidate all files in a directory from the global cache."""
    cache = get_file_cache()
    return cache.invalidate_dir(path)
