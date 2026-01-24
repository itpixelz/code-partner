"""Result models for Claude invocation and validation."""

from dataclasses import dataclass, field
from typing import Optional

from .task import TaskStatus


@dataclass
class ClaudeResponse:
    """Parsed response from Claude CLI."""
    success: bool
    output: str
    error: Optional[str] = None
    cost_usd: float = 0.0
    duration_seconds: float = 0.0
    session_id: Optional[str] = None
    num_turns: int = 0
    is_error: bool = False

    @classmethod
    def from_json(cls, data: dict) -> "ClaudeResponse":
        """Create from Claude CLI JSON output."""
        return cls(
            success=not data.get("is_error", False),
            output=data.get("result", ""),
            error=data.get("error"),
            cost_usd=data.get("total_cost_usd", 0.0),
            duration_seconds=data.get("duration_ms", 0) / 1000.0,
            session_id=data.get("session_id"),
            num_turns=data.get("num_turns", 0),
            is_error=data.get("is_error", False),
        )

    @classmethod
    def from_error(cls, error: str, duration_seconds: float = 0.0) -> "ClaudeResponse":
        """Create an error response."""
        return cls(
            success=False,
            output="",
            error=error,
            duration_seconds=duration_seconds,
            is_error=True,
        )


@dataclass
class ValidationResult:
    """Result of a single validator run."""
    validator_name: str
    passed: bool
    output: str
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    duration_seconds: float = 0.0


@dataclass
class PipelineResult:
    """Aggregated result from all validators."""
    all_passed: bool
    results: list[ValidationResult] = field(default_factory=list)
    summary: str = ""

    def get_all_errors(self) -> list[str]:
        """Get all errors from all validators."""
        errors = []
        for result in self.results:
            errors.extend(result.errors)
        return errors

    def get_failed_validators(self) -> list[str]:
        """Get names of validators that failed."""
        return [r.validator_name for r in self.results if not r.passed]


@dataclass
class ExecutionResult:
    """Result of executing a task through the full lifecycle."""
    task_id: str
    status: TaskStatus
    message: str = ""
    claude_response: Optional[ClaudeResponse] = None
    validation_result: Optional[PipelineResult] = None
    last_error: Optional[str] = None
    attempts: int = 0
    total_cost_usd: float = 0.0
