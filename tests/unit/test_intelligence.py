"""Unit tests for intelligence module."""

import pytest
import json
from pathlib import Path
from unittest.mock import patch, MagicMock

from code_partner.core.intelligence import (
    CodeAnalyzer, CodeContext, ErrorClassifier, ErrorAnalysis,
    TaskDecomposer, LearningMemory, IntelligentSupervisor, TaskInsight
)
from code_partner.models.task import Task, TaskType, TaskScope


class TestCodeContext:
    """Tests for CodeContext dataclass."""

    def test_default_values(self):
        """Test default CodeContext values."""
        ctx = CodeContext(file_path="test.py")

        assert ctx.file_path == "test.py"
        assert ctx.imports == []
        assert ctx.classes == []
        assert ctx.functions == []
        assert ctx.line_count == 0
        assert ctx.has_tests is False


class TestCodeAnalyzer:
    """Tests for CodeAnalyzer class."""

    @pytest.fixture
    def analyzer(self, tmp_path):
        """Create CodeAnalyzer instance."""
        return CodeAnalyzer(tmp_path)

    @pytest.fixture
    def python_file(self, tmp_path):
        """Create a sample Python file."""
        code = '''
import os
from pathlib import Path

class MyClass:
    def method(self):
        pass

def my_function():
    pass

def test_something():
    pass
'''
        path = tmp_path / "sample.py"
        path.write_text(code)
        return path

    def test_analyze_file_nonexistent(self, analyzer):
        """Test analyzing nonexistent file."""
        ctx = analyzer.analyze_file("nonexistent.py")

        assert ctx.file_path == "nonexistent.py"
        assert ctx.line_count == 0

    def test_analyze_file_extracts_imports(self, analyzer, python_file):
        """Test extracting imports from file."""
        ctx = analyzer.analyze_file(python_file.name)

        assert "os" in ctx.imports
        assert "pathlib" in ctx.imports or "Path" in ctx.imports

    def test_analyze_file_extracts_classes(self, analyzer, python_file):
        """Test extracting class names."""
        ctx = analyzer.analyze_file(python_file.name)

        assert "MyClass" in ctx.classes

    def test_analyze_file_extracts_functions(self, analyzer, python_file):
        """Test extracting function names."""
        ctx = analyzer.analyze_file(python_file.name)

        assert "my_function" in ctx.functions
        assert "test_something" in ctx.functions

    def test_analyze_file_detects_tests(self, analyzer, python_file):
        """Test detecting test file/functions."""
        ctx = analyzer.analyze_file(python_file.name)

        assert ctx.has_tests is True

    def test_analyze_file_caches_result(self, analyzer, python_file):
        """Test that results are cached."""
        ctx1 = analyzer.analyze_file(python_file.name)
        ctx2 = analyzer.analyze_file(python_file.name)

        assert ctx1 is ctx2

    def test_find_related_files(self, tmp_path):
        """Test finding related files."""
        # Create a module and its test
        (tmp_path / "tests").mkdir()
        (tmp_path / "auth.py").write_text("class Auth: pass")
        (tmp_path / "tests" / "test_auth.py").write_text("from auth import Auth")

        analyzer = CodeAnalyzer(tmp_path)
        related = analyzer.find_related_files("auth.py")

        assert any("test_auth" in r for r in related)

    def test_get_code_snippet(self, analyzer, python_file):
        """Test getting code snippet around pattern."""
        snippet = analyzer.get_code_snippet(python_file.name, "def my_function", 2)

        assert snippet is not None
        assert "my_function" in snippet


