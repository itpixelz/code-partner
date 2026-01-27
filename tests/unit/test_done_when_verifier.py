"""Unit tests for DoneWhenVerifier class."""

import pytest

from code_partner.core.done_when_verifier import DoneWhenVerifier, VerificationResult
from code_partner.models.task import Priority, Task, TaskScope, TaskStatus, TaskType


@pytest.fixture
def verifier(tmp_path):
    """Create a DoneWhenVerifier with a temporary project root."""
    return DoneWhenVerifier(project_root=tmp_path)


@pytest.fixture
def sample_task(tmp_path):
    """Create a sample task with scope pointing to tmp_path structure."""
    return Task(
        id="verify-task-001",
        type=TaskType.FEATURE,
        status=TaskStatus.IN_PROGRESS,
        priority=Priority.MEDIUM,
        goal="Implement the auth module",
        scope=TaskScope(
            files=["src/auth.py"],
            directories=["src/"],
        ),
        done_when=["file src/auth.py exists", "class AuthService exists"],
    )


class TestVerificationResult:
    """Tests for the VerificationResult dataclass."""

    def test_all_met_when_everything_met(self):
        """Test all_met is True when all criteria are met."""
        result = VerificationResult(
            all_met=True,
            met=["criterion 1", "criterion 2"],
            unmet=[],
            skipped=[],
        )
        assert result.all_met is True

    def test_all_met_false_when_unmet_exists(self):
        """Test all_met is False when there are unmet criteria."""
        result = VerificationResult(
            all_met=False,
            met=["criterion 1"],
            unmet=["criterion 2"],
            skipped=[],
        )
        assert result.all_met is False

    def test_all_met_false_when_skipped_exists(self):
        """Test all_met is False when there are skipped criteria."""
        result = VerificationResult(
            all_met=False,
            met=["criterion 1"],
            unmet=[],
            skipped=["criterion 2"],
        )
        assert result.all_met is False

    def test_all_met_false_when_nothing_met(self):
        """Test all_met is False with no met criteria."""
        result = VerificationResult(
            all_met=False,
            met=[],
            unmet=[],
            skipped=["No criteria defined"],
        )
        assert result.all_met is False


class TestVerifyNoDoneWhen:
    """Tests for verify() with no done_when criteria."""

    def test_no_done_when_returns_not_all_met(self, verifier):
        """Test that a task with no done_when criteria returns all_met=False."""
        task = Task(
            id="no-criteria-task",
            type=TaskType.FIX,
            goal="Fix something",
            done_when=[],
        )
        result = verifier.verify(task)
        assert result.all_met is False
        assert "No criteria defined" in result.skipped


class TestCheckFileExistence:
    """Tests for DoneWhenVerifier._check_file_existence."""

    def test_detects_file_exists_pattern(self, verifier, tmp_path):
        """Test detection of 'file X exists' pattern."""
        # Create the file
        src_dir = tmp_path / "src"
        src_dir.mkdir()
        (src_dir / "auth.py").write_text("class Auth: pass\n")

        task = Task(
            id="file-check-001",
            type=TaskType.FEATURE,
            goal="Create auth",
            scope=TaskScope(files=["src/auth.py"], directories=["src/"]),
            done_when=["file src/auth.py exists"],
        )
        result = verifier.verify(task)
        assert "file src/auth.py exists" in result.met

    def test_detects_create_pattern(self, verifier, tmp_path):
        """Test detection of 'create X' pattern."""
        src_dir = tmp_path / "src"
        src_dir.mkdir()
        (src_dir / "utils.py").write_text("def helper(): pass\n")

        task = Task(
            id="file-check-002",
            type=TaskType.FEATURE,
            goal="Create utils",
            scope=TaskScope(files=[], directories=["src/"]),
            done_when=["create src/utils.py"],
        )
        result = verifier.verify(task)
        assert "create src/utils.py" in result.met

    def test_file_not_found_is_unmet(self, verifier, tmp_path):
        """Test that a missing file results in an unmet criterion."""
        task = Task(
            id="file-check-003",
            type=TaskType.FEATURE,
            goal="Create module",
            scope=TaskScope(files=[], directories=[]),
            done_when=["file src/missing.py exists"],
        )
        result = verifier.verify(task)
        assert "file src/missing.py exists" in result.unmet

    def test_file_found_in_scope_directory(self, verifier, tmp_path):
        """Test that files are searched in scope directories."""
        scope_dir = tmp_path / "lib"
        scope_dir.mkdir()
        (scope_dir / "helper.py").write_text("x = 1\n")

        task = Task(
            id="file-check-004",
            type=TaskType.FEATURE,
            goal="Create helper",
            scope=TaskScope(files=[], directories=["lib/"]),
            done_when=["create helper.py"],
        )
        result = verifier.verify(task)
        assert "create helper.py" in result.met


