"""Programmatic verification of task done_when criteria."""

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

logger = logging.getLogger("code_partner.done_when_verifier")


@dataclass
class VerificationResult:
    """Result of verifying done_when criteria."""
    all_met: bool
    met: list[str] = field(default_factory=list)
    unmet: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


class DoneWhenVerifier:
    """Verifies task done_when criteria programmatically without invoking Claude."""

    def __init__(self, project_root: Path):
        self.project_root = project_root

    def verify(self, task) -> VerificationResult:
        """Verify all done_when criteria for a task.

        Returns VerificationResult with met/unmet/skipped lists.
        Falls back to skipped for criteria it can't parse.
        """
        if not task.done_when:
            return VerificationResult(all_met=False, skipped=["No criteria defined"])

        met = []
        unmet = []
        skipped = []

        for criterion in task.done_when:
            result = self._check_criterion(criterion, task)
            if result is True:
                met.append(criterion)
            elif result is False:
                unmet.append(criterion)
            else:
                # Can't verify programmatically
                skipped.append(criterion)

        # All met if nothing is unmet and nothing is skipped
        all_met = len(unmet) == 0 and len(skipped) == 0 and len(met) > 0

        return VerificationResult(
            all_met=all_met,
            met=met,
            unmet=unmet,
            skipped=skipped,
        )

    def _check_criterion(self, criterion: str, task) -> Optional[bool]:
        """Check a single criterion. Returns True/False/None (can't check)."""
        criterion_lower = criterion.lower()

        # Check for file existence patterns
        file_check = self._check_file_existence(criterion_lower, task)
        if file_check is not None:
            return file_check

        # Check for class/function existence patterns
        code_check = self._check_code_element(criterion_lower, task)
        if code_check is not None:
            return code_check

        # Can't verify this criterion programmatically
        return None

    def _check_file_existence(self, criterion: str, task) -> Optional[bool]:
        """Check if criterion is about file existence."""
        # Patterns like "X file exists", "create X", "X is created"
        ext_group = r'(?:py|ts|js|html|scss|css)'
        file_patterns = [
            rf'(?:file|module)\s+[`"\']?([^\s`"\']+\.{ext_group})[`"\']?'
            rf'\s+(?:exists|is created|created)',
            rf'(?:create|add)\s+[`"\']?([^\s`"\']+\.{ext_group})[`"\']?',
            rf'[`"\']([^\s`"\']+\.{ext_group})[`"\']?\s+(?:exists|is created)',
        ]

        for pattern in file_patterns:
            match = re.search(pattern, criterion, re.IGNORECASE)
            if match:
                file_path = match.group(1)
                return self._file_exists(file_path, task)

        return None

    def _check_code_element(self, criterion: str, task) -> Optional[bool]:
        """Check if criterion is about class/function existence."""
        # Patterns like "X class exists in Y", "define X function"
        class_patterns = [
            r'(?:class|model)\s+[`"\']?(\w+)[`"\']?\s+(?:exists|is defined|defined)',
            r'(?:define|create|add)\s+[`"\']?(\w+)[`"\']?\s+(?:class|model)',
            r'[`"\']?(\w+(?:ViewSet|Serializer|Service|Model|Component|Module))'
            r'[`"\']?\s+(?:class|exists|is defined|created)',
        ]

        for pattern in class_patterns:
            match = re.search(pattern, criterion, re.IGNORECASE)
            if match:
                class_name = match.group(1)
                return self._class_exists(class_name, task)

        # Function patterns
        func_patterns = [
            r'(?:function|method|def)\s+[`"\']?(\w+)[`"\']?\s+(?:exists|is defined)',
            r'(?:define|create|add)\s+[`"\']?(\w+)[`"\']?\s+(?:function|method)',
        ]

        for pattern in func_patterns:
            match = re.search(pattern, criterion, re.IGNORECASE)
            if match:
                func_name = match.group(1)
                return self._function_exists(func_name, task)

        return None

    def _file_exists(self, file_path: str, task) -> bool:
        """Check if a file exists, searching in scope directories."""
        # Try absolute path first
        full_path = self.project_root / file_path
        if full_path.exists():
            return True

        # Search in scope directories
        for directory in task.scope.directories:
            dir_path = self.project_root / directory / file_path
            if dir_path.exists():
                return True

        # Search in scope files
        for scope_file in task.scope.files:
            if scope_file.endswith(file_path) or file_path in scope_file:
                full_path = self.project_root / scope_file
                if full_path.exists():
                    return True

        return False

    def _class_exists(self, class_name: str, task) -> Optional[bool]:
        """Check if a class exists in scope files."""
        return self._pattern_exists_in_scope(
            rf'class\s+{re.escape(class_name)}\b', task
        )

    def _function_exists(self, func_name: str, task) -> Optional[bool]:
        """Check if a function exists in scope files."""
        return self._pattern_exists_in_scope(
            rf'def\s+{re.escape(func_name)}\b', task
        )

    def _pattern_exists_in_scope(self, pattern: str, task) -> Optional[bool]:
        """Search for a regex pattern in all scope files."""
        files_to_check = list(task.scope.files)

        # Also check files in scope directories
        for directory in task.scope.directories:
            dir_path = self.project_root / directory
            if dir_path.exists():
                for ext in ('*.py', '*.ts', '*.js'):
                    files_to_check.extend(
                        str(f.relative_to(self.project_root))
                        for f in dir_path.rglob(ext)
                    )

        if not files_to_check:
            return None

        for file_path in files_to_check:
            full_path = self.project_root / file_path
            if full_path.exists():
                try:
                    content = full_path.read_text()
                    if re.search(pattern, content):
                        return True
                except Exception:
                    continue

        return False