class TestErrorClassifier:
    """Tests for ErrorClassifier class."""

    @pytest.fixture
    def classifier(self):
        """Create ErrorClassifier instance."""
        return ErrorClassifier()

    class TestClassify:
        """Tests for classify method."""

        def test_syntax_error(self):
            """Test classifying syntax errors."""
            classifier = ErrorClassifier()
            error = "SyntaxError: invalid syntax at line 10"

            analysis = classifier.classify(error)

            assert analysis.error_type == "syntax"
            assert analysis.retry_strategy == "targeted"

        def test_import_error(self):
            """Test classifying import errors."""
            classifier = ErrorClassifier()
            error = "ImportError: No module named 'missing'"

            analysis = classifier.classify(error)

            assert analysis.error_type == "import"

        def test_test_failure(self):
            """Test classifying test failures."""
            classifier = ErrorClassifier()
            error = "FAILED test_auth.py - AssertionError: assert 1 == 2"

            analysis = classifier.classify(error)

            assert analysis.error_type == "test_failure"
            assert analysis.retry_strategy == "same"

        def test_type_error(self):
            """Test classifying type errors."""
            classifier = ErrorClassifier()
            error = "TypeError: expected str, got int"

            analysis = classifier.classify(error)

            assert analysis.error_type == "type_error"

        def test_runtime_error(self):
            """Test classifying runtime errors."""
            classifier = ErrorClassifier()

            for error_name in ["RuntimeError", "ValueError", "KeyError"]:
                error = f"{error_name}: something went wrong"
                analysis = classifier.classify(error)
                assert analysis.error_type == "runtime"

        def test_timeout_error(self):
            """Test classifying timeout errors."""
            classifier = ErrorClassifier()
            error = "Operation timed out after 300 seconds"

            analysis = classifier.classify(error)

            assert analysis.error_type == "timeout"
            assert analysis.retry_strategy == "decompose"

        def test_unknown_error(self):
            """Test classifying unknown errors."""
            classifier = ErrorClassifier()
            error = "Something completely unexpected happened"

            analysis = classifier.classify(error)

            assert analysis.error_type == "unknown"
            assert analysis.confidence < 0.5

        def test_extracts_affected_files(self):
            """Test extracting affected file paths."""
            classifier = ErrorClassifier()
            error = '''
            File "src/main.py", line 10
            src/utils.py:25: error
            '''

            analysis = classifier.classify(error)

            assert "src/main.py" in analysis.affected_files or \
                   "src/utils.py" in analysis.affected_files

        def test_extracts_root_cause(self):
            """Test extracting root cause."""
            classifier = ErrorClassifier()
            error = "TypeError: unexpected argument"

            analysis = classifier.classify(error)

            assert "TypeError" in analysis.root_cause


class TestErrorAnalysis:
    """Tests for ErrorAnalysis dataclass."""

    def test_create_analysis(self):
        """Test creating error analysis."""
        analysis = ErrorAnalysis(
            error_type="syntax",
            root_cause="Invalid syntax",
            affected_files=["main.py"],
            suggested_fix="Check syntax",
            retry_strategy="targeted",
            confidence=0.9
        )

        assert analysis.error_type == "syntax"
        assert analysis.confidence == 0.9


