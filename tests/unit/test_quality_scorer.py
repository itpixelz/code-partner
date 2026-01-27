"""Unit tests for QualityScorer class."""

import pytest

from code_partner.core.quality_scorer import QualityReport, QualityScorer
from code_partner.models.task import Priority, Task, TaskScope, TaskStatus, TaskType


@pytest.fixture
def scorer(tmp_path):
    """Create a QualityScorer with a temporary project root."""
    return QualityScorer(project_root=tmp_path)


@pytest.fixture
def sample_task():
    """Create a sample task for testing."""
    return Task(
        id="test-quality-001",
        type=TaskType.FEATURE,
        status=TaskStatus.IN_PROGRESS,
        priority=Priority.MEDIUM,
        goal="Implement new feature",
        scope=TaskScope(files=["src/feature.py"], directories=["src/"]),
        done_when=["All functions implemented", "Tests pass"],
    )


class TestQualityReport:
    """Tests for QualityReport dataclass."""

    def test_is_acceptable_above_threshold(self):
        """Test that score >= 0.7 is acceptable."""
        report = QualityReport(score=0.8)
        assert report.is_acceptable is True

    def test_is_acceptable_at_threshold(self):
        """Test that score == 0.7 is acceptable."""
        report = QualityReport(score=0.7)
        assert report.is_acceptable is True

    def test_is_not_acceptable_below_threshold(self):
        """Test that score < 0.7 is not acceptable."""
        report = QualityReport(score=0.69)
        assert report.is_acceptable is False

    def test_is_not_acceptable_zero(self):
        """Test that score 0.0 is not acceptable."""
        report = QualityReport(score=0.0)
        assert report.is_acceptable is False

    def test_summary_includes_score(self):
        """Test that summary includes the quality score."""
        report = QualityReport(score=0.85)
        summary = report.summary()
        assert "0.85" in summary

    def test_summary_includes_stubs(self):
        """Test that summary lists stubs found."""
        report = QualityReport(
            score=0.6,
            stubs_found=["file.py: 2x TODO comment"],
        )
        summary = report.summary()
        assert "Stubs found" in summary
        assert "TODO comment" in summary

    def test_summary_includes_syntax_errors(self):
        """Test that summary lists syntax errors."""
        report = QualityReport(
            score=0.5,
            syntax_errors=["file.py:10: invalid syntax"],
        )
        summary = report.summary()
        assert "Syntax errors" in summary

    def test_summary_includes_issues(self):
        """Test that summary lists issues."""
        report = QualityReport(
            score=0.5,
            issues=["file.py: Very few lines of code (2)"],
        )
        summary = report.summary()
        assert "Issues" in summary


