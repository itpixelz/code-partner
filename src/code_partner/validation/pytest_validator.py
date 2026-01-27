"""Pytest validation implementation."""

import time
from pathlib import Path
from typing import Optional

from ..models.result import ValidationResult
from .validator_base import ValidatorBase


class PytestValidator(ValidatorBase):
    """Runs pytest and captures results."""

    name = "pytest"
    command = "pytest"

    def __init__(self, working_dir: Path, args: Optional[list[str]] = None):
        super().__init__(working_dir, args)
        if not self.args:
            self.args = ["-v", "--tb=short"]

    def run(self, scope_files: Optional[list[str]] = None) -> ValidationResult:
        """Run pytest and return results."""
        cmd = [self.command] + self.args

        # If specific test files are in scope, only run those
        if scope_files:
            test_files = [
                f for f in scope_files
                if "test" in f.lower() and f.endswith(".py")
            ]
            if test_files:
                cmd.extend(test_files)
            else:
                # Scope provided but no test files found - nothing to test
                return ValidationResult(
                    validator_name=self.name,
                    passed=True,
                    output="No test files in scope to run",
                    errors=[],
                    warnings=[],
                    duration_seconds=0.0,
                )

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
        """Extract failed test information from pytest output."""
        errors = []

        for line in output.split("\n"):
            line = line.strip()
            # Capture FAILED and ERROR lines
            if "FAILED" in line or "ERROR" in line or line.startswith("E ") and "assert" in line.lower() or line.startswith("E ") and "Error" in line:
                errors.append(line)

        return errors

    def is_available(self) -> bool:
        """Check if pytest is available."""
        # Try running pytest directly
        exit_code, _, _ = self._run_command([self.command, "--version"])
        return exit_code == 0
