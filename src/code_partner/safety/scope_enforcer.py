"""Scope enforcement for file access restrictions."""

import fnmatch
from pathlib import Path
from typing import Optional

from ..models.exceptions import ScopeViolationError
from ..models.task import TaskScope


class ScopeEnforcer:
    """Enforces file access restrictions based on task scope."""

    def __init__(self, project_root: Path, scope: TaskScope):
        self.project_root = project_root.resolve()
        self.scope = scope
        self._allowed_files = set(scope.files)
        self._allowed_dirs = [d.rstrip("/") for d in scope.directories]
        self._excluded_patterns = scope.exclude

    def is_file_allowed(self, file_path: Path) -> bool:
        """Check if a file is within the allowed scope."""
        # Resolve to absolute path
        if not file_path.is_absolute():
            file_path = self.project_root / file_path
        file_path = file_path.resolve()

        # Must be under project root
        try:
            file_path.relative_to(self.project_root)
        except ValueError:
            return False

        # Get relative path for matching
        try:
            rel_path = str(file_path.relative_to(self.project_root))
        except ValueError:
            return False

        # Check exclusions first (only check relative path to avoid
        # false positives from parent directory names like test_* in temp dirs)
        for pattern in self._excluded_patterns:
            if fnmatch.fnmatch(rel_path, pattern):
                return False

        # If no files/dirs specified, allow all (minus exclusions)
        if not self._allowed_files and not self._allowed_dirs:
            return True

        # Check explicit file list
        if rel_path in self._allowed_files:
            return True
        if str(file_path) in self._allowed_files:
            return True

        # Check if file is in an allowed directory
        for allowed_dir in self._allowed_dirs:
            if rel_path.startswith(allowed_dir + "/") or rel_path.startswith(allowed_dir):
                return True
            # Also check with Path matching
            allowed_path = self.project_root / allowed_dir
            try:
                file_path.relative_to(allowed_path)
                return True
            except ValueError:
                continue

        return False

    def check_file(self, file_path: Path) -> None:
        """Check if a file is allowed, raising ScopeViolationError if not."""
        if not self.is_file_allowed(file_path):
            allowed = self._allowed_files | set(self._allowed_dirs)
            raise ScopeViolationError(str(file_path), list(allowed))

    def check_files(self, file_paths: list[Path]) -> list[Path]:
        """Check multiple files and return list of violations."""
        violations = []
        for path in file_paths:
            if not self.is_file_allowed(path):
                violations.append(path)
        return violations

    def filter_allowed(self, file_paths: list[Path]) -> list[Path]:
        """Filter a list of paths to only those within scope."""
        return [p for p in file_paths if self.is_file_allowed(p)]

    def get_scope_summary(self) -> str:
        """Get a human-readable summary of the scope."""
        parts = []

        if self._allowed_files:
            parts.append(f"Files: {', '.join(self._allowed_files)}")

        if self._allowed_dirs:
            parts.append(f"Directories: {', '.join(self._allowed_dirs)}")

        if self._excluded_patterns:
            parts.append(f"Excluded: {', '.join(self._excluded_patterns)}")

        return "; ".join(parts) if parts else "No scope restrictions"


def create_scope_enforcer(
    project_root: Path,
    files: Optional[list[str]] = None,
    directories: Optional[list[str]] = None,
    exclude: Optional[list[str]] = None,
) -> ScopeEnforcer:
    """Factory function to create a ScopeEnforcer."""
    scope = TaskScope(
        files=files or [],
        directories=directories or [],
        exclude=exclude or [],
    )
    return ScopeEnforcer(project_root, scope)
