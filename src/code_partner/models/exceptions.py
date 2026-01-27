"""Custom exceptions for code-partner."""

from typing import Optional


class CodePartnerError(Exception):
    """Base exception for all code-partner errors."""

    def __init__(self, message: str, context: Optional[dict] = None):
        super().__init__(message)
        self.message = message
        self.context = context or {}


class TaskNotFoundError(CodePartnerError):
    """Raised when a task cannot be found."""

    def __init__(self, task_id: str):
        super().__init__(f"Task not found: {task_id}", {"task_id": task_id})
        self.task_id = task_id


class TaskValidationError(CodePartnerError):
    """Raised when task validation fails."""

    def __init__(self, message: str, task_id: Optional[str] = None):
        super().__init__(message, {"task_id": task_id})
        self.task_id = task_id


class ClaudeInvocationError(CodePartnerError):
    """Raised when Claude CLI invocation fails."""

    def __init__(
        self,
        message: str,
        prompt_preview: Optional[str] = None,
        stderr: Optional[str] = None,
        exit_code: Optional[int] = None,
    ):
        context = {
            "prompt_preview": prompt_preview[:200] if prompt_preview else None,
            "stderr": stderr,
            "exit_code": exit_code,
        }
        super().__init__(message, context)
        self.prompt_preview = prompt_preview
        self.stderr = stderr
        self.exit_code = exit_code


class ClaudeTimeoutError(ClaudeInvocationError):
    """Raised when Claude CLI times out."""

    def __init__(self, timeout_seconds: int, prompt_preview: Optional[str] = None):
        super().__init__(
            f"Claude CLI timed out after {timeout_seconds} seconds",
            prompt_preview=prompt_preview,
        )
        self.timeout_seconds = timeout_seconds


class SafetyViolationError(CodePartnerError):
    """Raised when a safety check fails."""

    def __init__(self, rule: str, description: str, context_snippet: Optional[str] = None):
        super().__init__(
            f"Safety violation [{rule}]: {description}",
            {"rule": rule, "context_snippet": context_snippet},
        )
        self.rule = rule
        self.description = description
        self.context_snippet = context_snippet


class StallDetectedError(ClaudeInvocationError):
    """Raised when Claude CLI appears stalled (no output for extended period)."""

    def __init__(self, stall_seconds: int, prompt_preview: Optional[str] = None):
        super().__init__(
            f"Claude CLI stalled - no output for {stall_seconds} seconds",
            prompt_preview=prompt_preview,
        )
        self.stall_seconds = stall_seconds


class ScopeViolationError(SafetyViolationError):
    """Raised when a file modification is outside the allowed scope."""

    def __init__(self, file_path: str, allowed_scope: list[str]):
        super().__init__(
            rule="scope_violation",
            description=f"File '{file_path}' is outside allowed scope",
            context_snippet=f"Allowed: {allowed_scope}",
        )
        self.file_path = file_path
        self.allowed_scope = allowed_scope
