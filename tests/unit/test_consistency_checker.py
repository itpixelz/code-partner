"""Unit tests for ConsistencyChecker class."""

import pytest

from code_partner.core.consistency_checker import ConsistencyChecker, ConsistencyReport


@pytest.fixture
def checker(tmp_path):
    """Create a ConsistencyChecker with a temporary project root."""
    return ConsistencyChecker(project_root=tmp_path)


class TestConsistencyReport:
    """Tests for ConsistencyReport dataclass."""

    def test_has_issues_with_errors(self):
        """Test has_issues is True when errors exist."""
        report = ConsistencyReport(errors=["Syntax error in file.py"])
        assert report.has_issues is True

    def test_has_issues_with_warnings(self):
        """Test has_issues is True when warnings exist."""
        report = ConsistencyReport(warnings=["Missing import"])
        assert report.has_issues is True

    def test_has_issues_with_both(self):
        """Test has_issues is True when both errors and warnings exist."""
        report = ConsistencyReport(
            errors=["Syntax error"],
            warnings=["Missing import"],
        )
        assert report.has_issues is True

    def test_no_issues_when_clean(self):
        """Test has_issues is False when no errors or warnings."""
        report = ConsistencyReport(checks_run=3)
        assert report.has_issues is False

    def test_summary_includes_check_count(self):
        """Test that summary shows the number of checks run."""
        report = ConsistencyReport(checks_run=4)
        summary = report.summary()
        assert "4 checks run" in summary

    def test_summary_includes_errors(self):
        """Test that summary lists errors."""
        report = ConsistencyReport(
            errors=["Syntax error in main.py:10: unexpected indent"],
            checks_run=1,
        )
        summary = report.summary()
        assert "Syntax error in main.py" in summary


class TestCheckPythonSyntax:
    """Tests for ConsistencyChecker._check_python_syntax."""

    def test_valid_python_passes(self, checker, tmp_path):
        """Test that valid Python files produce no errors."""
        py_file = tmp_path / "valid.py"
        py_file.write_text(
            "def hello():\n"
            "    return 'world'\n"
        )

        report = ConsistencyReport()
        checker._check_python_syntax(["valid.py"], report)

        assert report.errors == []
        assert report.checks_run == 1

    def test_syntax_error_detected(self, checker, tmp_path):
        """Test that syntax errors in Python files are caught."""
        py_file = tmp_path / "broken.py"
        py_file.write_text("def bad(\n  x = \n")

        report = ConsistencyReport()
        checker._check_python_syntax(["broken.py"], report)

        assert len(report.errors) == 1
        assert "Syntax error" in report.errors[0]
        assert "broken.py" in report.errors[0]

    def test_multiple_files_checked(self, checker, tmp_path):
        """Test that multiple Python files are all checked."""
        (tmp_path / "good.py").write_text("x = 1\n")
        (tmp_path / "bad.py").write_text("def (\n")

        report = ConsistencyReport()
        checker._check_python_syntax(["good.py", "bad.py"], report)

        assert len(report.errors) == 1
        assert "bad.py" in report.errors[0]

    def test_nonexistent_file_skipped(self, checker):
        """Test that nonexistent files are gracefully skipped."""
        report = ConsistencyReport()
        checker._check_python_syntax(["nonexistent.py"], report)
        assert report.errors == []


