"""Unit tests for settings module."""

import os
from pathlib import Path

from code_partner.config.settings import (
    ClaudeSettings,
    SafetySettings,
    SupervisorSettings,
    ValidationSettings,
    load_settings,
)


class TestClaudeSettings:
    """Tests for ClaudeSettings."""

    def test_default_values(self):
        """Test default Claude settings."""
        settings = ClaudeSettings()

        assert settings.model == "sonnet"
        assert settings.timeout_seconds == 1800
        assert settings.max_budget_usd is None
        assert settings.permission_mode == "acceptEdits"
        assert settings.skip_permissions is False
        assert settings.max_turns == 50
        assert settings.fallback_model == "sonnet"
        assert settings.session_reuse is True
        assert "Read" in settings.allowed_tools
        assert "WebFetch" in settings.disallowed_tools

    def test_custom_values(self):
        """Test custom Claude settings."""
        settings = ClaudeSettings(
            model="haiku",
            timeout_seconds=600,
            max_budget_usd=5.0,
            skip_permissions=False
        )

        assert settings.model == "haiku"
        assert settings.timeout_seconds == 600
        assert settings.max_budget_usd == 5.0
        assert settings.skip_permissions is False


class TestSafetySettings:
    """Tests for SafetySettings."""

    def test_default_values(self):
        """Test default safety settings."""
        settings = SafetySettings()

        assert settings.night_mode_enabled is True
        assert settings.night_mode_start_hour == 22
        assert settings.night_mode_end_hour == 6
        assert "test" in settings.night_mode_allowed_types
        assert "docs" in settings.night_mode_allowed_types
        assert settings.max_file_changes_per_task == 20
        assert settings.require_git_clean_start is False

    def test_blocked_patterns(self):
        """Test default blocked patterns."""
        settings = SafetySettings()

        assert any(".env" in p for p in settings.blocked_patterns)
        assert any("secrets" in p for p in settings.blocked_patterns)
        assert any(".key" in p for p in settings.blocked_patterns)

    def test_custom_values(self):
        """Test custom safety settings."""
        settings = SafetySettings(
            night_mode_enabled=False,
            night_mode_start_hour=20,
            blocked_patterns=["**/custom/*"]
        )

        assert settings.night_mode_enabled is False
        assert settings.night_mode_start_hour == 20
        assert "**/custom/*" in settings.blocked_patterns


class TestValidationSettings:
    """Tests for ValidationSettings."""

    def test_default_values(self):
        """Test default validation settings."""
        settings = ValidationSettings()

        assert "pytest" in settings.default_validators
        assert "ruff" in settings.default_validators
        assert settings.fail_fast is False

    def test_default_pytest_args(self):
        """Test default pytest arguments."""
        settings = ValidationSettings()

        assert "-v" in settings.pytest_args
        assert "--tb=short" in settings.pytest_args

    def test_default_ruff_args(self):
        """Test default ruff arguments."""
        settings = ValidationSettings()

        assert "check" in settings.ruff_args
        assert "--fix" in settings.ruff_args

    def test_custom_values(self):
        """Test custom validation settings."""
        settings = ValidationSettings(
            default_validators=["mypy"],
            fail_fast=True
        )

        assert settings.default_validators == ["mypy"]
        assert settings.fail_fast is True


class TestSupervisorSettings:
    """Tests for SupervisorSettings."""

    def test_default_values(self):
        """Test default supervisor settings."""
        settings = SupervisorSettings()

        assert settings.tasks_file == Path("tasks.json")
        assert settings.log_level == "INFO"
        assert isinstance(settings.claude, ClaudeSettings)
        assert isinstance(settings.safety, SafetySettings)
        assert isinstance(settings.validation, ValidationSettings)

    def test_nested_settings(self):
        """Test nested settings are properly initialized."""
        settings = SupervisorSettings()

        assert settings.claude.model == "sonnet"
        assert settings.safety.night_mode_enabled is True
        assert "pytest" in settings.validation.default_validators


class TestLoadSettings:
    """Tests for load_settings function."""

    def test_load_without_config_file(self, tmp_path):
        """Test loading settings without config file."""
        os.chdir(tmp_path)
        settings = load_settings()

        assert isinstance(settings, SupervisorSettings)
        assert settings.project_root.is_absolute()

    def test_load_with_yaml_config(self, tmp_path):
        """Test loading settings from YAML config."""
        config_content = """
project_root: "."
log_level: "DEBUG"
claude:
  model: "haiku"
  timeout_seconds: 600
safety:
  night_mode_enabled: false
"""
        config_path = tmp_path / "config.yaml"
        config_path.write_text(config_content)

        os.chdir(tmp_path)
        settings = load_settings(config_path)

        assert settings.log_level == "DEBUG"
        assert settings.claude.model == "haiku"
        assert settings.claude.timeout_seconds == 600
        assert settings.safety.night_mode_enabled is False

    def test_load_resolves_paths(self, tmp_path):
        """Test that paths are resolved correctly."""
        config_content = """
project_root: "."
tasks_file: "custom_tasks.json"
"""
        config_path = tmp_path / "config.yaml"
        config_path.write_text(config_content)

        os.chdir(tmp_path)
        settings = load_settings(config_path)

        assert settings.project_root.is_absolute()
        assert settings.tasks_file.is_absolute()
        assert "custom_tasks.json" in str(settings.tasks_file)

    def test_load_empty_config_file(self, tmp_path):
        """Test loading empty config file uses defaults."""
        config_path = tmp_path / "config.yaml"
        config_path.write_text("")

        os.chdir(tmp_path)
        settings = load_settings(config_path)

        # Should use defaults
        assert settings.log_level == "INFO"
        assert settings.claude.model == "sonnet"

    def test_load_partial_config(self, tmp_path):
        """Test loading partial config merges with defaults."""
        config_content = """
log_level: "WARNING"
"""
        config_path = tmp_path / "config.yaml"
        config_path.write_text(config_content)

        os.chdir(tmp_path)
        settings = load_settings(config_path)

        # Custom value
        assert settings.log_level == "WARNING"
        # Default values
        assert settings.claude.model == "sonnet"
        assert settings.safety.night_mode_enabled is True

    def test_environment_variable_prefix(self):
        """Test that environment variable prefix is configured."""
        # Check that the model config has the prefix set
        assert SupervisorSettings.model_config["env_prefix"] == "CODE_PARTNER_"

    def test_nested_delimiter(self):
        """Test that nested delimiter is configured."""
        assert SupervisorSettings.model_config["env_nested_delimiter"] == "__"