class TestCheckCodeElement:
    """Tests for DoneWhenVerifier._check_code_element."""

    def test_class_exists_in_scope_files(self, verifier, tmp_path):
        """Test that an existing class is detected in scope files.

        Note: the verifier lowercases the criterion before regex matching,
        so the class name in the source file must be lowercase to match.
        """
        src_dir = tmp_path / "src"
        src_dir.mkdir()
        (src_dir / "service.py").write_text(
            "class authservice:\n"
            "    def authenticate(self):\n"
            "        return True\n"
        )

        task = Task(
            id="code-check-001",
            type=TaskType.FEATURE,
            goal="Create auth service",
            scope=TaskScope(
                files=["src/service.py"],
                directories=[],
            ),
            done_when=["class authservice exists"],
        )
        result = verifier.verify(task)
        assert "class authservice exists" in result.met

    def test_class_not_found_is_unmet(self, verifier, tmp_path):
        """Test that a missing class results in unmet criterion."""
        src_dir = tmp_path / "src"
        src_dir.mkdir()
        (src_dir / "service.py").write_text("def helper(): pass\n")

        task = Task(
            id="code-check-002",
            type=TaskType.FEATURE,
            goal="Create service",
            scope=TaskScope(
                files=["src/service.py"],
                directories=[],
            ),
            done_when=["class myservice is defined"],
        )
        result = verifier.verify(task)
        assert "class myservice is defined" in result.unmet

    def test_function_exists_in_scope_files(self, verifier, tmp_path):
        """Test that an existing function is detected in scope files."""
        src_dir = tmp_path / "src"
        src_dir.mkdir()
        (src_dir / "utils.py").write_text(
            "def calculate_total(items):\n"
            "    return sum(items)\n"
        )

        task = Task(
            id="code-check-003",
            type=TaskType.FEATURE,
            goal="Add calculate_total",
            scope=TaskScope(
                files=["src/utils.py"],
                directories=[],
            ),
            done_when=["function calculate_total exists"],
        )
        result = verifier.verify(task)
        # criterion is lowered: "function calculate_total exists" stays lowercase
        assert "function calculate_total exists" in result.met

    def test_function_not_found_is_unmet(self, verifier, tmp_path):
        """Test that a missing function results in unmet criterion."""
        src_dir = tmp_path / "src"
        src_dir.mkdir()
        (src_dir / "utils.py").write_text("x = 1\n")

        task = Task(
            id="code-check-004",
            type=TaskType.FEATURE,
            goal="Add missing func",
            scope=TaskScope(
                files=["src/utils.py"],
                directories=[],
            ),
            done_when=["function missing_func is defined"],
        )
        result = verifier.verify(task)
        assert "function missing_func is defined" in result.unmet

    def test_class_found_in_scope_directory(self, verifier, tmp_path):
        """Test that classes are found by searching scope directories.

        Note: the verifier lowercases the criterion, so we use a lowercase
        class name in the source to match the lowered regex search.
        """
        src_dir = tmp_path / "src"
        src_dir.mkdir()
        (src_dir / "models.py").write_text(
            "class usermodel:\n    name: str\n"
        )

        task = Task(
            id="code-check-005",
            type=TaskType.FEATURE,
            goal="Add user model",
            scope=TaskScope(
                files=[],
                directories=["src/"],
            ),
            done_when=["class usermodel exists"],
        )
        result = verifier.verify(task)
        assert "class usermodel exists" in result.met


class TestVerifyFullWorkflow:
    """Tests for the full verify() workflow."""

    def test_all_criteria_met(self, verifier, tmp_path):
        """Test all_met is True when every criterion is satisfied.

        Note: the verifier lowercases criterion text before regex matching,
        so class names in source must be lowercase to match.
        """
        src_dir = tmp_path / "src"
        src_dir.mkdir()
        (src_dir / "auth.py").write_text(
            "class authservice:\n"
            "    def login(self): return True\n"
        )

        task = Task(
            id="full-verify-001",
            type=TaskType.FEATURE,
            goal="Build auth",
            scope=TaskScope(files=["src/auth.py"], directories=["src/"]),
            done_when=[
                "file src/auth.py exists",
                "class authservice exists",
            ],
        )
        result = verifier.verify(task)
        assert result.all_met is True
        assert len(result.met) == 2
        assert len(result.unmet) == 0
        assert len(result.skipped) == 0

    def test_mixed_met_and_unmet(self, verifier, tmp_path):
        """Test result with some criteria met and some unmet."""
        src_dir = tmp_path / "src"
        src_dir.mkdir()
        (src_dir / "auth.py").write_text("x = 1\n")

        task = Task(
            id="full-verify-002",
            type=TaskType.FEATURE,
            goal="Build auth",
            scope=TaskScope(files=["src/auth.py"], directories=["src/"]),
            done_when=[
                "file src/auth.py exists",
                "class authservice exists",
            ],
        )
        result = verifier.verify(task)
        assert result.all_met is False
        assert "file src/auth.py exists" in result.met
        assert "class authservice exists" in result.unmet

    def test_unparseable_criteria_are_skipped(self, verifier, tmp_path):
        """Test that unparseable criteria are placed in skipped."""
        task = Task(
            id="full-verify-003",
            type=TaskType.FEATURE,
            goal="Do something",
            scope=TaskScope(files=[], directories=[]),
            done_when=["All tests pass with green output"],
        )
        result = verifier.verify(task)
        assert result.all_met is False
        assert "All tests pass with green output" in result.skipped

    def test_all_met_false_with_only_skipped(self, verifier):
        """Test that all_met is False when all criteria are skipped."""
        task = Task(
            id="full-verify-004",
            type=TaskType.FIX,
            goal="Fix something",
            scope=TaskScope(files=[], directories=[]),
            done_when=[
                "Performance improves by 10%",
                "User experience is smooth",
            ],
        )
        result = verifier.verify(task)
        assert result.all_met is False
        assert len(result.skipped) == 2