class TestCheckTsImports:
    """Tests for ConsistencyChecker._check_ts_imports."""

    def test_valid_relative_import_passes(self, checker, tmp_path):
        """Test that valid relative imports produce no warnings."""
        (tmp_path / "utils.ts").write_text("export const x = 1;\n")
        (tmp_path / "main.ts").write_text("import { x } from './utils';\n")

        report = ConsistencyReport()
        checker._check_ts_imports(["main.ts"], report)

        assert report.warnings == []

    def test_broken_relative_import_warns(self, checker, tmp_path):
        """Test that broken relative imports produce a warning."""
        (tmp_path / "main.ts").write_text(
            "import { helper } from './nonexistent';\n"
        )

        report = ConsistencyReport()
        checker._check_ts_imports(["main.ts"], report)

        assert len(report.warnings) == 1
        assert "nonexistent" in report.warnings[0]
        assert "not found" in report.warnings[0]

    def test_nonexistent_ts_file_skipped(self, checker):
        """Test that nonexistent TS files are gracefully skipped."""
        report = ConsistencyReport()
        checker._check_ts_imports(["missing.ts"], report)
        assert report.warnings == []

    def test_absolute_import_not_checked(self, checker, tmp_path):
        """Test that absolute imports (non-relative) are not flagged."""
        (tmp_path / "main.ts").write_text(
            "import { Component } from '@angular/core';\n"
        )

        report = ConsistencyReport()
        checker._check_ts_imports(["main.ts"], report)

        assert report.warnings == []


class TestCheckFileReferences:
    """Tests for ConsistencyChecker._check_file_references."""

    def test_existing_file_no_warning(self, checker, tmp_path):
        """Test that existing files produce no warnings."""
        (tmp_path / "app.py").write_text("x = 1\n")

        report = ConsistencyReport()
        checker._check_file_references(["app.py"], report)

        assert report.warnings == []

    def test_missing_file_warns(self, checker):
        """Test that non-existent modified files produce a warning."""
        report = ConsistencyReport()
        checker._check_file_references(["deleted_file.py"], report)

        assert len(report.warnings) == 1
        assert "no longer exists" in report.warnings[0]
        assert "deleted_file.py" in report.warnings[0]

    def test_multiple_missing_files(self, checker):
        """Test warnings for multiple missing files."""
        report = ConsistencyReport()
        checker._check_file_references(["a.py", "b.py"], report)

        assert len(report.warnings) == 2


class TestCheckAll:
    """Tests for ConsistencyChecker.check_all integration."""

    def test_runs_python_checks_for_py_files(self, checker, tmp_path):
        """Test that check_all runs Python syntax and import checks."""
        (tmp_path / "valid.py").write_text("x = 1\n")

        report = checker.check_all(["valid.py"])

        # Should have run: python syntax, python imports, file references
        assert report.checks_run >= 2
        assert report.has_issues is False

    def test_runs_ts_checks_for_ts_files(self, checker, tmp_path):
        """Test that check_all runs TypeScript import checks."""
        (tmp_path / "app.ts").write_text(
            "import { x } from './missing';\n"
        )

        report = checker.check_all(["app.ts"])

        # Should have run: ts imports, file references
        assert report.checks_run >= 1
        assert len(report.warnings) >= 1

    def test_mixed_file_types(self, checker, tmp_path):
        """Test that check_all handles mixed Python and TypeScript files."""
        (tmp_path / "app.py").write_text("def hello(): return 1\n")
        (tmp_path / "main.ts").write_text("const x = 1;\n")

        report = checker.check_all(["app.py", "main.ts"])

        # Should run py syntax + py imports + ts imports + file references
        assert report.checks_run >= 3
        assert report.has_issues is False

    def test_syntax_error_in_check_all(self, checker, tmp_path):
        """Test that check_all catches syntax errors."""
        (tmp_path / "broken.py").write_text("def (\n")

        report = checker.check_all(["broken.py"])

        assert report.has_issues is True
        assert len(report.errors) >= 1
        assert "Syntax error" in report.errors[0]

    def test_empty_file_list(self, checker):
        """Test that check_all with no files runs file reference check only."""
        report = checker.check_all([])

        # Only file references check runs (py/ts checks skipped with no matching files)
        assert report.checks_run == 1
        assert report.has_issues is False

    def test_deleted_files_warn(self, checker):
        """Test that check_all warns about deleted modified files."""
        report = checker.check_all(["gone.py"])

        assert report.has_issues is True
        assert any("no longer exists" in w for w in report.warnings)
