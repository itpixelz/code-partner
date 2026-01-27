"""Unit tests for Claude invoker module."""

import subprocess
from unittest.mock import MagicMock, patch

import pytest

from code_partner.config.settings import ClaudeSettings
from code_partner.core.claude_invoker import ClaudeInvoker
from code_partner.models.exceptions import ClaudeInvocationError, ClaudeTimeoutError
from code_partner.models.result import ClaudeResponse


class TestClaudeInvoker:
    """Tests for ClaudeInvoker class."""

    @pytest.fixture
    def settings(self):
        """Create Claude settings."""
        return ClaudeSettings(
            model="sonnet",
            timeout_seconds=300,
            skip_permissions=True
        )

    @pytest.fixture
    def mock_claude_available(self):
        """Mock Claude CLI being available."""
        with patch("subprocess.run") as mock:
            mock.return_value = MagicMock(
                returncode=0,
                stdout="claude version 1.0.0",
                stderr=""
            )
            yield mock

    class TestInit:
        """Tests for __init__ and verification."""

        def test_verifies_claude_available(self, settings, tmp_path):
            """Test that init verifies Claude CLI is available."""
            with patch("subprocess.run") as mock:
                mock.return_value = MagicMock(
                    returncode=0,
                    stdout="claude version 1.0.0",
                    stderr=""
                )

                invoker = ClaudeInvoker(settings, tmp_path)

                mock.assert_called()
                assert invoker.settings == settings

        def test_raises_on_claude_not_found(self, settings, tmp_path):
            """Test raises error when Claude CLI not found."""
            with patch("subprocess.run") as mock:
                mock.side_effect = FileNotFoundError()

                with pytest.raises(ClaudeInvocationError) as exc:
                    ClaudeInvoker(settings, tmp_path)

                assert "not found" in str(exc.value).lower()

        def test_raises_on_claude_error(self, settings, tmp_path):
            """Test raises error when Claude CLI returns error."""
            with patch("subprocess.run") as mock:
                mock.return_value = MagicMock(
                    returncode=1,
                    stdout="",
                    stderr="Error"
                )

                with pytest.raises(ClaudeInvocationError):
                    ClaudeInvoker(settings, tmp_path)

        def test_raises_on_version_timeout(self, settings, tmp_path):
            """Test raises error on version check timeout."""
            with patch("subprocess.run") as mock:
                mock.side_effect = subprocess.TimeoutExpired("claude", 10)

                with pytest.raises(ClaudeTimeoutError):
                    ClaudeInvoker(settings, tmp_path)

    class TestInvoke:
        """Tests for invoke method."""

        @pytest.fixture
        def invoker(self, settings, tmp_path):
            """Create invoker with mocked verification."""
            with patch("subprocess.run") as mock:
                mock.return_value = MagicMock(
                    returncode=0,
                    stdout="claude version 1.0.0",
                    stderr=""
                )
                return ClaudeInvoker(settings, tmp_path)

        def _make_mock_popen(self, returncode=0, stdout="", stderr=""):
            """Create a mock Popen process."""
            mock_proc = MagicMock()
            mock_proc.returncode = returncode
            mock_proc.poll.return_value = returncode  # Process already finished
            mock_proc.stdin = MagicMock()
            mock_proc.stdout = MagicMock()
            mock_proc.stderr = MagicMock()
            mock_proc.stdout.read.side_effect = [stdout, ""]
            mock_proc.stderr.read.side_effect = [stderr, ""]
            mock_proc.wait.return_value = returncode
            return mock_proc

        def test_builds_correct_command(self, invoker):
            """Test command is built correctly."""
            mock_proc = self._make_mock_popen(stdout='{"result": "done"}')
            with patch("subprocess.Popen", return_value=mock_proc) as mock:
                invoker.invoke("Test prompt")

                call_args = mock.call_args[0][0]
                assert "claude" in call_args
                assert "--print" in call_args
                assert "--output-format" in call_args
                assert "json" in call_args
                assert "--model" in call_args

        def test_includes_skip_permissions(self, invoker):
            """Test skip permissions flag is included."""
            mock_proc = self._make_mock_popen(stdout='{"result": "done"}')
            with patch("subprocess.Popen", return_value=mock_proc) as mock:
                invoker.invoke("Test prompt")

                call_args = mock.call_args[0][0]
                assert "--dangerously-skip-permissions" in call_args

        def test_includes_allowed_dirs(self, invoker, tmp_path):
            """Test allowed directories are passed."""
            mock_proc = self._make_mock_popen(stdout='{"result": "done"}')
            with patch("subprocess.Popen", return_value=mock_proc) as mock:
                invoker.invoke("Test", allowed_dirs=[tmp_path / "src"])

                call_args = mock.call_args[0][0]
                assert "--add-dir" in call_args

        def test_includes_budget(self, invoker):
            """Test budget limit is passed."""
            mock_proc = self._make_mock_popen(stdout='{"result": "done"}')
            with patch("subprocess.Popen", return_value=mock_proc) as mock:
                invoker.invoke("Test", max_budget_usd=5.0)

                call_args = mock.call_args[0][0]
                assert "--max-budget-usd" in call_args
                assert "5.0" in call_args

        def test_parses_json_response(self, invoker):
            """Test JSON response is parsed correctly."""
            json_out = '{"result": "Task completed", "total_cost_usd": 0.05, "num_turns": 3}'
            with (
                patch.object(invoker, "_monitor_process", return_value=(json_out, "", False)),
                patch("subprocess.Popen") as mock,
            ):
                mock_proc = MagicMock()
                mock_proc.returncode = 0
                mock.return_value = mock_proc

                response = invoker.invoke("Test prompt")

                assert response.success is True
                assert response.output == "Task completed"
                assert response.cost_usd == 0.05

        def test_handles_non_json_response(self, invoker):
            """Test fallback for non-JSON response."""
            with (
                patch.object(invoker, "_monitor_process", return_value=("Plain text response", "", False)),
                patch("subprocess.Popen") as mock,
            ):
                mock_proc = MagicMock()
                mock_proc.returncode = 0
                mock.return_value = mock_proc

                response = invoker.invoke("Test prompt")

                assert response.success is True
                assert "Plain text" in response.output

        def test_handles_error_response(self, invoker):
            """Test handling of error response."""
            with (
                patch.object(invoker, "_monitor_process", return_value=("", "Error: something went wrong", False)),
                patch("subprocess.Popen") as mock,
            ):
                mock_proc = MagicMock()
                mock_proc.returncode = 1
                mock.return_value = mock_proc

                response = invoker.invoke("Test prompt")

                assert response.success is False
                assert "something went wrong" in response.error

        def test_handles_stall(self, invoker):
            """Test handling of stall detection."""
            with (
                patch.object(invoker, "_monitor_process", return_value=("", "", True)),
                patch("subprocess.Popen") as mock,
            ):
                mock_proc = MagicMock()
                mock_proc.returncode = -9
                mock.return_value = mock_proc

                response = invoker.invoke("Test prompt")

                assert response.success is False
                assert "stall" in response.error.lower()

        def test_handles_exception(self, invoker):
            """Test handling of unexpected exception."""
            with patch("subprocess.Popen") as mock:
                mock.side_effect = Exception("Unexpected error")

                response = invoker.invoke("Test prompt")

                assert response.success is False
                assert "Unexpected error" in response.error

        def test_tracks_duration(self, invoker):
            """Test duration is tracked."""
            with (
                patch.object(invoker, "_monitor_process", return_value=('{"result": "done"}', "", False)),
                patch("subprocess.Popen") as mock,
            ):
                mock_proc = MagicMock()
                mock_proc.returncode = 0
                mock.return_value = mock_proc

                response = invoker.invoke("Test prompt")

                assert response.duration_seconds >= 0

    class TestInvokeForTask:
        """Tests for invoke_for_task method."""

        @pytest.fixture
        def invoker(self, settings, tmp_path):
            """Create invoker with mocked verification."""
            with patch("subprocess.run") as mock:
                mock.return_value = MagicMock(
                    returncode=0,
                    stdout="claude version 1.0.0",
                    stderr=""
                )
                return ClaudeInvoker(settings, tmp_path)

        def test_converts_scope_dirs(self, invoker, tmp_path):
            """Test scope directories are converted to paths."""
            with patch.object(invoker, "invoke") as mock:
                mock.return_value = ClaudeResponse(success=True, output="done")

                invoker.invoke_for_task(
                    "Test",
                    scope_dirs=["src/", "lib/"],
                    timeout_minutes=10
                )

                call_kwargs = mock.call_args[1]
                assert len(call_kwargs["allowed_dirs"]) == 2

        def test_uses_working_dir_when_no_scope(self, invoker, tmp_path):
            """Test uses working directory when no scope specified."""
            with patch.object(invoker, "invoke") as mock:
                mock.return_value = ClaudeResponse(success=True, output="done")

                invoker.invoke_for_task("Test", scope_dirs=[])

                call_kwargs = mock.call_args[1]
                assert tmp_path in call_kwargs["allowed_dirs"]

        def test_converts_timeout_to_seconds(self, invoker):
            """Test timeout minutes are converted to seconds."""
            with patch.object(invoker, "invoke") as mock:
                mock.return_value = ClaudeResponse(success=True, output="done")

                invoker.invoke_for_task(
                    "Test",
                    scope_dirs=[],
                    timeout_minutes=5
                )

                call_kwargs = mock.call_args[1]
                assert call_kwargs["timeout_seconds"] == 300

        def test_passes_model_override(self, invoker):
            """Test model override is passed."""
            with patch.object(invoker, "invoke") as mock:
                mock.return_value = ClaudeResponse(success=True, output="done")

                invoker.invoke_for_task(
                    "Test",
                    scope_dirs=[],
                    model="haiku"
                )

                call_kwargs = mock.call_args[1]
                assert call_kwargs["model"] == "haiku"

        def test_skips_empty_scope_dirs(self, invoker, tmp_path):
            """Test empty strings in scope_dirs are skipped."""
            with patch.object(invoker, "invoke") as mock:
                mock.return_value = ClaudeResponse(success=True, output="done")

                invoker.invoke_for_task(
                    "Test",
                    scope_dirs=["src/", "", "lib/"],
                )

                call_kwargs = mock.call_args[1]
                # Should have 2 dirs, not 3
                assert len(call_kwargs["allowed_dirs"]) == 2
