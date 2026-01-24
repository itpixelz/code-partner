"""Unit tests for night mode module."""

import pytest
from datetime import datetime

from code_partner.safety.night_mode import NightModeConfig, NightModeEnforcer
from code_partner.models.task import Task, TaskType, SafetyLevel


class TestNightModeConfig:
    """Tests for NightModeConfig."""

    def test_default_config(self):
        """Test default configuration values."""
        config = NightModeConfig()

        assert config.enabled is True
        assert config.start_hour == 22
        assert config.end_hour == 6
        assert config.allowed_task_types == ["test", "docs"]
        assert config.max_file_changes == 5
        assert config.require_safe_auto_only is True

    def test_custom_config(self):
        """Test custom configuration."""
        config = NightModeConfig(
            enabled=False,
            start_hour=20,
            end_hour=8,
            allowed_task_types=["test"],
            max_file_changes=3
        )

        assert config.enabled is False
        assert config.start_hour == 20
        assert config.end_hour == 8


class TestNightModeEnforcer:
    """Tests for NightModeEnforcer."""

    @pytest.fixture
    def enforcer(self):
        """Create enforcer with default config."""
        return NightModeEnforcer()

    @pytest.fixture
    def disabled_enforcer(self):
        """Create enforcer with night mode disabled."""
        return NightModeEnforcer(NightModeConfig(enabled=False))

    @pytest.fixture
    def sample_fix_task(self):
        """Create a fix task."""
        return Task(
            id="fix-task",
            type=TaskType.FIX,
            goal="Fix bug",
            safety=SafetyLevel.SAFE_AUTO
        )

    @pytest.fixture
    def sample_test_task(self):
        """Create a test task."""
        return Task(
            id="test-task",
            type=TaskType.TEST,
            goal="Add tests",
            safety=SafetyLevel.SAFE_AUTO
        )

    @pytest.fixture
    def sample_docs_task(self):
        """Create a docs task."""
        return Task(
            id="docs-task",
            type=TaskType.DOCS,
            goal="Update docs",
            safety=SafetyLevel.SAFE_AUTO
        )

    # Night mode activation tests
    class TestIsNightModeActive:
        """Tests for is_night_mode_active method."""

        def test_night_mode_disabled(self):
            """Test night mode when disabled."""
            enforcer = NightModeEnforcer(NightModeConfig(enabled=False))

            # Should always return False when disabled
            night_time = datetime(2024, 1, 1, 23, 0)
            day_time = datetime(2024, 1, 1, 12, 0)

            assert enforcer.is_night_mode_active(night_time) is False
            assert enforcer.is_night_mode_active(day_time) is False

        def test_night_mode_active_at_night(self):
            """Test night mode is active during night hours."""
            enforcer = NightModeEnforcer()  # 22:00 - 06:00

            # Times that should be in night mode
            night_times = [
                datetime(2024, 1, 1, 22, 0),   # 10 PM - start
                datetime(2024, 1, 1, 23, 30),  # 11:30 PM
                datetime(2024, 1, 2, 0, 0),    # Midnight
                datetime(2024, 1, 2, 3, 0),    # 3 AM
                datetime(2024, 1, 2, 5, 59),   # 5:59 AM - just before end
            ]

            for night_time in night_times:
                assert enforcer.is_night_mode_active(night_time) is True, \
                    f"Should be active at {night_time.hour}:{night_time.minute:02d}"

        def test_night_mode_inactive_during_day(self):
            """Test night mode is inactive during day hours."""
            enforcer = NightModeEnforcer()  # 22:00 - 06:00

            # Times that should NOT be in night mode
            day_times = [
                datetime(2024, 1, 1, 6, 0),    # 6 AM - end
                datetime(2024, 1, 1, 9, 0),    # 9 AM
                datetime(2024, 1, 1, 12, 0),   # Noon
                datetime(2024, 1, 1, 15, 0),   # 3 PM
                datetime(2024, 1, 1, 21, 59),  # 9:59 PM - just before start
            ]

            for day_time in day_times:
                assert enforcer.is_night_mode_active(day_time) is False, \
                    f"Should not be active at {day_time.hour}:{day_time.minute:02d}"

        def test_night_mode_same_day_range(self):
            """Test night mode with same-day range (e.g., 2 AM - 6 AM)."""
            config = NightModeConfig(start_hour=2, end_hour=6)
            enforcer = NightModeEnforcer(config)

            # Should be active 2 AM - 6 AM
            assert enforcer.is_night_mode_active(datetime(2024, 1, 1, 3, 0)) is True
            assert enforcer.is_night_mode_active(datetime(2024, 1, 1, 5, 0)) is True

            # Should not be active outside range
            assert enforcer.is_night_mode_active(datetime(2024, 1, 1, 1, 0)) is False
            assert enforcer.is_night_mode_active(datetime(2024, 1, 1, 7, 0)) is False
            assert enforcer.is_night_mode_active(datetime(2024, 1, 1, 22, 0)) is False

    # Task execution tests
    class TestCanExecuteTask:
        """Tests for can_execute_task method."""

        def test_day_time_allows_all_tasks(self):
            """Test that all tasks are allowed during day time."""
            enforcer = NightModeEnforcer()
            day_time = datetime(2024, 1, 1, 12, 0)

            # Monkey-patch the time check
            original_method = enforcer.is_night_mode_active
            enforcer.is_night_mode_active = lambda t=None: False

            fix_task = Task(id="fix", type=TaskType.FIX, goal="Fix", safety=SafetyLevel.NEEDS_REVIEW)
            can_run, reason = enforcer.can_execute_task(fix_task)

            assert can_run is True
            assert reason is None

            enforcer.is_night_mode_active = original_method

        def test_night_mode_blocks_fix_tasks(self):
            """Test that fix tasks are blocked during night mode."""
            config = NightModeConfig(allowed_task_types=["test", "docs"])
            enforcer = NightModeEnforcer(config)

            # Force night mode active
            enforcer.is_night_mode_active = lambda t=None: True

            fix_task = Task(id="fix", type=TaskType.FIX, goal="Fix", safety=SafetyLevel.SAFE_AUTO)
            can_run, reason = enforcer.can_execute_task(fix_task)

            assert can_run is False
            assert "fix" in reason.lower()
            assert "not allowed" in reason.lower()

        def test_night_mode_allows_test_tasks(self):
            """Test that test tasks are allowed during night mode."""
            config = NightModeConfig(allowed_task_types=["test", "docs"])
            enforcer = NightModeEnforcer(config)
            enforcer.is_night_mode_active = lambda t=None: True

            test_task = Task(id="test", type=TaskType.TEST, goal="Test", safety=SafetyLevel.SAFE_AUTO)
            can_run, reason = enforcer.can_execute_task(test_task)

            assert can_run is True

        def test_night_mode_allows_docs_tasks(self):
            """Test that docs tasks are allowed during night mode."""
            config = NightModeConfig(allowed_task_types=["test", "docs"])
            enforcer = NightModeEnforcer(config)
            enforcer.is_night_mode_active = lambda t=None: True

            docs_task = Task(id="docs", type=TaskType.DOCS, goal="Docs", safety=SafetyLevel.SAFE_AUTO)
            can_run, reason = enforcer.can_execute_task(docs_task)

            assert can_run is True

        def test_night_mode_requires_safe_auto(self):
            """Test that night mode requires safe-auto safety level."""
            config = NightModeConfig(
                allowed_task_types=["test", "docs"],
                require_safe_auto_only=True
            )
            enforcer = NightModeEnforcer(config)
            enforcer.is_night_mode_active = lambda t=None: True

            # Test task with needs-review should be blocked
            task = Task(id="test", type=TaskType.TEST, goal="Test", safety=SafetyLevel.NEEDS_REVIEW)
            can_run, reason = enforcer.can_execute_task(task)

            assert can_run is False
            assert "safe-auto" in reason.lower()

        def test_night_mode_safe_auto_not_required(self):
            """Test when safe-auto is not required."""
            config = NightModeConfig(
                allowed_task_types=["test"],
                require_safe_auto_only=False
            )
            enforcer = NightModeEnforcer(config)
            enforcer.is_night_mode_active = lambda t=None: True

            task = Task(id="test", type=TaskType.TEST, goal="Test", safety=SafetyLevel.NEEDS_REVIEW)
            can_run, reason = enforcer.can_execute_task(task)

            assert can_run is True

    # Status and settings tests
    class TestGetRestrictedSettings:
        """Tests for get_restricted_settings method."""

        def test_returns_empty_during_day(self):
            """Test returns empty dict during day."""
            enforcer = NightModeEnforcer()
            enforcer.is_night_mode_active = lambda t=None: False

            settings = enforcer.get_restricted_settings()
            assert settings == {}

        def test_returns_settings_during_night(self):
            """Test returns settings during night."""
            config = NightModeConfig(
                max_file_changes=3,
                allowed_task_types=["test"]
            )
            enforcer = NightModeEnforcer(config)
            enforcer.is_night_mode_active = lambda t=None: True

            settings = enforcer.get_restricted_settings()

            assert settings["max_file_changes"] == 3
            assert settings["allowed_task_types"] == ["test"]
            assert "require_safe_auto" in settings

    class TestGetStatus:
        """Tests for get_status method."""

        def test_status_contains_expected_fields(self):
            """Test status dict contains expected fields."""
            enforcer = NightModeEnforcer()
            status = enforcer.get_status()

            assert "enabled" in status
            assert "active" in status
            assert "current_hour" in status
            assert "start_hour" in status
            assert "end_hour" in status
            assert "allowed_types" in status

        def test_status_reflects_config(self):
            """Test status reflects configuration."""
            config = NightModeConfig(
                enabled=True,
                start_hour=20,
                end_hour=8,
                allowed_task_types=["test"]
            )
            enforcer = NightModeEnforcer(config)
            status = enforcer.get_status()

            assert status["enabled"] is True
            assert status["start_hour"] == 20
            assert status["end_hour"] == 8
            assert status["allowed_types"] == ["test"]
