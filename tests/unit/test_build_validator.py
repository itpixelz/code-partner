"""Unit tests for Django and Angular build validators."""

from unittest.mock import patch

import pytest

from code_partner.models.result import ValidationResult
from code_partner.validation.build_validator import (
    AngularBuildValidator,
    DjangoBuildValidator,
)


class TestDjangoBuildValidator:
    """Tests for DjangoBuildValidator."""

    @pytest.fixture
    def validator(self, tmp_path):
        """Create DjangoBuildValidator instance."""
        return DjangoBuildValidator(tmp_path)

    def test_default_args(self, validator):
        """Test default arguments include manage.py check."""
        assert "manage.py" in validator.args
        assert "check" in validator.args

    def test_custom_args(self, tmp_path):
        """Test custom arguments override defaults."""
        validator = DjangoBuildValidator(tmp_path, args=["manage.py", "check", "--deploy"])
        assert "--deploy" in validator.args

    def test_name(self, validator):
        """Test validator name."""
        assert validator.name == "django_check"

    def test_command(self, validator):
        """Test validator command."""
        assert validator.command == "python"

    def test_run_no_py_files_in_scope_returns_passed(self, validator):
        """Test run returns passed when no .py files in scope."""
        result = validator.run(scope_files=["README.md", "style.css", "index.html"])

        assert isinstance(result, ValidationResult)
        assert result.passed is True
        assert result.errors == []
        assert "No Python files" in result.output

    def test_run_calls_run_command_with_correct_cmd(self, validator):
        """Test run calls _run_command with python manage.py check."""
        with patch.object(validator, "_run_command") as mock_run:
            mock_run.return_value = (0, "System check identified no issues.", "")

            validator.run(scope_files=["app/models.py"])

            mock_run.assert_called_once()
            cmd = mock_run.call_args[0][0]
            assert cmd == ["python", "manage.py", "check"]

    def test_run_passing(self, validator):
        """Test run with passing check."""
        with patch.object(validator, "_run_command") as mock_run:
            mock_run.return_value = (0, "System check identified no issues.", "")

            result = validator.run(scope_files=["app/models.py"])

            assert result.passed is True
            assert result.errors == []
            assert result.validator_name == "django_check"

    def test_run_failing(self, validator):
        """Test run with failing check."""
        with patch.object(validator, "_run_command") as mock_run:
            mock_run.return_value = (
                1,
                "SystemCheckError: System check identified some issues:\n"
                "ERRORS:\n"
                "app.Model: (models.E001) Error in model\n",
                "",
            )

            result = validator.run(scope_files=["app/models.py"])

            assert result.passed is False
            assert len(result.errors) > 0

    def test_run_without_scope_files(self, validator):
        """Test run without scope_files runs the full check."""
        with patch.object(validator, "_run_command") as mock_run:
            mock_run.return_value = (0, "No issues.", "")

            result = validator.run()

            mock_run.assert_called_once()
            assert result.passed is True

    def test_parse_errors_extracts_error_lines(self, validator):
        """Test parse_errors extracts lines containing Error or ERRORS."""
        output = (
            "System check identified some issues:\n"
            "ERRORS:\n"
            "app.MyModel: (models.E001) Field Error in model\n"
            "app.OtherModel: (models.E002) Another Error found\n"
            "System check identified 2 issues.\n"
        )

        errors = validator.parse_errors(output)

        assert len(errors) >= 2
        assert any("ERRORS" in e for e in errors)
        assert any("Error" in e for e in errors)

    def test_parse_errors_empty_output(self, validator):
        """Test parse_errors with clean output returns empty list."""
        output = "System check identified no issues.\n"

        errors = validator.parse_errors(output)

        assert errors == []

    def test_is_available_with_manage_py(self, tmp_path):
        """Test is_available returns True when manage.py exists."""
        (tmp_path / "manage.py").write_text("#!/usr/bin/env python\n")

        validator = DjangoBuildValidator(tmp_path)

        assert validator.is_available() is True

    def test_is_available_without_manage_py(self, tmp_path):
        """Test is_available returns False when manage.py does not exist."""
        validator = DjangoBuildValidator(tmp_path)

        assert validator.is_available() is False


