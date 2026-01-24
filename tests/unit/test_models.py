"""Unit tests for data models."""

from datetime import datetime

import pytest

from code_partner.models.exceptions import (
    ClaudeInvocationError,
    ClaudeTimeoutError,
    CodePartnerError,
    SafetyViolationError,
    ScopeViolationError,
    TaskNotFoundError,
    TaskValidationError,
)
from code_partner.models.result import (
    ClaudeResponse,
    ExecutionResult,
    PipelineResult,
    ValidationResult,
)
from code_partner.models.task import (
    Priority,
    SafetyLevel,
    Task,
    TaskMetadata,
    TaskScope,
    TaskStatus,
    TaskType,
)


class TestTaskModel:
    """Tests for Task model."""

    def test_create_minimal_task(self):
        """Test creating a task with minimal required fields."""
        task = Task(
            id="test-task",
            type=TaskType.FIX,
            goal="Fix the bug"
        )

        assert task.id == "test-task"
        assert task.type == TaskType.FIX
        assert task.goal == "Fix the bug"
        assert task.status == TaskStatus.PENDING
        assert task.priority == Priority.MEDIUM
        assert task.safety == SafetyLevel.NEEDS_REVIEW

    def test_create_full_task(self):
        """Test creating a task with all fields."""
        task = Task(
            id="full-task",
            type=TaskType.FEATURE,
            status=TaskStatus.IN_PROGRESS,
            priority=Priority.CRITICAL,
            goal="Add new feature",
            scope=TaskScope(
                files=["src/main.py"],
                directories=["src/"],
                exclude=["**/test_*"]
            ),
            constraints=["Keep it simple"],
            done_when=["Tests pass"],
            validators=["pytest"],
            safety=SafetyLevel.SAFE_AUTO,
            max_retries=5,
            timeout_minutes=60,
            depends_on=["other-task"]
        )

        assert task.id == "full-task"
        assert task.priority == Priority.CRITICAL
        assert len(task.scope.files) == 1
        assert task.max_retries == 5

    def test_task_id_validation_valid(self):
        """Test valid task IDs."""
        valid_ids = ["task-1", "my_task", "task123", "TASK-ABC"]
        for task_id in valid_ids:
            task = Task(id=task_id, type=TaskType.FIX, goal="Test")
            assert task.id == task_id.lower()

    def test_task_id_validation_invalid(self):
        """Test invalid task IDs raise ValueError."""
        with pytest.raises(ValueError):
            Task(id="", type=TaskType.FIX, goal="Test")

        with pytest.raises(ValueError):
            Task(id="task with spaces", type=TaskType.FIX, goal="Test")

    def test_can_start_no_dependencies(self):
        """Test can_start with no dependencies."""
        task = Task(id="task-1", type=TaskType.FIX, goal="Test", depends_on=[])
        assert task.can_start(set()) is True
        assert task.can_start({"other"}) is True

    def test_can_start_with_satisfied_dependencies(self):
        """Test can_start with satisfied dependencies."""
        task = Task(
            id="task-1",
            type=TaskType.FIX,
            goal="Test",
            depends_on=["dep-1", "dep-2"]
        )
        assert task.can_start({"dep-1", "dep-2"}) is True
        assert task.can_start({"dep-1", "dep-2", "dep-3"}) is True

    def test_can_start_with_unsatisfied_dependencies(self):
        """Test can_start with unsatisfied dependencies."""
        task = Task(
            id="task-1",
            type=TaskType.FIX,
            goal="Test",
            depends_on=["dep-1", "dep-2"]
        )
        assert task.can_start(set()) is False
        assert task.can_start({"dep-1"}) is False
        assert task.can_start({"dep-3"}) is False

    def test_increment_attempt(self):
        """Test incrementing attempt counter."""
        task = Task(id="task-1", type=TaskType.FIX, goal="Test")
        assert task.metadata.attempts == 0

        task.increment_attempt()
        assert task.metadata.attempts == 1

        task.increment_attempt("Error message")
        assert task.metadata.attempts == 2
        assert task.metadata.last_error == "Error message"

    def test_add_cost(self):
        """Test adding cost to task."""
        task = Task(id="task-1", type=TaskType.FIX, goal="Test")
        assert task.metadata.total_cost_usd == 0.0

        task.add_cost(0.05)
        assert task.metadata.total_cost_usd == 0.05

        task.add_cost(0.03)
        assert task.metadata.total_cost_usd == 0.08

    def test_add_log(self):
        """Test adding log messages."""
        task = Task(id="task-1", type=TaskType.FIX, goal="Test")
        assert len(task.metadata.execution_logs) == 0

        task.add_log("First log")
        assert len(task.metadata.execution_logs) == 1
        assert "First log" in task.metadata.execution_logs[0]

    def test_task_type_enum(self):
        """Test TaskType enum values."""
        assert TaskType.FIX.value == "fix"
        assert TaskType.FEATURE.value == "feature"
        assert TaskType.REFACTOR.value == "refactor"
        assert TaskType.TEST.value == "test"
        assert TaskType.DOCS.value == "docs"

    def test_task_status_enum(self):
        """Test TaskStatus enum values."""
        assert TaskStatus.PENDING.value == "pending"
        assert TaskStatus.IN_PROGRESS.value == "in_progress"
        assert TaskStatus.COMPLETED.value == "completed"
        assert TaskStatus.FAILED.value == "failed"
        assert TaskStatus.BLOCKED.value == "blocked"
        assert TaskStatus.ESCALATED.value == "escalated"

    def test_priority_enum(self):
        """Test Priority enum values."""
        assert Priority.CRITICAL.value == "critical"
        assert Priority.HIGH.value == "high"
        assert Priority.MEDIUM.value == "medium"
        assert Priority.LOW.value == "low"

    def test_safety_level_enum(self):
        """Test SafetyLevel enum values."""
        assert SafetyLevel.SAFE_AUTO.value == "safe-auto"
        assert SafetyLevel.NEEDS_REVIEW.value == "needs-review"
        assert SafetyLevel.NEEDS_HUMAN.value == "needs-human"


