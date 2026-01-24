"""Time-based restrictions for unattended operation."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from ..models.task import Task


@dataclass
class NightModeConfig:
    """Configuration for night mode restrictions."""
    enabled: bool = True
    start_hour: int = 22  # 10 PM
    end_hour: int = 6     # 6 AM
    allowed_task_types: list[str] = field(default_factory=lambda: ["test", "docs"])
    max_file_changes: int = 5
    require_safe_auto_only: bool = True


class NightModeEnforcer:
    """Enforces restrictions during night hours."""

    def __init__(self, config: Optional[NightModeConfig] = None):
        self.config = config or NightModeConfig()

    def is_night_mode_active(self, check_time: Optional[datetime] = None) -> bool:
        """Check if night mode is currently active."""
        if not self.config.enabled:
            return False

        now = check_time or datetime.now()
        current_hour = now.hour

        # Handle overnight range (e.g., 22:00 to 06:00)
        if self.config.start_hour > self.config.end_hour:
            # Night spans midnight
            return current_hour >= self.config.start_hour or current_hour < self.config.end_hour
        else:
            # Night within same day
            return self.config.start_hour <= current_hour < self.config.end_hour

    def can_execute_task(self, task: "Task") -> tuple[bool, Optional[str]]:
        """Check if a task can be executed given current time restrictions.

        Returns:
            (can_run, reason) - reason is None if can_run is True
        """
        if not self.is_night_mode_active():
            return True, None

        # Check task type
        if task.type.value not in self.config.allowed_task_types:
            return False, (
                f"Task type '{task.type.value}' not allowed during night mode. "
                f"Allowed types: {self.config.allowed_task_types}"
            )

        # Check safety level
        if self.config.require_safe_auto_only:
            if task.safety.value != "safe-auto":
                return False, (
                    f"Only 'safe-auto' tasks allowed during night mode, "
                    f"got '{task.safety.value}'"
                )

        return True, None

    def get_restricted_settings(self) -> dict:
        """Get settings to apply during night mode."""
        if not self.is_night_mode_active():
            return {}

        return {
            "max_file_changes": self.config.max_file_changes,
            "allowed_task_types": self.config.allowed_task_types,
            "require_safe_auto": self.config.require_safe_auto_only,
        }

    def get_status(self) -> dict:
        """Get current night mode status."""
        now = datetime.now()
        active = self.is_night_mode_active(now)

        return {
            "enabled": self.config.enabled,
            "active": active,
            "current_hour": now.hour,
            "start_hour": self.config.start_hour,
            "end_hour": self.config.end_hour,
            "allowed_types": self.config.allowed_task_types,
        }