class TestAngularBuildValidator:
    """Tests for AngularBuildValidator."""

    @pytest.fixture
    def validator(self, tmp_path):
        """Create AngularBuildValidator instance."""
        return AngularBuildValidator(tmp_path)

    def test_default_args(self, validator):
        """Test default arguments include tsc --noEmit."""
        assert "tsc" in validator.args
        assert "--noEmit" in validator.args

    def test_custom_args(self, tmp_path):
        """Test custom arguments override defaults."""
        validator = AngularBuildValidator(tmp_path, args=["ng", "build", "--prod"])
        assert "ng" in validator.args
        assert "--prod" in validator.args

    def test_name(self, validator):
        """Test validator name."""
        assert validator.name == "angular_build"

    def test_command(self, validator):
        """Test validator command."""
        assert validator.command == "npx"

    def test_run_no_ts_files_in_scope_returns_passed(self, validator):
        """Test run returns passed when no .ts/.tsx files in scope."""
        result = validator.run(scope_files=["README.md", "style.css", "index.html"])

        assert isinstance(result, ValidationResult)
        assert result.passed is True
        assert result.errors == []
        assert "No TypeScript files" in result.output

    def test_run_calls_run_command_with_correct_cmd(self, validator):
        """Test run calls _run_command with npx tsc --noEmit."""
        with patch.object(validator, "_run_command") as mock_run:
            mock_run.return_value = (0, "", "")

            validator.run(scope_files=["src/app.ts"])

            mock_run.assert_called_once()
            cmd = mock_run.call_args[0][0]
            assert cmd == ["npx", "tsc", "--noEmit"]

    def test_run_passing(self, validator):
        """Test run with passing compilation."""
        with patch.object(validator, "_run_command") as mock_run:
            mock_run.return_value = (0, "", "")

            result = validator.run(scope_files=["src/app.ts"])

            assert result.passed is True
            assert result.errors == []
            assert result.validator_name == "angular_build"

    def test_run_failing(self, validator):
        """Test run with failing compilation."""
        with patch.object(validator, "_run_command") as mock_run:
            mock_run.return_value = (
                1,
                "src/app.ts(10,5): error TS2322: Type 'string' is not assignable to type 'number'.\n",
                "",
            )

            result = validator.run(scope_files=["src/app.ts"])

            assert result.passed is False
            assert len(result.errors) > 0

    def test_run_with_tsx_files(self, validator):
        """Test run triggers build check for .tsx files."""
        with patch.object(validator, "_run_command") as mock_run:
            mock_run.return_value = (0, "", "")

            result = validator.run(scope_files=["src/component.tsx"])

            mock_run.assert_called_once()
            assert result.passed is True

    def test_run_without_scope_files(self, validator):
        """Test run without scope_files runs the full check."""
        with patch.object(validator, "_run_command") as mock_run:
            mock_run.return_value = (0, "", "")

            result = validator.run()

            mock_run.assert_called_once()
            assert result.passed is True

    def test_parse_errors_extracts_error_ts_lines(self, validator):
        """Test parse_errors extracts lines containing 'error TS'."""
        output = (
            "src/app.ts(10,5): error TS2322: Type 'string' is not assignable.\n"
            "src/app.ts(20,3): error TS2345: Argument of type 'number' is not assignable.\n"
            "Found 2 errors in 1 file.\n"
        )

        errors = validator.parse_errors(output)

        assert len(errors) == 2
        assert all("error TS" in e for e in errors)

    def test_parse_errors_ignores_non_error_lines(self, validator):
        """Test parse_errors ignores summary and warning lines."""
        output = (
            "warning TS6059: some warning\n"
            "src/app.ts(10,5): error TS2322: Type error\n"
            "Found 1 error.\n"
        )

        errors = validator.parse_errors(output)

        assert len(errors) == 1
        assert "TS2322" in errors[0]

    def test_parse_errors_empty_output(self, validator):
        """Test parse_errors with clean output returns empty list."""
        errors = validator.parse_errors("")

        assert errors == []

    def test_is_available_with_angular_json(self, tmp_path):
        """Test is_available returns True when angular.json exists."""
        (tmp_path / "angular.json").write_text("{}\n")

        validator = AngularBuildValidator(tmp_path)

        assert validator.is_available() is True

    def test_is_available_with_tsconfig_json(self, tmp_path):
        """Test is_available returns True when tsconfig.json exists."""
        (tmp_path / "tsconfig.json").write_text("{}\n")

        validator = AngularBuildValidator(tmp_path)

        assert validator.is_available() is True

    def test_is_available_with_both(self, tmp_path):
        """Test is_available returns True when both config files exist."""
        (tmp_path / "angular.json").write_text("{}\n")
        (tmp_path / "tsconfig.json").write_text("{}\n")

        validator = AngularBuildValidator(tmp_path)

        assert validator.is_available() is True

    def test_is_available_without_config(self, tmp_path):
        """Test is_available returns False when no config files exist."""
        validator = AngularBuildValidator(tmp_path)

        assert validator.is_available() is False
