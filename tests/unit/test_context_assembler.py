"""Unit tests for context assembly from completed dependency tasks."""

from typing import Optional

import pytest

from code_partner.core.context_assembler import MAX_CONTEXT_PER_DEP, ContextAssembler
from code_partner.models.task import Task, TaskScope


def _make_task(
    task_id: str,
    depends_on: Optional[list[str]] = None,
    scope_files: Optional[list[str]] = None,
    scope_dirs: Optional[list[str]] = None,
    modified_files: Optional[list[str]] = None,
) -> Task:
    """Helper to create a Task with minimal required fields."""
    task = Task(
        id=task_id,
        type="feature",
        goal=f"Goal for {task_id}",
        scope=TaskScope(
            files=scope_files or [],
            directories=scope_dirs or [],
        ),
        depends_on=depends_on or [],
    )
    if modified_files is not None:
        task.metadata.modified_files = modified_files
    return task


class TestContextAssembler:
    """Tests for ContextAssembler."""

    @pytest.fixture
    def project_root(self, tmp_path):
        """Create a project root directory."""
        return tmp_path

    @pytest.fixture
    def assembler(self, project_root):
        """Create a ContextAssembler instance."""
        return ContextAssembler(project_root)

    def test_gather_dependency_context_no_dependencies(self, assembler):
        """Test gather returns empty string when task has no dependencies."""
        task = _make_task("task-1", depends_on=[])
        result = assembler.gather_dependency_context(task, completed_tasks={})

        assert result == ""

    def test_gather_dependency_context_with_completed_deps(
        self, project_root, assembler
    ):
        """Test gather returns context from completed dependency tasks."""
        # Create a file the dependency task references
        src_file = project_root / "models.py"
        src_file.write_text("class User:\n    name: str\n")

        dep_task = _make_task("dep-1", scope_files=["models.py"])
        current_task = _make_task("task-1", depends_on=["dep-1"])

        result = assembler.gather_dependency_context(
            current_task,
            completed_tasks={"dep-1": dep_task},
        )

        assert "dep-1" in result
        assert "models.py" in result
        assert "class User" in result

    def test_gather_dependency_context_multiple_deps(
        self, project_root, assembler
    ):
        """Test gather with multiple completed dependencies."""
        (project_root / "a.py").write_text("# file a")
        (project_root / "b.py").write_text("# file b")

        dep_a = _make_task("dep-a", scope_files=["a.py"])
        dep_b = _make_task("dep-b", scope_files=["b.py"])
        current = _make_task("task-1", depends_on=["dep-a", "dep-b"])

        result = assembler.gather_dependency_context(
            current,
            completed_tasks={"dep-a": dep_a, "dep-b": dep_b},
        )

        assert "dep-a" in result
        assert "dep-b" in result
        assert "# file a" in result
        assert "# file b" in result

    def test_gather_dependency_context_missing_dep_skipped(self, assembler):
        """Test that dependencies not in completed_tasks are skipped."""
        current = _make_task("task-1", depends_on=["missing-dep"])

        result = assembler.gather_dependency_context(
            current,
            completed_tasks={},
        )

        assert result == ""

    def test_gather_dependency_context_with_failed_task_warnings(
        self, assembler
    ):
        """Test gather includes warnings about failed tasks with overlapping scope."""
        current = _make_task(
            "task-1",
            depends_on=[],
            scope_files=["shared.py"],
        )
        failed = _make_task(
            "failed-1",
            modified_files=["shared.py"],
        )

        result = assembler.gather_dependency_context(
            current,
            completed_tasks={},
            failed_tasks={"failed-1": failed},
        )

        assert "Warnings" in result
        assert "failed-1" in result
        assert "FAILED" in result
        assert "shared.py" in result

    def test_gather_no_warnings_when_no_overlap(self, assembler):
        """Test no warnings when failed tasks do not overlap scope."""
        current = _make_task(
            "task-1",
            depends_on=[],
            scope_files=["my_file.py"],
        )
        failed = _make_task(
            "failed-1",
            modified_files=["other_file.py"],
        )

        result = assembler.gather_dependency_context(
            current,
            completed_tasks={},
            failed_tasks={"failed-1": failed},
        )

        assert result == ""


