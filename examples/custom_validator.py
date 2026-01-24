#!/usr/bin/env python3
"""Example of creating a custom validator.

This example shows how to extend Code Partner with a custom code validator.
Run with: python examples/custom_validator.py
"""

import time
from pathlib import Path
from typing import Optional

from code_partner.validation.validator_base import ValidatorBase
from code_partner.validation.pipeline import ValidationPipeline
from code_partner.models.result import ValidationResult


class BanditValidator(ValidatorBase):
    """
    Custom validator for Bandit security scanner.

    Bandit is a tool designed to find common security issues in Python code.
    Install with: pip install bandit
    """

    name = "bandit"
    command = "bandit"

    def __init__(self, working_dir: Path, args: Optional[list[str]] = None):
        super().__init__(working_dir, args)
        if not self.args:
            # Default: recursive scan, JSON format for parsing
            self.args = ["-r", "-f", "txt", "-ll"]  # -ll = medium and high severity

    def run(self, scope_files: Optional[list[str]] = None) -> ValidationResult:
        """Run bandit security scan."""
        cmd = [self.command] + self.args

        # Add specific files or default to src directory
        if scope_files:
            py_files = [f for f in scope_files if f.endswith(".py")]
            if py_files:
                cmd.extend(py_files)
            else:
                cmd.append(".")
        else:
            cmd.append(".")

        start_time = time.time()
        exit_code, stdout, stderr = self._run_command(cmd, timeout=300)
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
        """Extract security issues from bandit output."""
        errors = []

        for line in output.split("\n"):
            line = line.strip()
            # Bandit format: >> Issue: [B101:assert_used] ...
            if line.startswith(">> Issue:"):
                errors.append(line)
            # Also capture severity lines
            elif "Severity:" in line and "High" in line:
                errors.append(line)

        return errors


class DocstringValidator(ValidatorBase):
    """
    Custom validator to check for missing docstrings.

    This is a simple example that doesn't require external tools.
    """

    name = "docstring"
    command = "python"  # Uses Python itself

    def run(self, scope_files: Optional[list[str]] = None) -> ValidationResult:
        """Check for missing docstrings in Python files."""
        start_time = time.time()
        errors = []

        # Get files to check
        if scope_files:
            files = [Path(f) for f in scope_files if f.endswith(".py")]
        else:
            files = list(self.working_dir.rglob("*.py"))

        for file_path in files:
            if not file_path.exists():
                continue

            try:
                content = file_path.read_text()
                file_errors = self._check_docstrings(file_path, content)
                errors.extend(file_errors)
            except Exception as e:
                errors.append(f"{file_path}: Error reading file: {e}")

        duration = time.time() - start_time
        passed = len(errors) == 0

        return ValidationResult(
            validator_name=self.name,
            passed=passed,
            output="\n".join(errors) if errors else "All files have docstrings",
            errors=errors,
            warnings=[],
            duration_seconds=duration,
        )

    def _check_docstrings(self, file_path: Path, content: str) -> list[str]:
        """Check a single file for missing docstrings."""
        errors = []
        lines = content.split("\n")

        for i, line in enumerate(lines, 1):
            stripped = line.strip()

            # Check class definitions
            if stripped.startswith("class ") and ":" in stripped:
                if not self._has_docstring(lines, i):
                    errors.append(f"{file_path}:{i}: Class missing docstring")

            # Check function definitions (excluding private methods)
            if stripped.startswith("def ") and ":" in stripped:
                func_name = stripped.split("(")[0].replace("def ", "")
                if not func_name.startswith("_"):
                    if not self._has_docstring(lines, i):
                        errors.append(f"{file_path}:{i}: Function '{func_name}' missing docstring")

        return errors

    def _has_docstring(self, lines: list[str], def_line: int) -> bool:
        """Check if the definition at def_line has a docstring."""
        # Look at the next non-empty line after the definition
        for i in range(def_line, min(def_line + 3, len(lines))):
            next_line = lines[i].strip()
            if next_line.startswith('"""') or next_line.startswith("'''"):
                return True
            if next_line and not next_line.endswith(":"):
                break
        return False

    def parse_errors(self, output: str) -> list[str]:
        """Parse errors from output."""
        return [line for line in output.split("\n") if line.strip()]

    def is_available(self) -> bool:
        """This validator is always available (uses Python)."""
        return True


def main():
    """Demonstrate custom validator registration and usage."""
    print("Custom Validator Example")
    print("=" * 50)

    # Create a temporary directory for testing
    import tempfile
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)

        # Create a sample Python file
        sample_file = tmpdir / "sample.py"
        sample_file.write_text('''
class MyClass:
    """This class has a docstring."""

    def documented_method(self):
        """This method is documented."""
        pass

    def undocumented_method(self):
        pass  # No docstring!

def public_function():
    pass  # No docstring!

def _private_function():
    pass  # Private functions are ignored
''')

        print(f"Created sample file: {sample_file}")
        print()

        # Register custom validators
        ValidationPipeline.register_validator("bandit", BanditValidator)
        ValidationPipeline.register_validator("docstring", DocstringValidator)
        print("Registered custom validators: bandit, docstring")
        print()

        # Create pipeline with our custom validator
        pipeline = ValidationPipeline(
            working_dir=tmpdir,
            validators=["docstring"],  # Use our custom validator
        )

        print("Running docstring validator...")
        print("-" * 50)

        result = pipeline.run()

        print(f"All passed: {result.all_passed}")
        print()
        print("Results:")
        for vr in result.results:
            print(f"  {vr.validator_name}: {'PASS' if vr.passed else 'FAIL'}")
            if vr.errors:
                for error in vr.errors:
                    print(f"    - {error}")

        print()
        print("-" * 50)
        print(result.summary)


if __name__ == "__main__":
    main()
