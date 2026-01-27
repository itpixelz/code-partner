"""Claude Code CLI subprocess wrapper with output capture and stall detection."""

import json
import logging
import subprocess
import threading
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
        session_id: Optional[str] = None,
        continue_session: bool = False,
        system_prompt: Optional[str] = None,
        system_prompt_file: Optional[str] = None,
        max_turns: Optional[int] = None,
        allowed_tools: Optional[list[str]] = None,
        disallowed_tools: Optional[list[str]] = None,
    ) -> ClaudeResponse:
        """
        Invoke Claude CLI with the given prompt.

        Uses --print mode for non-interactive execution with JSON output.
        Leverages Claude Code CLI features:
        - --permission-mode for safer permission handling
        - --append-system-prompt for context injection
        - --max-turns to prevent runaway loops
        - --allowedTools/--disallowedTools for tool restriction
        - --continue/--session-id for session reuse
        - --fallback-model for resilience
        - Stall detection via output monitoring
        """
        cmd = [
            "claude",
            "--print",
            "--output-format", "json",
            "--model", model or self.settings.model,
        ]

        # Permission mode (prefer --permission-mode over --dangerously-skip-permissions)
        if self.settings.skip_permissions:
            cmd.append("--dangerously-skip-permissions")
        elif self.settings.permission_mode != "default":
            cmd.extend(["--permission-mode", self.settings.permission_mode])

        # Max turns to prevent runaway agentic loops
        turns = max_turns or self.settings.max_turns
        if turns:
            cmd.extend(["--max-turns", str(turns)])

        # Fallback model for resilience
        if self.settings.fallback_model:
            cmd.extend(["--fallback-model", self.settings.fallback_model])

        # Session continuity for related tasks
        if continue_session and session_id:
            cmd.extend(["--continue", session_id])
        elif session_id:
            cmd.extend(["--session-id", session_id])

        # System prompt injection (project patterns, context)
        if system_prompt:
            cmd.extend(["--append-system-prompt", system_prompt])
        elif system_prompt_file:
            cmd.extend(["--append-system-prompt-file", system_prompt_file])
        elif self.settings.system_prompt_file:
            cmd.extend([
                "--append-system-prompt-file",
                self.settings.system_prompt_file,
            ])

        # Tool restrictions per task type
        tools_allowed = allowed_tools or self.settings.allowed_tools
        if tools_allowed:
            for tool in tools_allowed:
                cmd.extend(["--allowedTools", tool])

        tools_disallowed = disallowed_tools or self.settings.disallowed_tools
        if tools_disallowed:
            for tool in tools_disallowed:
                cmd.extend(["--disallowedTools", tool])

        # Add allowed directories
        if allowed_dirs:
            for d in allowed_dirs:
                cmd.extend(["--add-dir", str(d)])

        # Add budget limit if specified
        budget = max_budget_usd or self.settings.max_budget_usd
        if budget:
            cmd.extend(["--max-budget-usd", str(budget)])

        timeout = timeout_seconds or self.settings.timeout_seconds
        stall_timeout = self.settings.stall_timeout_seconds

        logger.debug(f"Invoking Claude CLI with model={model or self.settings.model}")
        logger.debug(f"Working directory: {self.working_dir}")
        logger.debug(f"Prompt length: {len(prompt)} chars")

        start_time = time.time()

        try:
            # Use Popen for stall detection
            process = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=self.working_dir,
                text=True,
            )

            # Send prompt via stdin and close
            stdout_data, stderr_data, was_stalled = self._monitor_process(
                process, prompt, timeout, stall_timeout
            )

            duration = time.time() - start_time

            if was_stalled:
                logger.error(f"Claude CLI stalled after {stall_timeout}s of no output")
                return ClaudeResponse.from_error(
                    error=f"Stalled - no output for {stall_timeout} seconds",
                    duration_seconds=duration,
                )

            if process.returncode == 0:
                # Parse JSON output
                return self._parse_response(stdout_data, duration)
            else:
                logger.error(f"Claude CLI failed: {stderr_data}")
                return ClaudeResponse.from_error(
                    error=stderr_data or f"Exit code {process.returncode}",
                    duration_seconds=duration,
                )

        except subprocess.TimeoutExpired:
            duration = time.time() - start_time
            logger.error(f"Claude CLI timed out after {timeout}s")
            try:
                process.kill()
                process.wait(timeout=5)
            except Exception:
                pass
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

    def _monitor_process(
        self,
        process: subprocess.Popen,
        prompt: str,
        timeout: int,
        stall_timeout: int,
    ) -> tuple[str, str, bool]:
        """Monitor process for output, detecting stalls.

        Returns (stdout, stderr, was_stalled).
        """
        stdout_chunks = []
        stderr_chunks = []
        was_stalled = False

        # Write prompt to stdin in a thread to avoid deadlock
        def write_stdin():
            try:
                process.stdin.write(prompt)
                process.stdin.close()
            except Exception:
                pass

        stdin_thread = threading.Thread(target=write_stdin, daemon=True)
        stdin_thread.start()

        last_output_time = time.time()
        start_time = time.time()

        # Read stdout in a non-blocking way using a thread
        stdout_complete = threading.Event()
        stderr_complete = threading.Event()

        def read_stdout():
            try:
                while True:
                    chunk = process.stdout.read(4096)
                    if not chunk:
                        break
                    stdout_chunks.append(chunk)
                    nonlocal last_output_time
                    last_output_time = time.time()
            except Exception:
                pass
            finally:
                stdout_complete.set()

        def read_stderr():
            try:
                while True:
                    chunk = process.stderr.read(4096)
                    if not chunk:
                        break
                    stderr_chunks.append(chunk)
            except Exception:
                pass
            finally:
                stderr_complete.set()

        stdout_thread = threading.Thread(target=read_stdout, daemon=True)
        stderr_thread = threading.Thread(target=read_stderr, daemon=True)
        stdout_thread.start()
        stderr_thread.start()

        # Monitor for stall and timeout
        while process.poll() is None:
            elapsed = time.time() - start_time
            if elapsed > timeout:
                process.kill()
                break

            stall_duration = time.time() - last_output_time
            if stall_duration > stall_timeout:
                logger.warning(f"Stall detected: no output for {stall_duration:.0f}s")
                was_stalled = True
                process.kill()
                break

            time.sleep(2)  # Check every 2 seconds

        # Wait for threads to finish
        stdout_complete.wait(timeout=10)
        stderr_complete.wait(timeout=10)
        process.wait(timeout=10)

        return ''.join(stdout_chunks), ''.join(stderr_chunks), was_stalled

    def _parse_response(self, stdout: str, duration: float) -> ClaudeResponse:
        """Parse Claude CLI JSON response."""
        try:
            output_data = json.loads(stdout)
            # Find the result event in the array
            if isinstance(output_data, list):
                result_event = None
                for event in output_data:
                    if isinstance(event, dict) and event.get("type") == "result":
                        result_event = event
                        break
                output_data = result_event or (output_data[-1] if output_data else {})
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
            return ClaudeResponse(
                success=True,
                output=stdout,
                duration_seconds=duration,
            )

    def invoke_for_task(
        self,
        prompt: str,
        scope_dirs: list[str],
        timeout_minutes: int = 30,
        max_budget_usd: Optional[float] = None,
        model: Optional[str] = None,
        session_id: Optional[str] = None,
        continue_session: bool = False,
        system_prompt: Optional[str] = None,
        max_turns: Optional[int] = None,
        allowed_tools: Optional[list[str]] = None,
        disallowed_tools: Optional[list[str]] = None,
    ) -> ClaudeResponse:
        """Invoke Claude for a specific task with scope restrictions.

        This is a convenience method that converts task scope to CLI flags
        and passes through Claude Code CLI features.

        Args:
            prompt: The prompt to send to Claude
            scope_dirs: List of directories Claude can access
            timeout_minutes: Timeout in minutes
            max_budget_usd: Optional budget limit
            model: Optional model override (haiku, sonnet, opus)
            session_id: Optional session ID for continuity
            continue_session: If True, continue from session_id
            system_prompt: Optional system prompt to append
            max_turns: Optional max agentic turns
            allowed_tools: Optional list of allowed tools
            disallowed_tools: Optional list of disallowed tools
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
            session_id=session_id,
            continue_session=continue_session,
            system_prompt=system_prompt,
            max_turns=max_turns,
            allowed_tools=allowed_tools,
            disallowed_tools=disallowed_tools,
        )