class TestTaskDecomposer:
    """Tests for TaskDecomposer class."""

    @pytest.fixture
    def decomposer(self, tmp_path):
        """Create TaskDecomposer instance."""
        analyzer = CodeAnalyzer(tmp_path)
        return TaskDecomposer(analyzer)

    @pytest.fixture
    def simple_task(self):
        """Create a simple task."""
        return Task(
            id="simple",
            type=TaskType.FIX,
            goal="Fix bug",
            scope=TaskScope(files=["one.py"]),
            depends_on=[]
        )

    @pytest.fixture
    def complex_task(self):
        """Create a complex task."""
        return Task(
            id="complex",
            type=TaskType.FEATURE,
            goal="Add authentication system with OAuth support and session management and rate limiting",
            scope=TaskScope(
                files=["auth.py", "session.py", "oauth.py", "rate_limit.py"],
                directories=["src/auth/", "src/middleware/"]
            ),
            depends_on=["dep1", "dep2"]
        )

    class TestAssessComplexity:
        """Tests for assess_complexity method."""

        def test_simple_task(self, decomposer, simple_task):
            """Test simple task assessment."""
            complexity = decomposer.assess_complexity(simple_task)
            assert complexity == "simple"

        def test_complex_task(self, decomposer, complex_task):
            """Test complex task assessment."""
            complexity = decomposer.assess_complexity(complex_task)
            assert complexity == "complex"

        def test_moderate_task(self, decomposer):
            """Test moderate task assessment."""
            task = Task(
                id="moderate",
                type=TaskType.REFACTOR,
                goal="Refactor the user module",
                scope=TaskScope(files=["a.py", "b.py"])
            )
            complexity = decomposer.assess_complexity(task)
            assert complexity in ["simple", "moderate"]

    class TestShouldDecompose:
        """Tests for should_decompose method."""

        def test_simple_no_failures(self, decomposer, simple_task):
            """Test simple task without failures."""
            assert decomposer.should_decompose(simple_task, 0) is False

        def test_complex_with_failure(self, decomposer, complex_task):
            """Test complex task with failure."""
            assert decomposer.should_decompose(complex_task, 1) is True

        def test_moderate_multiple_failures(self, decomposer):
            """Test moderate task with multiple failures."""
            task = Task(
                id="moderate",
                type=TaskType.REFACTOR,
                goal="Refactor module",
                scope=TaskScope(files=["a.py", "b.py", "c.py"])
            )
            # After 2 failures, moderate task should decompose
            assert decomposer.should_decompose(task, 2) is True

    class TestSuggestSubtasks:
        """Tests for suggest_subtasks method."""

        def test_multi_file_decomposition(self, decomposer):
            """Test decomposition of multi-file task."""
            task = Task(
                id="multi",
                type=TaskType.FIX,
                goal="Fix bugs",
                scope=TaskScope(files=["a.py", "b.py", "c.py"])
            )

            subtasks = decomposer.suggest_subtasks(task)

            assert len(subtasks) == 3
            assert subtasks[0]["id"] == "multi-part-1"
            assert "a.py" in subtasks[0]["scope"]["files"]

        def test_subtask_dependencies(self, decomposer):
            """Test subtask dependencies are set correctly."""
            task = Task(
                id="multi",
                type=TaskType.FIX,
                goal="Fix bugs",
                scope=TaskScope(files=["a.py", "b.py"]),
                depends_on=["original-dep"]
            )

            subtasks = decomposer.suggest_subtasks(task)

            # First subtask inherits original dependencies
            assert subtasks[0]["depends_on"] == ["original-dep"]
            # Second subtask depends on first
            assert "multi-part-1" in subtasks[1]["depends_on"]


