"""Ruff linting validation implementation."""

import time
from pathlib import Path
from typing import Optional

from ..models.result import ValidationResult
from .validator_base import ValidatorBase


class RuffValidator(ValidatorBase):
    """Runs ruff linter and captures results."""

    name = "ruff"
    command = "ruff"

    def __init__(self, working_dir: Path, args: Optional[list[str]] = None):
        super().__init__(working_dir, args)
        if not self.args:
            self.args = ["check"]

    def run(self, scope_files: Optional[list[str]] = None) -> ValidationResult:
        """Run ruff and return results."""
        cmd = [self.command] + self.args

        # Add specific files or default to current dir
        if scope_files:
            py_files = [f for f in scope_files if f.endswith(".py")]
            if py_files:
                cmd.extend(py_files)
            else:
                # No .py files in scope - nothing to lint
                return ValidationResult(
                    validator_name=self.name,
                    passed=True,
                    output="No Python files in scope to lint",
                    errors=[],
                    warnings=[],
                    duration_seconds=0.0,
                )
        else:
            cmd.append(".")

        start_time = time.time()
        exit_code, stdout, stderr = self._run_command(cmd)
        duration = time.time() - start_time

        output = stdout + "\n" + stderr
        passed = exit_code == 0
        errors = self.parse_errors(output) if not passed else []
        warnings = self._parse_warnings(output)

        return ValidationResult(
            validator_name=self.name,
            passed=passed,
            output=output,
            errors=errors,
            warnings=warnings,
            duration_seconds=duration,
        )

    def parse_errors(self, output: str) -> list[str]:
        """Extract error messages from ruff output."""
        errors = []

        for line in output.split("\n"):
            line = line.strip()
            # Ruff format: path:line:col: CODE message
            if line and ":" in line:
                # Skip summary lines
                if line.startswith("Found") or line.startswith("All"):
                    continue
                # Only include lines with error codes
                parts = line.split(":")
                if len(parts) >= 4:
                    errors.append(line)

        return errors

    def _parse_warnings(self, output: str) -> list[str]:
        """Extract warnings from ruff output."""
        warnings = []
        for line in output.split("\n"):
            if "warning" in line.lower():
                warnings.append(line.strip())
        return warnings

    def is_available(self) -> bool:
        """Check if ruff is available."""
        exit_code, _, _ = self._run_command([self.command, "--version"])
        return exit_code == 0
