"""Safety guards and dangerous operation blocking."""

import fnmatch
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class SafetyViolation:
    """Represents a detected safety violation."""
    rule: str
    description: str
    severity: str  # "block", "warn"
    context: Optional[str] = None


@dataclass
class SafetyGuards:
    """Implements safety checks for task execution."""

    blocked_patterns: list[str] = field(default_factory=list)

    # Patterns that should never be in prompts or responses
    DANGEROUS_COMMAND_PATTERNS: list[tuple[str, str]] = field(default_factory=lambda: [
        (r"rm\s+-rf\s+/", "Recursive delete from root"),
        (r"rm\s+-rf\s+~", "Recursive delete from home"),
        (r"rm\s+-rf\s+\.\*", "Recursive delete with wildcard"),
        (r"rm\s+-rf\s+\.\.", "Recursive delete parent directory"),
        (r">(>\s*)?/dev/sd", "Writing to disk device"),
        (r"mkfs\.", "Filesystem format command"),
        (r"dd\s+if=.*of=/dev", "Direct disk write"),
        (r"chmod\s+777", "World-writable permissions"),
        (r"chmod\s+-R\s+777", "Recursive world-writable permissions"),
        (r"curl.*\|\s*(ba)?sh", "Piped curl to shell"),
        (r"wget.*\|\s*(ba)?sh", "Piped wget to shell"),
        (r"eval\s*\(", "Dynamic code evaluation"),
    ])

    DANGEROUS_SQL_PATTERNS: list[tuple[str, str]] = field(default_factory=lambda: [
        (r"DROP\s+DATABASE", "Database deletion"),
        (r"DROP\s+TABLE", "Table deletion"),
        (r"TRUNCATE\s+TABLE", "Table truncation"),
        (r"DELETE\s+FROM\s+\w+\s*;", "Unfiltered DELETE"),
        (r"UPDATE\s+\w+\s+SET.*WHERE\s+1\s*=\s*1", "Update all rows"),
    ])

    # File patterns that should never be modified
    PROTECTED_FILE_PATTERNS: list[str] = field(default_factory=lambda: [
        r"\.env$",
        r"\.env\.\w+$",
        r"secrets?\.ya?ml$",
        r"secrets?\.json$",
        r"credentials?\.json$",
        r"credentials?\.ya?ml$",
        r".*\.key$",
        r".*\.pem$",
        r".*_rsa$",
        r".*\.p12$",
        r".*\.pfx$",
        r"\.git/",
        r"\.ssh/",
        r"node_modules/",
        r"__pycache__/",
        r"\.venv/",
        r"venv/",
    ])

    def __post_init__(self) -> None:
        """Compile regex patterns for efficiency."""
        self._dangerous_cmd_re = [
            (re.compile(pattern, re.IGNORECASE), desc)
            for pattern, desc in self.DANGEROUS_COMMAND_PATTERNS
        ]
        self._dangerous_sql_re = [
            (re.compile(pattern, re.IGNORECASE), desc)
            for pattern, desc in self.DANGEROUS_SQL_PATTERNS
        ]
        self._protected_re = [
            re.compile(pattern) for pattern in self.PROTECTED_FILE_PATTERNS
        ]
        # blocked_patterns are glob patterns, not regex - store them as-is
        self._blocked_globs = self.blocked_patterns

    def check_prompt(self, prompt: str) -> list[SafetyViolation]:
        """Check a prompt for dangerous patterns before sending to Claude."""
        violations = []

        # Check command patterns
        for pattern, description in self._dangerous_cmd_re:
            if pattern.search(prompt):
                violations.append(SafetyViolation(
                    rule="dangerous_command",
                    description=f"Prompt contains dangerous command: {description}",
                    severity="block",
                    context=prompt[:200],
                ))

        # Check SQL patterns
        for pattern, description in self._dangerous_sql_re:
            if pattern.search(prompt):
                violations.append(SafetyViolation(
                    rule="dangerous_sql",
                    description=f"Prompt contains dangerous SQL: {description}",
                    severity="warn",  # Warn but don't block SQL
                    context=prompt[:200],
                ))

        return violations

    def check_file_access(self, file_path: Path) -> list[SafetyViolation]:
        """Check if a file should be protected from modification."""
        violations = []
        path_str = str(file_path)

        for pattern in self._protected_re:
            if pattern.search(path_str):
                violations.append(SafetyViolation(
                    rule="protected_file",
                    description=f"Attempted access to protected file: {file_path.name}",
                    severity="block",
                    context=path_str,
                ))
                break  # One violation is enough

        for glob_pattern in self._blocked_globs:
            if fnmatch.fnmatch(path_str, glob_pattern):
                violations.append(SafetyViolation(
                    rule="blocked_pattern",
                    description=f"File matches blocked pattern: {glob_pattern}",
                    severity="block",
                    context=path_str,
                ))
                break

        return violations

    def check_response(self, response: str) -> list[SafetyViolation]:
        """Check Claude's response for dangerous patterns."""
        violations = []

        # Check for dangerous commands in response
        for pattern, description in self._dangerous_cmd_re:
            if pattern.search(response):
                violations.append(SafetyViolation(
                    rule="dangerous_in_response",
                    description=f"Response contains dangerous command: {description}",
                    severity="warn",  # Warn, since response is already done
                    context=response[:200],
                ))

        return violations

    def has_blocking_violations(self, violations: list[SafetyViolation]) -> bool:
        """Check if any violations require blocking."""
        return any(v.severity == "block" for v in violations)

    def format_violations(self, violations: list[SafetyViolation]) -> str:
        """Format violations for logging/display."""
        lines = []
        for v in violations:
            lines.append(f"[{v.severity.upper()}] {v.rule}: {v.description}")
            if v.context:
                lines.append(f"  Context: {v.context[:100]}...")
        return "\n".join(lines)
