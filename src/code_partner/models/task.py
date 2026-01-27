"""Task data models with validation."""

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class TaskType(str, Enum):
    """Type of coding task."""
    FIX = "fix"
    REFACTOR = "refactor"
    TEST = "test"
    DOCS = "docs"
    FEATURE = "feature"


class TaskStatus(str, Enum):
    """Current status of a task."""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    BLOCKED = "blocked"
    ESCALATED = "escalated"


class Priority(str, Enum):
    """Task priority level."""
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class SafetyLevel(str, Enum):
    """Safety classification for automation."""
    SAFE_AUTO = "safe-auto"
    NEEDS_REVIEW = "needs-review"
    NEEDS_HUMAN = "needs-human"


class TaskScope(BaseModel):
    """Defines the files and directories a task can touch."""
    files: list[str] = Field(default_factory=list)
    directories: list[str] = Field(default_factory=list)
    exclude: list[str] = Field(default_factory=list)


class TaskMetadata(BaseModel):
    """Runtime metadata for task tracking."""
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    attempts: int = 0
    last_error: Optional[str] = None
    assigned_model: Optional[str] = None
    execution_logs: list[str] = Field(default_factory=list)
    total_cost_usd: float = 0.0
    quality_score: Optional[float] = None
    modified_files: list[str] = Field(default_factory=list)
    skipped_reason: Optional[str] = None


class Task(BaseModel):
    """Core task model representing a unit of work."""
    id: str
    type: TaskType
    status: TaskStatus = TaskStatus.PENDING
    priority: Priority = Priority.MEDIUM
    goal: str
    scope: TaskScope = Field(default_factory=TaskScope)
    constraints: list[str] = Field(default_factory=list)
    done_when: list[str] = Field(default_factory=list)
    validators: list[str] = Field(default_factory=lambda: ["pytest", "ruff"])
    safety: SafetyLevel = SafetyLevel.NEEDS_REVIEW
    max_retries: int = 3
    timeout_minutes: int = 30
    depends_on: list[str] = Field(default_factory=list)
    metadata: TaskMetadata = Field(default_factory=TaskMetadata)

    @field_validator("id")
    @classmethod
    def validate_id(cls, v: str) -> str:
        """Ensure task ID is alphanumeric with hyphens only."""
        if not v or not v.replace("-", "").replace("_", "").isalnum():
            raise ValueError("Task ID must be alphanumeric with hyphens/underscores only")
        return v.lower()

    def can_start(self, completed_task_ids: set[str]) -> bool:
        """Check if all dependencies are satisfied."""
        return all(dep in completed_task_ids for dep in self.depends_on)

    def increment_attempt(self, error: Optional[str] = None) -> None:
        """Record an execution attempt."""
        self.metadata.attempts += 1
        self.metadata.updated_at = datetime.utcnow()
        if error:
            self.metadata.last_error = error

    def add_cost(self, cost_usd: float) -> None:
        """Add to the total cost tracking."""
        self.metadata.total_cost_usd += cost_usd

    def add_log(self, message: str) -> None:
        """Add a log message to the execution history."""
        timestamp = datetime.utcnow().isoformat()
        self.metadata.execution_logs.append(f"[{timestamp}] {message}")
