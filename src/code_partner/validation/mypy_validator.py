"""Mypy type checking validation implementation."""

import time
from pathlib import Path
from typing import Optional

from .validator_base import ValidatorBase
from ..models.result import ValidationResult


class MypyValidator(ValidatorBase):
    """Runs mypy type checker and captures results."""

    name = "mypy"
    command = "mypy"

    def __init__(self, working_dir: Path, args: Optional[list[str]] = None):
        super().__init__(working_dir, args)
        if not self.args:
            self.args = ["--ignore-missing-imports"]

    def run(self, scope_files: Optional[list[str]] = None) -> ValidationResult:
        """Run mypy and return results."""
        cmd = [self.command] + self.args

        # Add specific files or default to current dir
        if scope_files:
            py_files = [f for f in scope_files if f.endswith(".py")]
            if py_files:
                cmd.extend(py_files)
            else:
                cmd.append(".")
        else:
            cmd.append(".")

        start_time = time.time()
        exit_code, stdout, stderr = self._run_command(cmd, timeout=600)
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
        """Extract error messages from mypy output."""
        errors = []

        for line in output.split("\n"):
            line = line.strip()
            # Mypy format: path:line: error: message
            if ": error:" in line:
                errors.append(line)
            elif ": note:" in line and "error" in line.lower():
                errors.append(line)

        return errors

    def is_available(self) -> bool:
        """Check if mypy is available."""
        exit_code, _, _ = self._run_command([self.command, "--version"])
        return exit_code == 0