class TestLearningMemory:
    """Tests for LearningMemory class."""

    @pytest.fixture
    def memory(self, tmp_path):
        """Create LearningMemory instance."""
        return LearningMemory(tmp_path / "memory.json")

    def test_initial_state(self, memory):
        """Test initial memory state."""
        assert memory.data["task_outcomes"] == []
        assert memory.data["error_patterns"] == {}

    def test_record_outcome(self, memory):
        """Test recording task outcome."""
        memory.record_outcome("task-1", "fix", True)

        assert len(memory.data["task_outcomes"]) == 1
        assert memory.data["task_outcomes"][0]["success"] is True

    def test_record_outcome_limits_history(self, memory):
        """Test outcome history is limited."""
        for i in range(150):
            memory.record_outcome(f"task-{i}", "fix", True)

        # Should keep only last 100
        assert len(memory.data["task_outcomes"]) == 100

    def test_record_successful_fix(self, memory):
        """Test recording successful fix approach."""
        memory.record_successful_fix("syntax", "Check indentation")

        assert "syntax" in memory.data["error_patterns"]
        assert "Check indentation" in memory.data["error_patterns"]["syntax"]

    def test_get_success_rate(self, memory):
        """Test calculating success rate."""
        memory.record_outcome("t1", "fix", True)
        memory.record_outcome("t2", "fix", True)
        memory.record_outcome("t3", "fix", False)

        rate = memory.get_success_rate()
        assert 0.66 < rate < 0.67

    def test_get_success_rate_by_type(self, memory):
        """Test success rate filtered by type."""
        memory.record_outcome("t1", "fix", True)
        memory.record_outcome("t2", "fix", True)
        memory.record_outcome("t3", "test", False)

        fix_rate = memory.get_success_rate("fix")
        test_rate = memory.get_success_rate("test")

        assert fix_rate == 1.0
        assert test_rate == 0.0

    def test_get_similar_fixes(self, memory):
        """Test getting similar fixes."""
        memory.record_successful_fix("syntax", "Fix 1")
        memory.record_successful_fix("syntax", "Fix 2")

        fixes = memory.get_similar_fixes("syntax")

        assert "Fix 1" in fixes
        assert "Fix 2" in fixes

    def test_persistence(self, tmp_path):
        """Test memory persists to file."""
        memory_file = tmp_path / "memory.json"
        memory1 = LearningMemory(memory_file)
        memory1.record_outcome("task-1", "fix", True)

        # Load new instance
        memory2 = LearningMemory(memory_file)

        assert len(memory2.data["task_outcomes"]) == 1


class TestIntelligentSupervisor:
    """Tests for IntelligentSupervisor class."""

    @pytest.fixture
    def supervisor(self, tmp_path):
        """Create IntelligentSupervisor instance."""
        return IntelligentSupervisor(tmp_path)

    @pytest.fixture
    def sample_task(self):
        """Create sample task."""
        return Task(
            id="test-task",
            type=TaskType.FIX,
            goal="Fix authentication bug",
            scope=TaskScope(files=["auth.py"])
        )

    def test_analyze_task(self, supervisor, sample_task):
        """Test task analysis."""
        insight = supervisor.analyze_task(sample_task)

        assert isinstance(insight, TaskInsight)
        assert insight.complexity in ["simple", "moderate", "complex"]
        assert insight.recommended_model in ["haiku", "sonnet", "opus"]

    def test_analyze_error(self, supervisor, sample_task):
        """Test error analysis."""
        error = "SyntaxError: invalid syntax"
        analysis = supervisor.analyze_error(error, sample_task, 1)

        assert analysis.error_type == "syntax"

    def test_analyze_error_escalates_strategy(self, supervisor, sample_task):
        """Test strategy escalation with multiple attempts."""
        error = "Test failed"
        analysis = supervisor.analyze_error(error, sample_task, 3)

        # After 3 attempts, should escalate
        assert analysis.retry_strategy in ["targeted", "decompose", "escalate"]

    def test_enhance_prompt(self, supervisor, sample_task):
        """Test prompt enhancement."""
        insight = supervisor.analyze_task(sample_task)
        enhanced = supervisor.enhance_prompt("Original prompt", sample_task, insight)

        # Should add context
        assert len(enhanced) > len("Original prompt")
        assert "Additional Context" in enhanced

    def test_generate_retry_prompt(self, supervisor, sample_task):
        """Test retry prompt generation."""
        error_analysis = ErrorAnalysis(
            error_type="syntax",
            root_cause="Invalid syntax",
            affected_files=["auth.py"],
            suggested_fix="Check syntax",
            retry_strategy="targeted",
            confidence=0.9
        )

        prompt = supervisor.generate_retry_prompt(
            sample_task, error_analysis, "original", 2
        )

        assert sample_task.goal in prompt
        assert "syntax" in prompt.lower()

    def test_record_outcome(self, supervisor, sample_task):
        """Test recording outcome."""
        supervisor.record_outcome(sample_task, True, attempts=1)

        rate = supervisor.memory.get_success_rate()
        assert rate == 1.0