class TestTaskScope:
    """Tests for TaskScope model."""

    def test_default_scope(self):
        """Test default scope values."""
        scope = TaskScope()
        assert scope.files == []
        assert scope.directories == []
        assert scope.exclude == []

    def test_scope_with_values(self):
        """Test scope with specified values."""
        scope = TaskScope(
            files=["a.py", "b.py"],
            directories=["src/"],
            exclude=["test_*"]
        )
        assert len(scope.files) == 2
        assert "src/" in scope.directories


class TestTaskMetadata:
    """Tests for TaskMetadata model."""

    def test_default_metadata(self):
        """Test default metadata values."""
        meta = TaskMetadata()
        assert meta.attempts == 0
        assert meta.last_error is None
        assert meta.assigned_model is None
        assert meta.total_cost_usd == 0.0
        assert isinstance(meta.created_at, datetime)

    def test_metadata_with_values(self):
        """Test metadata with specified values."""
        meta = TaskMetadata(
            attempts=3,
            last_error="Test error",
            assigned_model="sonnet",
            total_cost_usd=0.15
        )
        assert meta.attempts == 3
        assert meta.last_error == "Test error"


class TestClaudeResponse:
    """Tests for ClaudeResponse model."""

    def test_from_json_success(self):
        """Test creating ClaudeResponse from successful JSON."""
        data = {
            "result": "Task completed",
            "is_error": False,
            "total_cost_usd": 0.05,
            "duration_ms": 5000,
            "session_id": "sess-123",
            "num_turns": 3
        }
        response = ClaudeResponse.from_json(data)

        assert response.success is True
        assert response.output == "Task completed"
        assert response.cost_usd == 0.05
        assert response.duration_seconds == 5.0
        assert response.num_turns == 3

    def test_from_json_error(self):
        """Test creating ClaudeResponse from error JSON."""
        data = {
            "result": "",
            "error": "Something went wrong",
            "is_error": True
        }
        response = ClaudeResponse.from_json(data)

        assert response.success is False
        assert response.is_error is True
        assert response.error == "Something went wrong"

    def test_from_error(self):
        """Test creating error response."""
        response = ClaudeResponse.from_error("Test error", duration_seconds=1.5)

        assert response.success is False
        assert response.error == "Test error"
        assert response.duration_seconds == 1.5
        assert response.is_error is True


