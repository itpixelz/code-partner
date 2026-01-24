"""Unit tests for scope enforcer module."""

from pathlib import Path

import pytest

from code_partner.models.exceptions import ScopeViolationError
from code_partner.models.task import TaskScope
from code_partner.safety.scope_enforcer import ScopeEnforcer, create_scope_enforcer


class TestScopeEnforcer:
    """Tests for ScopeEnforcer class."""

    @pytest.fixture
    def project_root(self, tmp_path):
        """Create a project root with subdirectories."""
        (tmp_path / "src").mkdir()
        (tmp_path / "tests").mkdir()
        (tmp_path / "docs").mkdir()
        (tmp_path / "src" / "auth").mkdir()
        return tmp_path

    class TestIsFileAllowed:
        """Tests for is_file_allowed method."""

        def test_no_restrictions(self, project_root):
            """Test with no scope restrictions."""
            scope = TaskScope()
            enforcer = ScopeEnforcer(project_root, scope)

            assert enforcer.is_file_allowed(project_root / "any_file.py") is True
            assert enforcer.is_file_allowed(project_root / "src" / "main.py") is True

        def test_explicit_file_allowed(self, project_root):
            """Test explicit file in scope is allowed."""
            scope = TaskScope(files=["src/main.py"])
            enforcer = ScopeEnforcer(project_root, scope)

            assert enforcer.is_file_allowed(project_root / "src" / "main.py") is True
            assert enforcer.is_file_allowed(project_root / "src" / "other.py") is False

        def test_directory_scope(self, project_root):
            """Test directory scope allows files within."""
            scope = TaskScope(directories=["src/"])
            enforcer = ScopeEnforcer(project_root, scope)

            assert enforcer.is_file_allowed(project_root / "src" / "main.py") is True
            assert enforcer.is_file_allowed(project_root / "src" / "auth" / "login.py") is True
            assert enforcer.is_file_allowed(project_root / "tests" / "test.py") is False

        def test_multiple_directories(self, project_root):
            """Test multiple directories in scope."""
            scope = TaskScope(directories=["src/", "tests/"])
            enforcer = ScopeEnforcer(project_root, scope)

            assert enforcer.is_file_allowed(project_root / "src" / "main.py") is True
            assert enforcer.is_file_allowed(project_root / "tests" / "test.py") is True
            assert enforcer.is_file_allowed(project_root / "docs" / "readme.md") is False

        def test_exclusion_patterns(self, project_root):
            """Test exclusion patterns."""
            scope = TaskScope(
                directories=["src/"],
                exclude=["**/test_*", "**/*.pyc"]
            )
            enforcer = ScopeEnforcer(project_root, scope)

            assert enforcer.is_file_allowed(project_root / "src" / "main.py") is True
            assert enforcer.is_file_allowed(project_root / "src" / "test_main.py") is False
            assert enforcer.is_file_allowed(project_root / "src" / "cache.pyc") is False

        def test_file_outside_project(self, project_root):
            """Test file outside project root is not allowed."""
            scope = TaskScope(directories=["src/"])
            enforcer = ScopeEnforcer(project_root, scope)

            assert enforcer.is_file_allowed(Path("/etc/passwd")) is False
            assert enforcer.is_file_allowed(project_root.parent / "other.py") is False

        def test_relative_path(self, project_root):
            """Test relative path resolution."""
            scope = TaskScope(files=["src/main.py"])
            enforcer = ScopeEnforcer(project_root, scope)

            # Relative path should be resolved against project root
            assert enforcer.is_file_allowed(Path("src/main.py")) is True

        def test_combined_files_and_dirs(self, project_root):
            """Test combined file and directory scope."""
            scope = TaskScope(
                files=["README.md"],
                directories=["src/"]
            )
            enforcer = ScopeEnforcer(project_root, scope)

            assert enforcer.is_file_allowed(project_root / "README.md") is True
            assert enforcer.is_file_allowed(project_root / "src" / "main.py") is True
            assert enforcer.is_file_allowed(project_root / "tests" / "test.py") is False

        def test_exclusion_takes_priority(self, project_root):
            """Test that exclusions take priority over inclusions."""
            scope = TaskScope(
                files=["src/test_main.py"],  # Explicitly included
                exclude=["**/test_*"]  # But also excluded
            )
            enforcer = ScopeEnforcer(project_root, scope)

            # Exclusion should win
            assert enforcer.is_file_allowed(project_root / "src" / "test_main.py") is False

    class TestCheckFile:
        """Tests for check_file method."""

        def test_allowed_file_passes(self, project_root):
            """Test allowed file doesn't raise."""
            scope = TaskScope(files=["src/main.py"])
            enforcer = ScopeEnforcer(project_root, scope)

            # Should not raise
            enforcer.check_file(project_root / "src" / "main.py")

        def test_disallowed_file_raises(self, project_root):
            """Test disallowed file raises ScopeViolationError."""
            scope = TaskScope(files=["src/main.py"])
            enforcer = ScopeEnforcer(project_root, scope)

            with pytest.raises(ScopeViolationError) as exc:
                enforcer.check_file(project_root / "other.py")

            assert "other.py" in str(exc.value)

    class TestCheckFiles:
        """Tests for check_files method."""

        def test_no_violations(self, project_root):
            """Test returns empty list when no violations."""
            scope = TaskScope(directories=["src/"])
            enforcer = ScopeEnforcer(project_root, scope)

            violations = enforcer.check_files([
                project_root / "src" / "a.py",
                project_root / "src" / "b.py"
            ])

            assert violations == []

        def test_returns_violations(self, project_root):
            """Test returns list of violating files."""
            scope = TaskScope(directories=["src/"])
            enforcer = ScopeEnforcer(project_root, scope)

            violations = enforcer.check_files([
                project_root / "src" / "a.py",
                project_root / "tests" / "test.py",
                project_root / "docs" / "readme.md"
            ])

            assert len(violations) == 2
            assert any("tests" in str(v) for v in violations)
            assert any("docs" in str(v) for v in violations)

    class TestFilterAllowed:
        """Tests for filter_allowed method."""

        def test_filters_to_allowed_only(self, project_root):
            """Test filters list to allowed files only."""
            scope = TaskScope(directories=["src/"])
            enforcer = ScopeEnforcer(project_root, scope)

            filtered = enforcer.filter_allowed([
                project_root / "src" / "a.py",
                project_root / "tests" / "test.py",
                project_root / "src" / "b.py"
            ])

            assert len(filtered) == 2
            assert all("src" in str(f) for f in filtered)

        def test_empty_when_none_allowed(self, project_root):
            """Test returns empty when no files allowed."""
            scope = TaskScope(files=["nonexistent.py"])
            enforcer = ScopeEnforcer(project_root, scope)

            filtered = enforcer.filter_allowed([
                project_root / "src" / "a.py",
                project_root / "tests" / "test.py"
            ])

            assert filtered == []

    class TestGetScopeSummary:
        """Tests for get_scope_summary method."""

        def test_no_restrictions(self, project_root):
            """Test summary with no restrictions."""
            scope = TaskScope()
            enforcer = ScopeEnforcer(project_root, scope)

            summary = enforcer.get_scope_summary()
            assert "No scope restrictions" in summary

        def test_with_files(self, project_root):
            """Test summary includes files."""
            scope = TaskScope(files=["main.py", "utils.py"])
            enforcer = ScopeEnforcer(project_root, scope)

            summary = enforcer.get_scope_summary()
            assert "Files:" in summary
            assert "main.py" in summary

        def test_with_directories(self, project_root):
            """Test summary includes directories."""
            scope = TaskScope(directories=["src/", "lib/"])
            enforcer = ScopeEnforcer(project_root, scope)

            summary = enforcer.get_scope_summary()
            assert "Directories:" in summary
            assert "src" in summary

        def test_with_exclusions(self, project_root):
            """Test summary includes exclusions."""
            scope = TaskScope(exclude=["**/test_*"])
            enforcer = ScopeEnforcer(project_root, scope)

            summary = enforcer.get_scope_summary()
            assert "Excluded:" in summary
            assert "test_" in summary


class TestCreateScopeEnforcer:
    """Tests for create_scope_enforcer factory function."""

    def test_creates_enforcer_with_defaults(self, tmp_path):
        """Test creates enforcer with empty scope."""
        enforcer = create_scope_enforcer(tmp_path)

        assert isinstance(enforcer, ScopeEnforcer)
        assert enforcer.project_root == tmp_path.resolve()

    def test_creates_enforcer_with_params(self, tmp_path):
        """Test creates enforcer with specified scope."""
        enforcer = create_scope_enforcer(
            tmp_path,
            files=["main.py"],
            directories=["src/"],
            exclude=["**/test_*"]
        )

        assert "main.py" in enforcer._allowed_files
        assert "src" in enforcer._allowed_dirs
        assert "**/test_*" in enforcer._excluded_patterns
