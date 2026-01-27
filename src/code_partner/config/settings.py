"""Pydantic-based settings management with environment variable support."""

from pathlib import Path
from typing import Optional

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings


class ClaudeSettings(BaseModel):
    """Claude CLI invocation settings."""
    model: str = "sonnet"
    timeout_seconds: int = 1800  # 30 minutes
    max_budget_usd: Optional[float] = None
    permission_mode: str = "acceptEdits"  # acceptEdits|plan|full (safer than skip_permissions)
    skip_permissions: bool = False  # Deprecated: use permission_mode instead
    stall_timeout_seconds: int = 300  # Kill if no output for 5 min
    session_reuse: bool = True  # Reuse sessions for related tasks
    max_turns: int = 50  # Max agentic turns per task (prevents runaway loops)
    fallback_model: Optional[str] = "sonnet"  # Fallback if primary model fails
    system_prompt_file: Optional[str] = None  # Path to system prompt file
    allowed_tools: list[str] = Field(
        default_factory=lambda: [
            "Read", "Write", "Edit", "Bash", "Glob", "Grep",
        ]
    )
    disallowed_tools: list[str] = Field(
        default_factory=lambda: [
            "WebFetch", "WebSearch",  # No web access during automated tasks
        ]
    )


class SafetySettings(BaseModel):
    """Safety and restriction settings."""
    night_mode_enabled: bool = True
    night_mode_start_hour: int = 22  # 10 PM
    night_mode_end_hour: int = 6     # 6 AM
    night_mode_allowed_types: list[str] = Field(
        default_factory=lambda: ["test", "docs"]
    )
    blocked_patterns: list[str] = Field(default_factory=lambda: [
        "**/.env*",
        "**/secrets*",
        "**/*.key",
        "**/*.pem",
        "**/*_rsa",
        "**/credentials*",
    ])
    max_file_changes_per_task: int = 20
    require_git_clean_start: bool = False


class ValidationSettings(BaseModel):
    """Validation pipeline settings."""
    default_validators: list[str] = Field(
        default_factory=lambda: ["pytest", "ruff"]
    )
    pytest_args: list[str] = Field(
        default_factory=lambda: ["-v", "--tb=short"]
    )
    ruff_args: list[str] = Field(
        default_factory=lambda: ["check", "--fix"]
    )
    mypy_args: list[str] = Field(
        default_factory=lambda: ["--ignore-missing-imports"]
    )
    fail_fast: bool = False


class SupervisorSettings(BaseSettings):
    """Main settings aggregating all sub-settings."""
    model_config = {"env_prefix": "CODE_PARTNER_", "env_nested_delimiter": "__"}

    project_root: Path = Field(default_factory=Path.cwd)
    tasks_file: Path = Path("tasks.json")
    log_level: str = "INFO"
    log_file: Optional[Path] = Path("logs/supervisor.log")
    batch_size: int = 5  # Max tasks per batch in batch mode
    quality_threshold: float = 0.7  # Min quality score to accept output

    claude: ClaudeSettings = Field(default_factory=ClaudeSettings)
    safety: SafetySettings = Field(default_factory=SafetySettings)
    validation: ValidationSettings = Field(default_factory=ValidationSettings)


def load_settings(config_path: Optional[Path] = None) -> SupervisorSettings:
    """Load settings from config file and environment.

    Priority (lowest to highest):
    1. Defaults
    2. Config file (config.yaml)
    3. Environment variables
    """
    settings_data = {}

    # Try to load from config file
    if config_path is None:
        config_path = Path("config.yaml")

    if config_path.exists():
        with open(config_path) as f:
            file_data = yaml.safe_load(f)
            if file_data:
                settings_data = file_data

    # Create settings (env vars will override)
    settings = SupervisorSettings(**settings_data)

    # Resolve project_root to absolute path
    if not settings.project_root.is_absolute():
        settings.project_root = Path.cwd() / settings.project_root

    # Resolve tasks_file relative to project_root
    if not settings.tasks_file.is_absolute():
        settings.tasks_file = settings.project_root / settings.tasks_file

    return settings