class TestValidationResult:
    """Tests for ValidationResult model."""

    def test_validation_result_passed(self):
        """Test passed validation result."""
        result = ValidationResult(
            validator_name="pytest",
            passed=True,
            output="All tests passed",
            errors=[],
            duration_seconds=5.0
        )

        assert result.passed is True
        assert len(result.errors) == 0

    def test_validation_result_failed(self):
        """Test failed validation result."""
        result = ValidationResult(
            validator_name="ruff",
            passed=False,
            output="Errors found",
            errors=["E501: line too long", "F401: unused import"],
            warnings=["W503: line break"],
            duration_seconds=2.0
        )

        assert result.passed is False
        assert len(result.errors) == 2
        assert len(result.warnings) == 1


class TestPipelineResult:
    """Tests for PipelineResult model."""

    def test_pipeline_all_passed(self):
        """Test pipeline where all validators passed."""
        results = [
            ValidationResult("pytest", True, "", []),
            ValidationResult("ruff", True, "", [])
        ]
        pipeline = PipelineResult(all_passed=True, results=results)

        assert pipeline.all_passed is True
        assert len(pipeline.get_all_errors()) == 0
        assert len(pipeline.get_failed_validators()) == 0

    def test_pipeline_some_failed(self):
        """Test pipeline with failures."""
        results = [
            ValidationResult("pytest", True, "", []),
            ValidationResult("ruff", False, "", ["E501"]),
            ValidationResult("mypy", False, "", ["type error"])
        ]
        pipeline = PipelineResult(all_passed=False, results=results)

        assert pipeline.all_passed is False
        assert len(pipeline.get_all_errors()) == 2
        assert pipeline.get_failed_validators() == ["ruff", "mypy"]


class TestExecutionResult:
    """Tests for ExecutionResult model."""

    def test_execution_result_completed(self):
        """Test completed execution result."""
        result = ExecutionResult(
            task_id="task-1",
            status=TaskStatus.COMPLETED,
            message="Success",
            attempts=1,
            total_cost_usd=0.05
        )

        assert result.task_id == "task-1"
        assert result.status == TaskStatus.COMPLETED
        assert result.total_cost_usd == 0.05

    def test_execution_result_failed(self):
        """Test failed execution result."""
        result = ExecutionResult(
            task_id="task-1",
            status=TaskStatus.FAILED,
            message="Failed",
            last_error="Error details",
            attempts=3
        )

        assert result.status == TaskStatus.FAILED
        assert result.last_error == "Error details"
        assert result.attempts == 3


class TestExceptions:
    """Tests for custom exceptions."""

    def test_code_partner_error(self):
        """Test base exception."""
        error = CodePartnerError("Test message", {"key": "value"})
        assert str(error) == "Test message"
        assert error.message == "Test message"
        assert error.context == {"key": "value"}

    def test_task_not_found_error(self):
        """Test TaskNotFoundError."""
        error = TaskNotFoundError("task-123")
        assert "task-123" in str(error)
        assert error.task_id == "task-123"

    def test_task_validation_error(self):
        """Test TaskValidationError."""
        error = TaskValidationError("Invalid task", task_id="task-1")
        assert "Invalid task" in str(error)
        assert error.task_id == "task-1"

    def test_claude_invocation_error(self):
        """Test ClaudeInvocationError."""
        error = ClaudeInvocationError(
            "Invocation failed",
            prompt_preview="Test prompt...",
            stderr="Error output",
            exit_code=1
        )
        assert error.exit_code == 1
        assert error.stderr == "Error output"

    def test_claude_timeout_error(self):
        """Test ClaudeTimeoutError."""
        error = ClaudeTimeoutError(300, "test prompt")
        assert "300 seconds" in str(error)
        assert error.timeout_seconds == 300

    def test_safety_violation_error(self):
        """Test SafetyViolationError."""
        error = SafetyViolationError(
            rule="dangerous_command",
            description="rm -rf detected",
            context_snippet="rm -rf /"
        )
        assert "dangerous_command" in str(error)
        assert error.rule == "dangerous_command"

    def test_scope_violation_error(self):
        """Test ScopeViolationError."""
        error = ScopeViolationError(
            file_path="/etc/passwd",
            allowed_scope=["src/"]
        )
        assert "/etc/passwd" in str(error)
        assert error.file_path == "/etc/passwd"
        assert error.allowed_scope == ["src/"]
