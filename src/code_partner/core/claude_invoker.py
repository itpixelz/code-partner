"""Claude Code CLI subprocess wrapper with output capture."""

import json
import logging
import subprocess
import time
from pathlib import Path
from typing import Optional

from ..config.settings import ClaudeSettings
from ..models.exceptions import ClaudeInvocationError, ClaudeTimeoutError
from ..models.result import ClaudeResponse

logger = logging.getLogger("code_partner.claude_invoker")


class ClaudeInvoker:
    """Wrapper for Claude Code CLI invocation."""

    def __init__(self, settings: ClaudeSettings, working_dir: Path):
        self.settings = settings
        self.working_dir = working_dir
        self._verify_claude_available()

    def _verify_claude_available(self) -> None:
        """Verify Claude CLI is installed and accessible."""
        try:
            result = subprocess.run(
                ["claude", "--version"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode != 0:
                raise ClaudeInvocationError(
                    "Claude CLI returned non-zero exit code",
                    stderr=result.stderr,
                    exit_code=result.returncode,
                )
            logger.debug(f"Claude CLI version: {result.stdout.strip()}")
        except FileNotFoundError as err:
            raise ClaudeInvocationError(
                "Claude CLI not found. Please install it first: https://github.com/anthropics/claude-code"
            ) from err
        except subprocess.TimeoutExpired as err:
            raise ClaudeTimeoutError(10, "version check") from err

    def invoke(
        self,
        prompt: str,
        allowed_dirs: Optional[list[Path]] = None,
        timeout_seconds: Optional[int] = None,
        max_budget_usd: Optional[float] = None,
        model: Optional[str] = None,
    ) -> ClaudeResponse:
        """
        Invoke Claude CLI with the given prompt.

        Uses --print mode for non-interactive execution with JSON output.
        """
        cmd = [
            "claude",
            "--print",
            "--output-format", "json",
            "--model", model or self.settings.model,
        ]

        # Skip permissions for automation
        if self.settings.skip_permissions:
            cmd.append("--dangerously-skip-permissions")

        # Add allowed directories
        if allowed_dirs:
            for d in allowed_dirs:
                cmd.extend(["--add-dir", str(d)])

        # Add budget limit if specified
        budget = max_budget_usd or self.settings.max_budget_usd
        if budget:
            cmd.extend(["--max-budget-usd", str(budget)])

        timeout = timeout_seconds or self.settings.timeout_seconds

        logger.debug(f"Invoking Claude CLI with model={model or self.settings.model}")
        logger.debug(f"Working directory: {self.working_dir}")
        logger.debug(f"Prompt length: {len(prompt)} chars")

        start_time = time.time()

        try:
            result = subprocess.run(
                cmd,
                input=prompt,
                cwd=self.working_dir,
                capture_output=True,
                text=True,
                timeout=timeout,
            )

            duration = time.time() - start_time

            if result.returncode == 0:
                # Parse JSON output
                try:
                    output_data = json.loads(result.stdout)
                    response = ClaudeResponse.from_json(output_data)
                    response.duration_seconds = duration
                    logger.info(
                        f"Claude completed in {duration:.1f}s, "
                        f"cost=${response.cost_usd:.4f}, "
                        f"turns={response.num_turns}"
                    )
                    return response
                except json.JSONDecodeError as e:
                    logger.warning(f"Failed to parse JSON output: {e}")
                    # Fallback to raw output
                    return ClaudeResponse(
                        success=True,
                        output=result.stdout,
                        duration_seconds=duration,
                    )
            else:
                logger.error(f"Claude CLI failed: {result.stderr}")
                return ClaudeResponse.from_error(
                    error=result.stderr or f"Exit code {result.returncode}",
                    duration_seconds=duration,
                )

        except subprocess.TimeoutExpired:
            duration = time.time() - start_time
            logger.error(f"Claude CLI timed out after {timeout}s")
            return ClaudeResponse.from_error(
                error=f"Timed out after {timeout} seconds",
                duration_seconds=duration,
            )
        except Exception as e:
            duration = time.time() - start_time
            logger.error(f"Claude CLI error: {e}")
            return ClaudeResponse.from_error(
                error=str(e),
                duration_seconds=duration,
            )

    def invoke_for_task(
        self,
        prompt: str,
        scope_dirs: list[str],
        timeout_minutes: int = 30,
        max_budget_usd: Optional[float] = None,
        model: Optional[str] = None,
    ) -> ClaudeResponse:
        """Invoke Claude for a specific task with scope restrictions.

        This is a convenience method that converts task scope to CLI flags.

        Args:
            prompt: The prompt to send to Claude
            scope_dirs: List of directories Claude can access
            timeout_minutes: Timeout in minutes
            max_budget_usd: Optional budget limit
            model: Optional model override (haiku, sonnet, opus)
        """
        allowed_dirs = [
            self.working_dir / d
            for d in scope_dirs
            if d  # Skip empty strings
        ]

        # If no dirs specified, allow working dir
        if not allowed_dirs:
            allowed_dirs = [self.working_dir]

        return self.invoke(
            prompt=prompt,
            allowed_dirs=allowed_dirs,
            timeout_seconds=timeout_minutes * 60,
            max_budget_usd=max_budget_usd,
            model=model,
        )
