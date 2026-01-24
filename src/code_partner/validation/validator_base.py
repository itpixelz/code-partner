"""Abstract base class for validators."""

import shutil
import subprocess
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

from ..models.result import ValidationResult


class ValidatorBase(ABC):
    """Base class for all validators."""

    name: str = "base"
    command: str = ""  # The executable name

    def __init__(self, working_dir: Path, args: Optional[list[str]] = None):
        self.working_dir = working_dir
        self.args = args or []

    @abstractmethod
    def run(self, scope_files: Optional[list[str]] = None) -> ValidationResult:
        """Execute the validation and return results."""
        pass

    @abstractmethod
    def parse_errors(self, output: str) -> list[str]:
        """Extract error messages from validator output."""
        pass

    def is_available(self) -> bool:
        """Check if this validator is available in the environment."""
        if not self.command:
            return False
        return shutil.which(self.command) is not None

    def _run_command(
        self,
        cmd: list[str],
        timeout: int = 300,
    ) -> tuple[int, str, str]:
        """Run a command and return exit code, stdout, stderr."""
        try:
            result = subprocess.run(
                cmd,
                cwd=self.working_dir,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            return result.returncode, result.stdout, result.stderr
        except subprocess.TimeoutExpired:
            return -1, "", f"Command timed out after {timeout}s"
        except Exception as e:
            return -1, "", str(e)
