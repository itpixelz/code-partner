"""Unit tests for prompt engine module."""

import pytest

from code_partner.core.prompt_engine import PromptEngine
from code_partner.models.task import Task, TaskScope, TaskType


class TestPromptEngine:
    """Tests for PromptEngine class."""

    @pytest.fixture
    def engine(self):
        """Create PromptEngine instance."""
        return PromptEngine()

    @pytest.fixture
    def fix_task(self):
        """Create a fix task."""
        return Task(
            id="fix-bug-001",
            type=TaskType.FIX,
            goal="Fix the authentication bug",
            scope=TaskScope(
                files=["src/auth.py"],
                directories=["src/"],
                exclude=["**/test_*"]
            ),
            constraints=["Do not change API"],
            done_when=["Tests pass", "No warnings"],
            max_retries=3
        )

    @pytest.fixture
    def feature_task(self):
        """Create a feature task."""
        return Task(
            id="add-feature-001",
            type=TaskType.FEATURE,
            goal="Add user profile page",
            scope=TaskScope(directories=["src/views/"]),
            constraints=[],
            done_when=["Feature works"]
        )

    class TestGeneratePrompt:
        """Tests for generate_prompt method."""

        def test_includes_task_id(self, engine, fix_task):
            """Test prompt includes task ID."""
            prompt = engine.generate_prompt(fix_task)
            assert "fix-bug-001" in prompt

        def test_includes_task_type(self, engine, fix_task):
            """Test prompt includes task type."""
            prompt = engine.generate_prompt(fix_task)
            assert "fix" in prompt.lower()

        def test_includes_goal(self, engine, fix_task):
            """Test prompt includes goal."""
            prompt = engine.generate_prompt(fix_task)
            assert "Fix the authentication bug" in prompt

        def test_includes_scope_files(self, engine, fix_task):
            """Test prompt includes scope files."""
            prompt = engine.generate_prompt(fix_task)
            assert "src/auth.py" in prompt

        def test_includes_scope_directories(self, engine, fix_task):
            """Test prompt includes scope directories."""
            prompt = engine.generate_prompt(fix_task)
            assert "src/" in prompt

        def test_includes_constraints(self, engine, fix_task):
            """Test prompt includes constraints."""
            prompt = engine.generate_prompt(fix_task)
            assert "Do not change API" in prompt

        def test_includes_done_when(self, engine, fix_task):
            """Test prompt includes success criteria."""
            prompt = engine.generate_prompt(fix_task)
            assert "Tests pass" in prompt
            assert "No warnings" in prompt

        def test_includes_type_instructions_fix(self, engine, fix_task):
            """Test prompt includes fix-specific instructions."""
            prompt = engine.generate_prompt(fix_task)
            assert "bug" in prompt.lower() or "error" in prompt.lower()

        def test_includes_type_instructions_feature(self, engine, feature_task):
            """Test prompt includes feature-specific instructions."""
            prompt = engine.generate_prompt(feature_task)
            assert "feature" in prompt.lower() or "implement" in prompt.lower()

        def test_includes_important_rules(self, engine, fix_task):
            """Test prompt includes important rules."""
            prompt = engine.generate_prompt(fix_task)
            assert "autonomously" in prompt.lower()
            assert "scope" in prompt.lower()

        def test_empty_scope_files(self, engine):
            """Test prompt with no specific scope files."""
            task = Task(
                id="task-1",
                type=TaskType.FIX,
                goal="Test",
                scope=TaskScope()
            )
            prompt = engine.generate_prompt(task)
            assert "No specific scope" in prompt or "restriction" in prompt.lower()

        def test_empty_constraints(self, engine):
            """Test prompt with no constraints."""
            task = Task(
                id="task-1",
                type=TaskType.FIX,
                goal="Test",
                constraints=[]
            )
            prompt = engine.generate_prompt(task)
            assert "No specific constraints" in prompt

        def test_empty_done_when(self, engine):
            """Test prompt with no success criteria."""
            task = Task(
                id="task-1",
                type=TaskType.FIX,
                goal="Test",
                done_when=[]
            )
            prompt = engine.generate_prompt(task)
            assert "No specific success criteria" in prompt

    class TestGenerateRetryPrompt:
        """Tests for generate_retry_prompt method."""

        def test_includes_attempt_number(self, engine, fix_task):
            """Test retry prompt includes attempt number."""
            prompt = engine.generate_retry_prompt(fix_task, "Error", 2)
            assert "2" in prompt
            assert "3" in prompt  # max_retries

        def test_includes_error_message(self, engine, fix_task):
            """Test retry prompt includes error message."""
            error = "AssertionError: expected 1, got 2"
            prompt = engine.generate_retry_prompt(fix_task, error, 1)
            assert "AssertionError" in prompt

        def test_truncates_long_error(self, engine, fix_task):
            """Test retry prompt truncates very long errors."""
            long_error = "x" * 5000
            prompt = engine.generate_retry_prompt(fix_task, long_error, 1)
            # Error should be truncated to 2000 chars
            assert len(prompt) < len(long_error) + 2000

        def test_includes_base_prompt(self, engine, fix_task):
            """Test retry prompt includes base task info."""
            prompt = engine.generate_retry_prompt(fix_task, "Error", 1)
            assert fix_task.id in prompt
            assert fix_task.goal in prompt

    class TestGenerateValidationFixPrompt:
        """Tests for generate_validation_fix_prompt method."""

        def test_includes_validation_errors(self, engine, fix_task):
            """Test validation fix prompt includes errors."""
            errors = ["E501: line too long", "F401: unused import"]
            prompt = engine.generate_validation_fix_prompt(fix_task, errors, 1)

            assert "E501" in prompt
            assert "F401" in prompt

        def test_limits_error_count(self, engine, fix_task):
            """Test validation fix prompt limits errors to 20."""
            errors = [f"Error {i}" for i in range(30)]
            prompt = engine.generate_validation_fix_prompt(fix_task, errors, 1)

            # First 20 errors should be present
            assert "Error 0" in prompt
            assert "Error 19" in prompt
            # Error 20+ should not be present
            assert "Error 20" not in prompt

        def test_includes_focus_instruction(self, engine, fix_task):
            """Test validation fix prompt includes focus instruction."""
            prompt = engine.generate_validation_fix_prompt(fix_task, ["error"], 1)
            assert "only" in prompt.lower() or "specific" in prompt.lower()

    class TestGenerateSmartRetryPrompt:
        """Tests for generate_smart_retry_prompt method."""

        def test_test_failure_analysis(self, engine, fix_task):
            """Test smart retry identifies test failures."""
            error = "FAILED test_login.py::test_auth - AssertionError"
            prompt = engine.generate_smart_retry_prompt(fix_task, error, 1)

            assert "Test Failure" in prompt or "test" in prompt.lower()

        def test_syntax_error_analysis(self, engine, fix_task):
            """Test smart retry identifies syntax errors."""
            error = "SyntaxError: invalid syntax at line 10"
            prompt = engine.generate_smart_retry_prompt(fix_task, error, 1)

            assert "Syntax" in prompt

        def test_import_error_analysis(self, engine, fix_task):
            """Test smart retry identifies import errors."""
            error = "ImportError: No module named 'missing'"
            prompt = engine.generate_smart_retry_prompt(fix_task, error, 1)

            assert "Import" in prompt

        def test_type_error_analysis(self, engine, fix_task):
            """Test smart retry identifies type errors."""
            error = "TypeError: expected str, got int"
            prompt = engine.generate_smart_retry_prompt(fix_task, error, 1)

            assert "Type" in prompt

        def test_attribute_error_analysis(self, engine, fix_task):
            """Test smart retry identifies attribute errors."""
            error = "AttributeError: 'NoneType' has no attribute 'foo'"
            prompt = engine.generate_smart_retry_prompt(fix_task, error, 1)

            assert "Attribute" in prompt

        def test_lint_error_analysis(self, engine, fix_task):
            """Test smart retry identifies lint errors."""
            error = "E501 line too long (150 > 100)"
            prompt = engine.generate_smart_retry_prompt(fix_task, error, 1)

            assert "Lint" in prompt

        def test_scope_violation_analysis(self, engine, fix_task):
            """Test smart retry identifies scope violations."""
            error = "Out-of-scope modifications detected"
            prompt = engine.generate_smart_retry_prompt(fix_task, error, 1)

            assert "Scope" in prompt

        def test_includes_action_items(self, engine, fix_task):
            """Test smart retry includes action items."""
            error = "SyntaxError: invalid syntax"
            prompt = engine.generate_smart_retry_prompt(fix_task, error, 1)

            assert "Action" in prompt or "1." in prompt

    class TestAnalyzeError:
        """Tests for _analyze_error method."""

        def test_returns_dict_with_required_keys(self, engine):
            """Test error analysis returns required keys."""
            result = engine._analyze_error("some error")

            assert "type" in result
            assert "guidance" in result
            assert "action_items" in result

        def test_fallback_for_unknown_error(self, engine):
            """Test fallback for unrecognized errors."""
            result = engine._analyze_error("completely unknown error xyz")

            assert result["type"] == "Execution Error"
            assert "guidance" in result

    class TestFormatMethods:
        """Tests for format helper methods."""

        def test_format_scope_with_all_fields(self, engine, fix_task):
            """Test scope formatting with all fields."""
            formatted = engine._format_scope(fix_task)

            assert "src/auth.py" in formatted
            assert "src/" in formatted
            assert "**/test_*" in formatted

        def test_format_constraints_numbered(self, engine, fix_task):
            """Test constraints are numbered."""
            formatted = engine._format_constraints(fix_task)

            assert "1." in formatted
            assert "Do not change API" in formatted

        def test_format_done_when_checklist(self, engine, fix_task):
            """Test done_when formatted as checklist."""
            formatted = engine._format_done_when(fix_task)

            assert "[ ]" in formatted
            assert "Tests pass" in formatted


class TestTypeInstructions:
    """Tests for TYPE_INSTRUCTIONS constant."""

    def test_all_task_types_have_instructions(self):
        """Test all task types have instructions."""
        engine = PromptEngine()

        for task_type in TaskType:
            assert task_type in engine.TYPE_INSTRUCTIONS

    def test_instructions_are_meaningful(self):
        """Test instructions contain meaningful content."""
        engine = PromptEngine()

        for _task_type, instructions in engine.TYPE_INSTRUCTIONS.items():
            assert len(instructions) > 50
            assert "1." in instructions  # Should have numbered steps
