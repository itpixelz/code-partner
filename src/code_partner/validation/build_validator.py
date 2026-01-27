"""Build validation for project-specific build systems."""

import time
from pathlib import Path
from typing import Optional

from ..models.result import ValidationResult
from .validator_base import ValidatorBase


class DjangoBuildValidator(ValidatorBase):
    """Validates Django project configuration with manage.py check."""

    name = "django_check"
    command = "python"

    def __init__(self, working_dir: Path, args: Optional[list[str]] = None):
        super().__init__(working_dir, args)
        if not self.args:
            self.args = ["manage.py", "check"]

    def run(self, scope_files: Optional[list[str]] = None) -> ValidationResult:
        """Run django check command."""
        # Only run if there are Python files in scope
        if scope_files:
            py_files = [f for f in scope_files if f.endswith(".py")]
            if not py_files:
                return ValidationResult(
                    validator_name=self.name,
                    passed=True,
                    output="No Python files in scope for Django check",
                    errors=[],
                    warnings=[],
                    duration_seconds=0.0,
                )

        cmd = [self.command] + self.args

        start_time = time.time()
        exit_code, stdout, stderr = self._run_command(cmd)
        duration = time.time() - start_time

        output = stdout + "\n" + stderr
        passed = exit_code == 0
        errors = self.parse_errors(output) if not passed else []

        return ValidationResult(
            validator_name=self.name,
            passed=passed,
            output=output,
            errors=errors,
            warnings=[],
            duration_seconds=duration,
        )

    def parse_errors(self, output: str) -> list[str]:
        """Parse Django check output for errors."""
        errors = []
        for line in output.split("\n"):
            line = line.strip()
            if line and ("Error" in line or "ERRORS" in line):
                errors.append(line)
        return errors

    def is_available(self) -> bool:
        """Check if manage.py exists."""
        return (self.working_dir / "manage.py").exists()


class AngularBuildValidator(ValidatorBase):
    """Validates Angular project with ng build or tsc --noEmit."""

    name = "angular_build"
    command = "npx"

    def __init__(self, working_dir: Path, args: Optional[list[str]] = None):
        super().__init__(working_dir, args)
        if not self.args:
            self.args = ["tsc", "--noEmit"]

    def run(self, scope_files: Optional[list[str]] = None) -> ValidationResult:
        """Run TypeScript compilation check."""
        if scope_files:
            ts_files = [f for f in scope_files if f.endswith((".ts", ".tsx"))]
            if not ts_files:
                return ValidationResult(
                    validator_name=self.name,
                    passed=True,
                    output="No TypeScript files in scope for build check",
                    errors=[],
                    warnings=[],
                    duration_seconds=0.0,
                )

        cmd = [self.command] + self.args

        start_time = time.time()
        exit_code, stdout, stderr = self._run_command(cmd)
        duration = time.time() - start_time

        output = stdout + "\n" + stderr
        passed = exit_code == 0
        errors = self.parse_errors(output) if not passed else []

        return ValidationResult(
            validator_name=self.name,
            passed=passed,
            output=output,
            errors=errors,
            warnings=[],
            duration_seconds=duration,
        )

    def parse_errors(self, output: str) -> list[str]:
        """Parse TypeScript compiler output for errors."""
        errors = []
        for line in output.split("\n"):
            line = line.strip()
            if "error TS" in line:
                errors.append(line)
        return errors

    def is_available(self) -> bool:
        """Check if angular.json or tsconfig.json exists."""
        return (
            (self.working_dir / "angular.json").exists() or
            (self.working_dir / "tsconfig.json").exists()
        )
