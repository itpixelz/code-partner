"""Logging configuration for code-partner."""

import logging
import sys
from contextvars import ContextVar
from pathlib import Path
from typing import Optional

# Context variable for task ID in log messages
current_task_id: ContextVar[Optional[str]] = ContextVar("current_task_id", default=None)


class TaskContextFilter(logging.Filter):
    """Add task_id to log records from context."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.task_id = current_task_id.get() or "-"
        return True


def setup_logging(
    level: str = "INFO",
    log_file: Optional[Path] = None,
    include_task_id: bool = True,
) -> logging.Logger:
    """Configure logging for the supervisor.

    Args:
        level: Log level (DEBUG, INFO, WARNING, ERROR)
        log_file: Optional file path for log output
        include_task_id: Whether to include task_id in log format
    """
    logger = logging.getLogger("code_partner")
    logger.setLevel(getattr(logging, level.upper()))

    # Clear existing handlers
    logger.handlers.clear()

    # Format string
    if include_task_id:
        fmt = "%(asctime)s [%(levelname)s] [%(task_id)s] %(name)s: %(message)s"
    else:
        fmt = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"

    formatter = logging.Formatter(fmt, datefmt="%Y-%m-%d %H:%M:%S")

    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    if include_task_id:
        console_handler.addFilter(TaskContextFilter())
    logger.addHandler(console_handler)

    # File handler (optional)
    if log_file:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_file)
        file_handler.setFormatter(formatter)
        if include_task_id:
            file_handler.addFilter(TaskContextFilter())
        logger.addHandler(file_handler)

    return logger


class TaskLoggingContext:
    """Context manager for task-scoped logging."""

    def __init__(self, task_id: str):
        self.task_id = task_id
        self.token = None

    def __enter__(self) -> "TaskLoggingContext":
        self.token = current_task_id.set(self.task_id)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        if self.token:
            current_task_id.reset(self.token)


def get_logger(name: str = "code_partner") -> logging.Logger:
    """Get a logger instance."""
    return logging.getLogger(name)