class TestScoreTaskOutput:
    """Tests for QualityScorer.score_task_output."""

    def test_no_changed_files_returns_half(self, scorer, sample_task):
        """Test that no changed files returns score 0.5."""
        report = scorer.score_task_output(sample_task, changed_files=[])
        assert report.score == 0.5
        assert "No files were modified" in report.issues

    def test_valid_python_file_scores_high(self, scorer, sample_task, tmp_path):
        """Test that a clean Python file scores high."""
        py_file = tmp_path / "clean.py"
        py_file.write_text(
            "def greet(name: str) -> str:\n"
            "    return f'Hello, {name}!'\n"
            "\n"
            "def farewell(name: str) -> str:\n"
            "    return f'Goodbye, {name}!'\n"
        )
        report = scorer.score_task_output(sample_task, changed_files=["clean.py"])
        assert report.score >= 0.9
        assert report.stubs_found == []
        assert report.syntax_errors == []

    def test_file_with_syntax_error_deducts_score(self, scorer, sample_task, tmp_path):
        """Test that syntax errors lower the score."""
        py_file = tmp_path / "broken.py"
        py_file.write_text("def bad(\n  x = \n")
        report = scorer.score_task_output(sample_task, changed_files=["broken.py"])
        assert len(report.syntax_errors) > 0
        assert report.score < 1.0

    def test_file_with_stubs_deducts_score(self, scorer, sample_task, tmp_path):
        """Test that stubs lower the score."""
        py_file = tmp_path / "stubby.py"
        py_file.write_text(
            "def func_a():\n"
            "    pass\n"
            "\n"
            "def func_b():\n"
            "    pass\n"
            "\n"
            "def func_c():\n"
            "    return 42\n"
        )
        report = scorer.score_task_output(sample_task, changed_files=["stubby.py"])
        # 2/3 functions are pass-only (>30%), so stubs should be flagged
        assert len(report.stubs_found) > 0
        assert report.score < 1.0

    def test_nonexistent_file_is_skipped(self, scorer, sample_task):
        """Test that nonexistent files are gracefully skipped."""
        report = scorer.score_task_output(
            sample_task, changed_files=["nonexistent.py"]
        )
        assert report.stubs_found == []
        assert report.syntax_errors == []

    def test_few_lines_adds_issue(self, scorer, sample_task, tmp_path):
        """Test that a file with very few code lines generates an issue."""
        py_file = tmp_path / "tiny.py"
        py_file.write_text("x = 1\n")
        report = scorer.score_task_output(sample_task, changed_files=["tiny.py"])
        assert any("Very few lines" in issue for issue in report.issues)

    def test_done_when_completeness(self, scorer, tmp_path):
        """Test completeness ratio calculation with done_when criteria."""
        py_file = tmp_path / "feature.py"
        py_file.write_text(
            "def main():\n"
            "    return True\n"
            "\n"
            "class Feature:\n"
            "    pass_through = True\n"
        )
        task = Task(
            id="completeness-test",
            type=TaskType.FEATURE,
            goal="Implement feature",
            done_when=["Criterion 1", "Criterion 2", "Criterion 3", "Criterion 4"],
        )
        report = scorer.score_task_output(task, changed_files=["feature.py"])
        assert report.completeness_ratio <= 1.0


class TestCheckStubs:
    """Tests for QualityScorer._check_stubs."""

    def test_detects_pass_statements_above_threshold(self, scorer):
        """Test that pass statements are flagged when >30% of functions are stubs."""
        content = (
            "def func_a():\n"
            "    pass\n"
            "\n"
            "def func_b():\n"
            "    pass\n"
            "\n"
            "def func_c():\n"
            "    return 1\n"
        )
        stubs = scorer._check_stubs(content, "test.py", ".py")
        assert len(stubs) > 0
        assert "pass statement" in stubs[0].lower() or "pass" in stubs[0].lower()

    def test_ignores_pass_below_threshold(self, scorer):
        """Test that pass statements are not flagged when <= 30% of functions."""
        content = (
            "def func_a():\n"
            "    pass\n"
            "\n"
            "def func_b():\n"
            "    return 1\n"
            "\n"
            "def func_c():\n"
            "    return 2\n"
            "\n"
            "def func_d():\n"
            "    return 3\n"
        )
        stubs = scorer._check_stubs(content, "test.py", ".py")
        # 1/4 = 25%, below 30% threshold
        pass_stubs = [s for s in stubs if "pass" in s.lower() and "pass statement" in s.lower()]
        assert len(pass_stubs) == 0

    def test_detects_todo_comments(self, scorer):
        """Test that TODO comments are detected in Python files."""
        content = "def func():\n    # TODO implement this\n    return None\n"
        stubs = scorer._check_stubs(content, "test.py", ".py")
        assert any("TODO" in s for s in stubs)

    def test_detects_fixme_comments(self, scorer):
        """Test that FIXME comments are detected in Python files."""
        content = "def func():\n    # FIXME broken logic\n    return None\n"
        stubs = scorer._check_stubs(content, "test.py", ".py")
        assert any("FIXME" in s for s in stubs)

    def test_detects_not_implemented_error(self, scorer):
        """Test that NotImplementedError is detected in Python files."""
        content = "def func():\n    raise NotImplementedError('todo')\n"
        stubs = scorer._check_stubs(content, "test.py", ".py")
        assert any("NotImplementedError" in s for s in stubs)

    def test_detects_ellipsis(self, scorer):
        """Test that ellipsis stubs are detected in Python files."""
        content = "def func():\n    ...\n"
        stubs = scorer._check_stubs(content, "test.py", ".py")
        assert any("Ellipsis" in s for s in stubs)

    def test_detects_ts_not_implemented(self, scorer):
        """Test that 'not implemented' error is detected in TS files."""
        content = "function doSomething() { throw new Error('not implemented'); }"
        stubs = scorer._check_stubs(content, "test.ts", ".ts")
        assert any("not implemented" in s.lower() or "Not implemented" in s for s in stubs)

    def test_detects_ts_todo_console_log(self, scorer):
        """Test that TODO console.log is detected in TS files."""
        content = "function doSomething() { console.log('TODO: finish this'); }"
        stubs = scorer._check_stubs(content, "test.ts", ".ts")
        assert any("TODO" in s for s in stubs)

    def test_detects_ts_alert(self, scorer):
        """Test that alert() calls are detected in TS/JS files."""
        content = "function show() { alert('test'); }"
        stubs = scorer._check_stubs(content, "test.js", ".js")
        assert any("alert" in s.lower() for s in stubs)

    def test_unknown_extension_returns_empty(self, scorer):
        """Test that unknown file extensions return no stubs."""
        content = "pass\n# TODO\n"
        stubs = scorer._check_stubs(content, "test.md", ".md")
        assert stubs == []


