"""Shared pytest fixtures for code-partner tests."""

import json
import pytest
from pathlib import Path


@pytest.fixture
def sample_tasks_data():
    """Sample tasks data for testing."""
    return {
        "version": "1.0",
        "tasks": [
            {
                "id": "test-task-001",
                "type": "fix",
                "status": "pending",
                "priority": "high",
                "goal": "Fix the test bug",
                "scope": {
                    "files": ["src/test.py"],
                    "directories": ["src/"],
                    "exclude": []
                },
                "constraints": ["Do not break anything"],
                "done_when": ["Tests pass"],
                "validators": ["pytest"],
                "safety": "safe-auto",
                "max_retries": 3,
                "timeout_minutes": 10,
                "depends_on": []
            },
            {
                "id": "test-task-002",
                "type": "test",
                "status": "pending",
                "priority": "medium",
                "goal": "Add tests",
                "scope": {
                    "files": [],
                    "directories": ["tests/"],
                    "exclude": []
                },
                "constraints": [],
                "done_when": ["Coverage > 80%"],
                "validators": ["pytest"],
                "safety": "safe-auto",
                "max_retries": 2,
                "timeout_minutes": 15,
                "depends_on": ["test-task-001"]
            },
            {
                "id": "test-task-003",
                "type": "docs",
                "status": "completed",
                "priority": "low",
                "goal": "Update README",
                "scope": {
                    "files": ["README.md"],
                    "directories": [],
                    "exclude": []
                },
                "constraints": [],
                "done_when": ["README is updated"],
                "validators": [],
                "safety": "safe-auto",
                "max_retries": 1,
                "timeout_minutes": 5,
                "depends_on": []
            }
        ]
    }


@pytest.fixture
def tasks_file(tmp_path, sample_tasks_data):
    """Create a temporary tasks.json file."""
    tasks_path = tmp_path / "tasks.json"
    with open(tasks_path, "w") as f:
        json.dump(sample_tasks_data, f)
    return tasks_path


@pytest.fixture
def project_root(tmp_path):
    """Create a temporary project directory."""
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    return tmp_path