class TestExtractTaskContext:
    """Tests for _extract_task_context() method."""

    @pytest.fixture
    def project_root(self, tmp_path):
        """Create project root."""
        return tmp_path

    @pytest.fixture
    def assembler(self, project_root):
        """Create assembler instance."""
        return ContextAssembler(project_root)

    def test_reads_scope_files_as_code_blocks(self, project_root, assembler):
        """Test that scope files are formatted as markdown code blocks."""
        (project_root / "utils.py").write_text("def helper():\n    return 42\n")

        task = _make_task("dep-1", scope_files=["utils.py"])

        result = assembler._extract_task_context(task)

        assert "`utils.py`:" in result
        assert "```python" in result
        assert "def helper():" in result
        assert "```" in result

    def test_truncates_large_files(self, project_root, assembler):
        """Test that large files are truncated."""
        large_content = "x" * (MAX_CONTEXT_PER_DEP + 1000)
        (project_root / "big.py").write_text(large_content)

        task = _make_task("dep-1", scope_files=["big.py"])

        result = assembler._extract_task_context(task)

        assert "... (truncated)" in result
        # Result should be significantly smaller than original
        assert len(result) < len(large_content)

    def test_skips_nonexistent_files(self, project_root, assembler):
        """Test that nonexistent files are skipped gracefully."""
        task = _make_task("dep-1", scope_files=["does_not_exist.py"])

        result = assembler._extract_task_context(task)

        assert result == ""

    def test_reads_files_from_scope_directories(self, project_root, assembler):
        """Test that files from scope directories are included."""
        pkg_dir = project_root / "mypackage"
        pkg_dir.mkdir()
        (pkg_dir / "module.py").write_text("# module code\n")

        task = _make_task("dep-1", scope_dirs=["mypackage"])

        result = assembler._extract_task_context(task)

        assert "module.py" in result
        assert "# module code" in result

    def test_empty_scope(self, assembler):
        """Test with empty scope returns empty string."""
        task = _make_task("dep-1")

        result = assembler._extract_task_context(task)

        assert result == ""


class TestExtToLang:
    """Tests for _ext_to_lang() static method."""

    @pytest.mark.parametrize(
        "ext,expected",
        [
            (".py", "python"),
            (".ts", "typescript"),
            (".js", "javascript"),
            (".html", "html"),
            (".scss", "scss"),
            (".css", "css"),
            (".json", "json"),
            (".yaml", "yaml"),
            (".yml", "yaml"),
        ],
    )
    def test_known_extensions(self, ext, expected):
        """Test known file extension mappings."""
        assert ContextAssembler._ext_to_lang(ext) == expected

    def test_unknown_extension(self):
        """Test unknown extension returns empty string."""
        assert ContextAssembler._ext_to_lang(".rs") == ""
        assert ContextAssembler._ext_to_lang(".go") == ""
        assert ContextAssembler._ext_to_lang("") == ""


class TestGetFailureWarnings:
    """Tests for _get_failure_warnings() method."""

    @pytest.fixture
    def assembler(self, tmp_path):
        """Create assembler instance."""
        return ContextAssembler(tmp_path)

    def test_detects_overlapping_modified_files(self, assembler):
        """Test warning generated when failed task modified files in current scope."""
        current = _make_task(
            "task-1",
            scope_files=["shared.py", "other.py"],
        )
        failed = _make_task(
            "failed-1",
            modified_files=["shared.py", "unrelated.py"],
        )

        result = assembler._get_failure_warnings(
            current, {"failed-1": failed}
        )

        assert "failed-1" in result
        assert "shared.py" in result
        assert "unrelated.py" not in result

    def test_detects_overlap_with_directories(self, assembler):
        """Test warning when failed task modified files in scope directories."""
        current = _make_task(
            "task-1",
            scope_dirs=["src/app/"],
        )
        failed = _make_task(
            "failed-1",
            modified_files=["src/app/views.py"],
        )

        result = assembler._get_failure_warnings(
            current, {"failed-1": failed}
        )

        assert "failed-1" in result
        assert "src/app/views.py" in result

    def test_no_warnings_without_overlap(self, assembler):
        """Test no warnings when there is no file overlap."""
        current = _make_task(
            "task-1",
            scope_files=["clean.py"],
        )
        failed = _make_task(
            "failed-1",
            modified_files=["dirty.py"],
        )

        result = assembler._get_failure_warnings(
            current, {"failed-1": failed}
        )

        assert result == ""

    def test_no_warnings_when_no_modified_files(self, assembler):
        """Test no warnings when failed task has no modified_files metadata."""
        current = _make_task(
            "task-1",
            scope_files=["anything.py"],
        )
        # Task with default empty modified_files
        failed = _make_task("failed-1")

        result = assembler._get_failure_warnings(
            current, {"failed-1": failed}
        )

        assert result == ""