class TestCheckPythonSyntax:
    """Tests for QualityScorer._check_python_syntax."""

    def test_valid_syntax_returns_none(self, scorer):
        """Test that valid Python returns None."""
        content = "def hello():\n    return 'world'\n"
        result = scorer._check_python_syntax(content, "valid.py")
        assert result is None

    def test_invalid_syntax_returns_error(self, scorer):
        """Test that invalid Python returns an error string."""
        content = "def bad(\n  x = \n"
        result = scorer._check_python_syntax(content, "invalid.py")
        assert result is not None
        assert "invalid.py" in result

    def test_empty_file_is_valid(self, scorer):
        """Test that an empty file has valid syntax."""
        result = scorer._check_python_syntax("", "empty.py")
        assert result is None


class TestGenerateQualityFixPrompt:
    """Tests for QualityScorer.generate_quality_fix_prompt."""

    def test_prompt_includes_stubs(self, scorer):
        """Test that the fix prompt mentions stubs."""
        report = QualityReport(
            score=0.5,
            stubs_found=["file.py: 3x TODO comment"],
        )
        prompt = scorer.generate_quality_fix_prompt(report)
        assert "INCOMPLETE IMPLEMENTATIONS" in prompt
        assert "TODO" in prompt

    def test_prompt_includes_syntax_errors(self, scorer):
        """Test that the fix prompt mentions syntax errors."""
        report = QualityReport(
            score=0.4,
            syntax_errors=["broken.py:5: invalid syntax"],
        )
        prompt = scorer.generate_quality_fix_prompt(report)
        assert "SYNTAX ERRORS" in prompt
        assert "broken.py" in prompt

    def test_prompt_empty_for_clean_report(self, scorer):
        """Test that a clean report generates no prompt content."""
        report = QualityReport(score=1.0)
        prompt = scorer.generate_quality_fix_prompt(report)
        assert prompt == ""

    def test_prompt_includes_both_issues(self, scorer):
        """Test that the prompt includes both stubs and syntax errors."""
        report = QualityReport(
            score=0.3,
            stubs_found=["file.py: 2x pass statement"],
            syntax_errors=["bad.py:1: unexpected EOF"],
        )
        prompt = scorer.generate_quality_fix_prompt(report)
        assert "INCOMPLETE IMPLEMENTATIONS" in prompt
        assert "SYNTAX ERRORS" in prompt
