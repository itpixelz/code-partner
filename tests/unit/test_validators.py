"""Unit tests for validation pipeline and validators."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from code_partner.models.result import ValidationResult
from code_partner.validation.mypy_validator import MypyValidator
from code_partner.validation.pipeline import ValidationPipeline
from code_partner.validation.pytest_validator import PytestValidator
from code_partner.validation.ruff_validator import RuffValidator
from code_partner.validation.validator_base import ValidatorBase


class TestValidatorBase:
    """Tests for ValidatorBase abstract class."""

    def test_is_available_no_command(self):
        """Test is_available returns False when no command."""
        class NoCommandValidator(ValidatorBase):
            name = "no_command"
            command = ""

            def run(self, scope_files=None):
                pass

            def parse_errors(self, output):
                return []

        validator = NoCommandValidator(Path("."))
        assert validator.is_available() is False

    def test_run_command_timeout(self, tmp_path):
        """Test _run_command handles timeout."""
        class TestValidator(ValidatorBase):
            name = "test"
            command = "sleep"

            def run(self, scope_files=None):
                pass

            def parse_errors(self, output):
                return []

        validator = TestValidator(tmp_path)
        # Use a very short timeout
        exit_code, stdout, stderr = validator._run_command(
            ["sleep", "10"],
            timeout=1
        )

        assert exit_code == -1
        assert "timed out" in stderr.lower()


class TestPytestValidator:
    """Tests for PytestValidator."""

    @pytest.fixture
    def validator(self, tmp_path):
        """Create PytestValidator instance."""
        return PytestValidator(tmp_path)

    def test_default_args(self, validator):
        """Test default pytest arguments."""
        assert "-v" in validator.args
        assert "--tb=short" in validator.args

    def test_custom_args(self, tmp_path):
        """Test custom pytest arguments."""
        validator = PytestValidator(tmp_path, args=["--cov"])
        assert "--cov" in validator.args

    def test_parse_errors_failed(self, validator):
        """Test parsing FAILED lines."""
        output = """
        test_example.py::test_one PASSED
        test_example.py::test_two FAILED
        E       AssertionError: assert 1 == 2
        """
        errors = validator.parse_errors(output)

        assert len(errors) >= 1
        assert any("FAILED" in e for e in errors)

    def test_parse_errors_assertion(self, validator):
        """Test parsing assertion errors."""
        output = """
        E       assert response.status == 200
        E       AssertionError
        """
        errors = validator.parse_errors(output)

        assert len(errors) >= 1

    def test_parse_errors_exception(self, validator):
        """Test parsing exception errors."""
        output = """
        E       TypeError: expected str, got int
        E       RuntimeError: connection failed
        """
        errors = validator.parse_errors(output)

        assert len(errors) >= 1

    def test_run_filters_test_files(self, validator):
        """Test that run filters to test files only."""
        with patch.object(validator, '_run_command') as mock_run:
            mock_run.return_value = (0, "all passed", "")

            validator.run(scope_files=[
                "src/main.py",
                "tests/test_main.py",
                "README.md"
            ])

            call_args = mock_run.call_args[0][0]
            # Should only include test file
            assert "tests/test_main.py" in call_args
            assert "src/main.py" not in call_args
            assert "README.md" not in call_args


class TestRuffValidator:
    """Tests for RuffValidator."""

    @pytest.fixture
    def validator(self, tmp_path):
        """Create RuffValidator instance."""
        return RuffValidator(tmp_path)

    def test_default_args(self, validator):
        """Test default ruff arguments."""
        assert "check" in validator.args

    def test_parse_errors(self, validator):
        """Test parsing ruff error output."""
        output = """
        src/main.py:10:1: E501 Line too long (120 > 100 characters)
        src/main.py:15:1: F401 'os' imported but unused
        Found 2 errors
        """
        errors = validator.parse_errors(output)

        assert len(errors) == 2
        assert any("E501" in e for e in errors)
        assert any("F401" in e for e in errors)

    def test_parse_errors_skips_summary(self, validator):
        """Test that summary lines are skipped."""
        output = """
        src/main.py:10:1: E501 Line too long
        Found 1 error
        All checks passed!
        """
        errors = validator.parse_errors(output)

        # Should not include "Found" or "All checks" lines
        assert not any("Found" in e for e in errors)
        assert not any("All checks" in e for e in errors)

    def test_parse_warnings(self, validator):
        """Test parsing warnings."""
        output = """
        warning: some deprecation warning
        src/main.py:10:1: E501 error
        """
        warnings = validator._parse_warnings(output)

        assert len(warnings) == 1
        assert "warning" in warnings[0].lower()

    def test_run_with_scope_files(self, validator):
        """Test run with specific Python files."""
        with patch.object(validator, '_run_command') as mock_run:
            mock_run.return_value = (0, "", "")

            validator.run(scope_files=["src/a.py", "src/b.py", "README.md"])

            call_args = mock_run.call_args[0][0]
            assert "src/a.py" in call_args
            assert "src/b.py" in call_args
            assert "README.md" not in call_args


class TestMypyValidator:
    """Tests for MypyValidator."""

    @pytest.fixture
    def validator(self, tmp_path):
        """Create MypyValidator instance."""
        return MypyValidator(tmp_path)

    def test_default_args(self, validator):
        """Test default mypy arguments."""
        assert "--ignore-missing-imports" in validator.args

    def test_parse_errors(self, validator):
        """Test parsing mypy error output."""
        output = """
        src/main.py:10: error: Incompatible return type
        src/main.py:15: error: Missing return statement
        src/main.py:20: note: See note about error
        Found 2 errors in 1 file
        """
        errors = validator.parse_errors(output)

        assert len(errors) >= 2
        assert any("Incompatible" in e for e in errors)

    def test_parse_errors_ignores_notes_without_error(self, validator):
        """Test that plain notes are ignored."""
        output = """
        src/main.py:10: error: Type error
        src/main.py:11: note: This is just a note
        """
        errors = validator.parse_errors(output)

        # Only the error line should be included
        assert len(errors) == 1


class TestValidationPipeline:
    """Tests for ValidationPipeline."""

    @pytest.fixture
    def pipeline(self, tmp_path):
        """Create pipeline with mocked validators."""
        return ValidationPipeline(
            working_dir=tmp_path,
            validators=["pytest", "ruff"]
        )

    def test_registers_known_validators(self):
        """Test that known validators are in registry."""
        assert "pytest" in ValidationPipeline.VALIDATOR_REGISTRY
        assert "ruff" in ValidationPipeline.VALIDATOR_REGISTRY
        assert "mypy" in ValidationPipeline.VALIDATOR_REGISTRY

    def test_skips_unknown_validators(self, tmp_path):
        """Test that unknown validators are skipped."""
        pipeline = ValidationPipeline(
            working_dir=tmp_path,
            validators=["unknown_validator"]
        )
        assert len(pipeline._validators) == 0

    def test_run_all_pass(self, tmp_path):
        """Test run when all validators pass."""
        pipeline = ValidationPipeline(tmp_path, validators=[])

        # Add mock validators
        mock_validator1 = MagicMock()
        mock_validator1.name = "mock1"
        mock_validator1.run.return_value = ValidationResult("mock1", True, "", [])

        mock_validator2 = MagicMock()
        mock_validator2.name = "mock2"
        mock_validator2.run.return_value = ValidationResult("mock2", True, "", [])

        pipeline._validators = [mock_validator1, mock_validator2]

        result = pipeline.run()

        assert result.all_passed is True
        assert len(result.results) == 2

    def test_run_with_failure(self, tmp_path):
        """Test run when a validator fails."""
        pipeline = ValidationPipeline(tmp_path, validators=[])

        mock_pass = MagicMock()
        mock_pass.name = "pass"
        mock_pass.run.return_value = ValidationResult("pass", True, "", [])

        mock_fail = MagicMock()
        mock_fail.name = "fail"
        mock_fail.run.return_value = ValidationResult("fail", False, "", ["error"])

        pipeline._validators = [mock_pass, mock_fail]

        result = pipeline.run()

        assert result.all_passed is False
        assert "fail" in result.get_failed_validators()

    def test_run_fail_fast(self, tmp_path):
        """Test fail-fast mode stops on first failure."""
        pipeline = ValidationPipeline(tmp_path, validators=[], fail_fast=True)

        mock_fail = MagicMock()
        mock_fail.name = "fail"
        mock_fail.run.return_value = ValidationResult("fail", False, "", ["error"])

        mock_second = MagicMock()
        mock_second.name = "second"
        mock_second.run.return_value = ValidationResult("second", True, "", [])

        pipeline._validators = [mock_fail, mock_second]

        result = pipeline.run()

        # Second validator should not have been called
        mock_second.run.assert_not_called()
        assert len(result.results) == 1

    def test_generate_summary(self, tmp_path):
        """Test summary generation."""
        pipeline = ValidationPipeline(tmp_path, validators=[])

        results = [
            ValidationResult("pytest", True, "", [], duration_seconds=5.0),
            ValidationResult("ruff", False, "", ["E501"], duration_seconds=2.0),
        ]

        summary = pipeline._generate_summary(results)

        assert "pytest" in summary
        assert "PASS" in summary
        assert "ruff" in summary
        assert "FAIL" in summary
        assert "E501" in summary

    def test_get_available_validators(self, tmp_path):
        """Test getting list of available validators."""
        pipeline = ValidationPipeline(tmp_path, validators=[])

        mock1 = MagicMock()
        mock1.name = "mock1"

        mock2 = MagicMock()
        mock2.name = "mock2"

        pipeline._validators = [mock1, mock2]

        available = pipeline.get_available_validators()
        assert available == ["mock1", "mock2"]

    def test_register_custom_validator(self):
        """Test registering a custom validator."""
        class CustomValidator(ValidatorBase):
            name = "custom"
            command = "custom"

            def run(self, scope_files=None):
                return ValidationResult("custom", True, "", [])

            def parse_errors(self, output):
                return []

        ValidationPipeline.register_validator("custom", CustomValidator)

        assert "custom" in ValidationPipeline.VALIDATOR_REGISTRY

        # Clean up
        del ValidationPipeline.VALIDATOR_REGISTRY["custom"]
