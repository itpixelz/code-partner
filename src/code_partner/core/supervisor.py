"""Main supervisor orchestration logic."""

import json
import logging
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from ..config.logging_config import TaskLoggingContext, setup_logging
from ..config.settings import SupervisorSettings, load_settings
from ..models.result import ExecutionResult, PipelineResult
from ..models.task import Task, TaskStatus, TaskType
from ..safety.guards import SafetyGuards
from ..safety.night_mode import NightModeConfig, NightModeEnforcer
from ..validation.pipeline import ValidationPipeline
from .claude_invoker import ClaudeInvoker
from .consistency_checker import ConsistencyChecker
from .context_assembler import ContextAssembler
from .done_when_verifier import DoneWhenVerifier
from .intelligence import ErrorAnalysis, IntelligentSupervisor
from .parallel_executor import ParallelExecutor
from .pattern_detector import PatternDetector
from .prompt_engine import PromptEngine
from .quality_scorer import QualityScorer
from .task_queue import TaskQueue

# ScopeEnforcer imported when needed per-task

logger = logging.getLogger("code_partner.supervisor")


@dataclass
class PreflightResult:
    """Result of pre-flight checks."""
    can_proceed: bool
    reason: Optional[str] = None


@dataclass
class RunStats:
    """Statistics for a supervisor run."""
    processed: int = 0
    completed: int = 0
    failed: int = 0
    escalated: int = 0
    skipped: int = 0
    total_cost_usd: float = 0.0
    cost_by_type: dict = None
    start_time: datetime = None
    end_time: datetime = None

    def __post_init__(self):
        if self.cost_by_type is None:
            self.cost_by_type = {}
        if self.start_time is None:
            self.start_time = datetime.utcnow()

    def to_dict(self) -> dict:
        return {
            "processed": self.processed,
            "completed": self.completed,
            "failed": self.failed,
            "escalated": self.escalated,
            "skipped": self.skipped,
            "total_cost_usd": self.total_cost_usd,
            "cost_by_type": self.cost_by_type,
            "duration_seconds": (
                (self.end_time - self.start_time).total_seconds()
                if self.end_time else None
            ),
        }

    def add_task_cost(self, task_type: TaskType, cost: float) -> None:
        """Track cost by task type."""
        type_name = task_type.value
        if type_name not in self.cost_by_type:
            self.cost_by_type[type_name] = 0.0
        self.cost_by_type[type_name] += cost


class Supervisor:
    """
    Main orchestrator for the Claude Code CLI automation system.

    Responsibilities:
    - Load and manage task queue
    - Execute tasks via Claude CLI
    - Run validation pipeline
    - Implement retry logic with error feedback
    - Enforce safety controls
    - Handle escalation to human
    - Support parallel execution
    - Auto-commit changes on success
    """

    def __init__(self, settings: Optional[SupervisorSettings] = None):
        self.settings = settings or load_settings()

        # Set up logging
        setup_logging(
            level=self.settings.log_level,
            log_file=self.settings.log_file,
        )

        # Initialize components
        self.task_queue = TaskQueue(self.settings.tasks_file)
        self.claude = ClaudeInvoker(
            self.settings.claude,
            self.settings.project_root,
        )
        self.prompt_engine = PromptEngine()
        self.safety = SafetyGuards(self.settings.safety.blocked_patterns)
        self.night_mode = NightModeEnforcer(NightModeConfig(
            enabled=self.settings.safety.night_mode_enabled,
            start_hour=self.settings.safety.night_mode_start_hour,
            end_hour=self.settings.safety.night_mode_end_hour,
            allowed_task_types=self.settings.safety.night_mode_allowed_types,
        ))
        # ScopeEnforcer is created per-task with specific scope

        # Intelligence layer for smarter execution
        self.intelligence = IntelligentSupervisor(self.settings.project_root)

        # Done-when verifier for pre-check skip
        self.verifier = DoneWhenVerifier(self.settings.project_root)

        # Pattern detector for consistent code generation
        self.pattern_detector = PatternDetector(self.settings.project_root)

        # Context assembler for dependency context injection
        self.context_assembler = ContextAssembler(self.settings.project_root)

        # Quality scorer for output verification
        self.quality_scorer = QualityScorer(self.settings.project_root)

        # Consistency checker for post-run verification
        self.consistency_checker = ConsistencyChecker(self.settings.project_root)

        # Checkpoint file for resume capability
        self._checkpoint_file = self.settings.project_root / ".code-partner-checkpoint.json"

        # Session tracking — reuse Claude sessions to keep context alive
        # Instead of a new Claude chat per task, we continue existing sessions
        # so Claude remembers files it already read, patterns it learned, etc.
        self._session_map: dict[str, str] = {}  # task_id -> session_id
        self._scope_sessions: dict[str, str] = {}  # scope_key -> session_id
        self._last_session_id: Optional[str] = None  # most recent session

    def run_loop(
        self,
        max_tasks: Optional[int] = None,
        dry_run: bool = False,
        parallel: int = 1,
        auto_commit: bool = False,
        resume: bool = False,
        on_task_start: Optional[callable] = None,
        on_task_complete: Optional[callable] = None,
    ) -> dict:
        """
        Main execution loop. Process tasks until queue is empty or limit reached.

        Args:
            max_tasks: Maximum number of tasks to process (None = unlimited)
            dry_run: If True, only simulate execution without invoking Claude
            parallel: Number of parallel workers (1 = sequential)
            auto_commit: If True, auto-commit after each successful task
            resume: If True, resume from last checkpoint

        Returns:
            Summary statistics of the run
        """
        stats = RunStats()

        # Resume from checkpoint if requested
        if resume and self._checkpoint_file.exists():
            logger.info("Resuming from checkpoint...")
            self._load_checkpoint()

        logger.info("Starting supervisor loop")
        logger.info(f"Task queue stats: {self.task_queue.get_stats()}")
        logger.info(f"Night mode: {self.night_mode.get_status()}")
        logger.info(f"Parallel workers: {parallel}")
        logger.info(f"Auto-commit: {auto_commit}")

        if parallel > 1:
            # Parallel execution mode
            stats = self._run_parallel_loop(
                max_tasks=max_tasks,
                dry_run=dry_run,
                parallel=parallel,
                auto_commit=auto_commit,
                stats=stats,
                on_task_start=on_task_start,
                on_task_complete=on_task_complete,
            )
        else:
            # Sequential execution mode
            stats = self._run_sequential_loop(
                max_tasks=max_tasks,
                dry_run=dry_run,
                auto_commit=auto_commit,
                stats=stats,
                on_task_start=on_task_start,
                on_task_complete=on_task_complete,
            )

        stats.end_time = datetime.utcnow()

        # Run post-run consistency checks
        all_modified = self._collect_all_modified_files()
        if all_modified:
            logger.info(f"Running consistency checks on {len(all_modified)} modified files...")
            consistency_report = self.consistency_checker.check_all(all_modified)
            if consistency_report.has_issues:
                logger.warning(f"Consistency check found issues:\n{consistency_report.summary()}")
            else:
                logger.info("Consistency checks passed")

        # Clean up checkpoint on successful completion
        if self._checkpoint_file.exists():
            self._checkpoint_file.unlink()

        logger.info(f"Supervisor loop completed: {stats.to_dict()}")
        return stats.to_dict()

    def _run_sequential_loop(
        self,
        max_tasks: Optional[int],
        dry_run: bool,
        auto_commit: bool,
        stats: RunStats,
        on_task_start: Optional[callable] = None,
        on_task_complete: Optional[callable] = None,
    ) -> RunStats:
        """Sequential task execution loop."""
        # Track processed task IDs for dry-run mode
        processed_ids: set[str] = set()

        while True:
            # Check if we've hit the task limit
            if max_tasks and stats.processed >= max_tasks:
                logger.info(f"Reached max tasks limit: {max_tasks}")
                break

            # Get next task (excluding already processed in dry-run mode)
            task = self.task_queue.get_next_task(exclude_ids=processed_ids if dry_run else None)
            if not task:
                logger.info("No more pending tasks")
                break

            # Track this task as processed in dry-run mode
            if dry_run:
                processed_ids.add(task.id)

            # Notify task start
            if on_task_start:
                on_task_start(task)

            # Process the task
            result = self.process_task(task, dry_run=dry_run, auto_commit=auto_commit)
            self._update_stats(stats, task, result, dry_run=dry_run)

            # Notify task complete
            if on_task_complete:
                on_task_complete(task, result, stats)

            # Save checkpoint after each task
            self._save_checkpoint(stats)

        return stats

    def _run_parallel_loop(
        self,
        max_tasks: Optional[int],
        dry_run: bool,
        parallel: int,
        auto_commit: bool,
        stats: RunStats,
        on_task_start: Optional[callable] = None,
        on_task_complete: Optional[callable] = None,
    ) -> RunStats:
        """Parallel task execution loop."""
        executor = ParallelExecutor(max_workers=parallel)
        # Track processed task IDs for dry-run mode
        processed_ids: set[str] = set()

        while True:
            # Check if we've hit the task limit
            if max_tasks and stats.processed >= max_tasks:
                logger.info(f"Reached max tasks limit: {max_tasks}")
                break

            # Get pending tasks (excluding already processed in dry-run mode)
            pending = [
                t for t in self.task_queue.iter_by_status(TaskStatus.PENDING)
                if not dry_run or t.id not in processed_ids
            ]
            if not pending:
                logger.info("No more pending tasks")
                break

            # Find independent tasks that can run in parallel
            completed_ids = self.task_queue.get_completed_ids()
            # In dry-run mode, treat processed IDs as completed for dependency resolution
            effective_completed = completed_ids | (processed_ids if dry_run else set())
            independent_tasks = executor.get_independent_tasks(pending, effective_completed)

            if not independent_tasks:
                logger.warning("No runnable tasks (dependency deadlock?)")
                break

            # Respect max_tasks limit
            if max_tasks:
                remaining = max_tasks - stats.processed
                independent_tasks = independent_tasks[:remaining]

            logger.info(f"Executing batch of {len(independent_tasks)} tasks in parallel")

            # Track these tasks as processed in dry-run mode
            if dry_run:
                for task in independent_tasks:
                    processed_ids.add(task.id)

            # Notify start of batch
            if on_task_start:
                for task in independent_tasks:
                    on_task_start(task)

            # Execute batch in parallel
            def process_with_commit(task: Task) -> ExecutionResult:
                return self.process_task(task, dry_run=dry_run, auto_commit=auto_commit)

            def on_batch_complete(task: Task, result: ExecutionResult) -> None:
                self._update_stats(stats, task, result, dry_run=dry_run)
                if on_task_complete:
                    on_task_complete(task, result, stats)

            executor.execute_parallel(
                tasks=independent_tasks,
                process_func=process_with_commit,
                on_complete=on_batch_complete,
            )

            # Save checkpoint after each batch
            self._save_checkpoint(stats)

        return stats

    def _update_stats(self, stats: RunStats, task: Task, result: ExecutionResult, dry_run: bool = False) -> None:
        """Update stats after task completion."""
        stats.processed += 1
        stats.total_cost_usd += result.total_cost_usd
        stats.add_task_cost(task.type, result.total_cost_usd)

        if result.status == TaskStatus.COMPLETED:
            stats.completed += 1
        elif result.status == TaskStatus.FAILED:
            stats.failed += 1
        elif result.status == TaskStatus.ESCALATED:
            stats.escalated += 1
        elif dry_run and result.status == TaskStatus.PENDING:
            # In dry-run mode, count pending as "simulated completed"
            stats.completed += 1
        else:
            stats.skipped += 1

    def process_task(
        self,
        task: Task,
        dry_run: bool = False,
        auto_commit: bool = False,
    ) -> ExecutionResult:
        """
        Process a single task through the full lifecycle.

        1. Pre-flight checks (safety, night mode)
        2. Capture git state before execution
        3. Execute via Claude CLI
        4. Validate scope (check git diff)
        5. Run validation pipeline
        6. Retry on failure (up to max_retries)
        7. Auto-commit on success if enabled
        8. Escalate if all retries fail
        """
        with TaskLoggingContext(task.id):
            logger.info(f"Processing task: {task.id} ({task.type.value})")
            logger.info(f"Goal: {task.goal}")

            # Pre-flight checks
            preflight = self._preflight_checks(task)
            if not preflight.can_proceed:
                logger.warning(f"Task {task.id} failed preflight: {preflight.reason}")
                self.task_queue.update_status(
                    task.id, TaskStatus.BLOCKED, preflight.reason
                )
                return ExecutionResult(
                    task_id=task.id,
                    status=TaskStatus.BLOCKED,
                    message=preflight.reason or "Preflight check failed",
                )

            # Pre-check: verify if done_when criteria are already met
            verification = self.verifier.verify(task)
            if verification.all_met:
                logger.info(
                    f"Task {task.id} already done "
                    f"(all {len(verification.met)} criteria met) - skipping"
                )
                self.task_queue.update_status(task.id, TaskStatus.COMPLETED)
                task.metadata.skipped_reason = "All done_when criteria already met"
                task.add_log("Skipped - all done_when criteria already satisfied")
                return ExecutionResult(
                    task_id=task.id,
                    status=TaskStatus.COMPLETED,
                    message=f"Pre-check: all {len(verification.met)} criteria already met",
                    attempts=0,
                    total_cost_usd=0.0,
                )
            elif verification.met:
                logger.info(
                    f"Task {task.id}: {len(verification.met)} criteria already met, "
                    f"{len(verification.unmet)} unmet, {len(verification.skipped)} unchecked"
                )

            if dry_run:
                logger.info(f"DRY RUN: Would execute task {task.id}")
                prompt = self.prompt_engine.generate_prompt(task)
                logger.debug(f"Prompt preview:\n{prompt[:500]}...")
                return ExecutionResult(
                    task_id=task.id,
                    status=TaskStatus.PENDING,
                    message="Dry run - no execution",
                )

            # Mark as in progress
            self.task_queue.update_status(task.id, TaskStatus.IN_PROGRESS)

            # Execute with retry loop
            result = self._execute_with_retries(task, auto_commit=auto_commit)

            return result

    def _preflight_checks(self, task: Task) -> PreflightResult:
        """Run all pre-flight checks before task execution."""
        # Night mode check
        can_run, reason = self.night_mode.can_execute_task(task)
        if not can_run:
            return PreflightResult(False, reason)

        # Scope validation - check for protected files
        for file_path in task.scope.files:
            violations = self.safety.check_file_access(Path(file_path))
            if self.safety.has_blocking_violations(violations):
                return PreflightResult(
                    False,
                    f"Protected file in scope: {file_path}",
                )

        return PreflightResult(True, None)

    def _execute_with_retries(
        self,
        task: Task,
        auto_commit: bool = False,
    ) -> ExecutionResult:
        """Execute a task with intelligent retry logic."""
        attempt = 0
        last_error: Optional[str] = None
        last_error_analysis: Optional[ErrorAnalysis] = None
        total_cost = 0.0

        # Get git state before execution
        files_before = self._get_git_status()

        # Analyze task for better execution
        task_insight = self.intelligence.analyze_task(task)
        logger.info(f"Task complexity: {task_insight.complexity}")
        if task_insight.potential_risks:
            logger.info(f"Potential risks: {task_insight.potential_risks}")

        while attempt < task.max_retries:
            attempt += 1
            logger.info(f"Attempt {attempt}/{task.max_retries}")

            # Generate prompt with intelligence, context, and patterns
            if attempt == 1:
                # Detect project patterns (cached after first call)
                project_patterns = self.pattern_detector.detect().to_prompt_section()

                # Gather context from completed dependency tasks
                completed_tasks = {}
                failed_tasks = {}
                for dep_id in task.depends_on:
                    try:
                        dep_task = self.task_queue.get(dep_id)
                        if dep_task.status == TaskStatus.COMPLETED:
                            completed_tasks[dep_id] = dep_task
                        elif dep_task.status in (TaskStatus.FAILED, TaskStatus.ESCALATED):
                            failed_tasks[dep_id] = dep_task
                    except Exception:
                        pass

                prior_context = self.context_assembler.gather_dependency_context(
                    task, completed_tasks, failed_tasks
                )

                # Generate complexity-aware prompt (patterns/context via system prompt)
                base_prompt = self.prompt_engine.generate_prompt_for_complexity(
                    task,
                    complexity=task_insight.complexity,
                    # Patterns and context now go via --append-system-prompt
                    # instead of being embedded in the prompt body
                    prior_context="",
                    project_patterns="",
                )
                # Enhance with gathered intelligence
                prompt = self.intelligence.enhance_prompt(base_prompt, task, task_insight)
            elif last_error_analysis and last_error_analysis.retry_strategy != 'same':
                # Smart retry: include partial diff if available
                partial_diff = self._get_partial_diff(files_before)
                if partial_diff and last_error_analysis.retry_strategy == 'targeted':
                    prompt = self.prompt_engine.generate_retry_with_diff_prompt(
                        task, last_error or "Unknown error", partial_diff, attempt
                    )
                    logger.info("Using retry-with-diff strategy")
                else:
                    # Use intelligent retry prompt based on error analysis
                    prompt = self.intelligence.generate_retry_prompt(
                        task, last_error_analysis,
                        self.prompt_engine.generate_prompt(task), attempt
                    )
                logger.info(f"Using {last_error_analysis.retry_strategy} retry strategy")
            else:
                prompt = self.prompt_engine.generate_smart_retry_prompt(
                    task, last_error or "Unknown error", attempt
                )

            # Check prompt safety
            violations = self.safety.check_prompt(prompt)
            if self.safety.has_blocking_violations(violations):
                logger.error("Safety violation in prompt")
                logger.error(self.safety.format_violations(violations))
                last_error = f"Safety violation: {violations[0].description}"
                task.increment_attempt(last_error)
                continue

            # Invoke Claude with model selection and CLI features
            model = self._select_model_for_task(task, task_insight)
            max_turns = self._select_max_turns(task, task_insight)
            allowed_tools, disallowed_tools = self._select_tools_for_task(task)

            # Session reuse: continue from existing session if available
            session_id, continue_session = self._get_session_for_task(task)

            # Build system prompt — skip patterns/context when continuing
            # a session since Claude already has that context loaded
            system_prompt = self._build_system_prompt(
                project_patterns if attempt == 1 and not continue_session else "",
                prior_context if attempt == 1 and not continue_session else "",
                task,
            )

            logger.info(
                f"Invoking Claude CLI: model={model}, "
                f"max_turns={max_turns}, session={'reuse' if continue_session else 'new'}"
            )
            response = self.claude.invoke_for_task(
                prompt=prompt,
                scope_dirs=task.scope.directories,
                timeout_minutes=task.timeout_minutes,
                model=model,
                session_id=session_id,
                continue_session=continue_session,
                system_prompt=system_prompt if system_prompt else None,
                max_turns=max_turns,
                allowed_tools=allowed_tools,
                disallowed_tools=disallowed_tools,
            )

            # Track session for downstream task reuse
            if response.session_id:
                self._track_session(task, response.session_id)
            total_cost += response.cost_usd
            task.add_cost(response.cost_usd)

            if not response.success:
                last_error = response.error or "Unknown Claude error"
                # Analyze error intelligently
                last_error_analysis = self.intelligence.analyze_error(last_error, task, attempt)
                logger.info(f"Error type: {last_error_analysis.error_type}, strategy: {last_error_analysis.retry_strategy}")
                task.increment_attempt(last_error)
                logger.warning(f"Claude invocation failed: {last_error}")
                continue

            logger.info("Claude completed, checking scope...")

            # Verify scope - check which files were modified
            scope_violations = self._check_scope_violations(task, files_before)
            if scope_violations:
                logger.warning(f"Scope violations detected: {scope_violations}")
                last_error = f"Out-of-scope modifications: {', '.join(scope_violations)}"
                last_error_analysis = self.intelligence.analyze_error(last_error, task, attempt)
                task.increment_attempt(last_error)
                # Log out-of-scope changes (never revert - other processes may be editing)
                self._log_out_of_scope_changes(task, scope_violations)
                continue

            logger.info("Scope check passed, running validation...")

            # Run validation (incremental if possible)
            validation_result = self._run_validation(task, files_before)

            if validation_result.all_passed:
                # Quality check on output
                changed_files = list(self._get_git_status() - files_before)
                quality_report = self.quality_scorer.score_task_output(task, changed_files)
                task.metadata.quality_score = quality_report.score
                task.metadata.modified_files = changed_files
                logger.info(f"Quality score: {quality_report.score:.2f}")

                if not quality_report.is_acceptable and attempt < task.max_retries:
                    # Quality too low - retry with fix prompt
                    fix_guidance = self.quality_scorer.generate_quality_fix_prompt(quality_report)
                    last_error = (
                        f"Quality score {quality_report.score:.2f} "
                        f"below threshold. {fix_guidance}"
                    )
                    last_error_analysis = self.intelligence.analyze_error(last_error, task, attempt)
                    task.increment_attempt(last_error)
                    logger.warning(
                        f"Quality below threshold "
                        f"({quality_report.score:.2f}), retrying..."
                    )
                    continue

                logger.info(f"Task {task.id} completed successfully")
                self.task_queue.update_status(task.id, TaskStatus.COMPLETED)
                task.add_log(
                    f"Completed after {attempt} attempts "
                    f"(quality: {quality_report.score:.2f})"
                )

                # Record successful outcome for learning
                error_type = last_error_analysis.error_type if last_error_analysis else None
                self.intelligence.record_outcome(
                    task, success=True, error_type=error_type, attempts=attempt
                )

                # Auto-commit if enabled
                if auto_commit:
                    self._auto_commit(task)

                return ExecutionResult(
                    task_id=task.id,
                    status=TaskStatus.COMPLETED,
                    message="All validations passed",
                    claude_response=response,
                    validation_result=validation_result,
                    attempts=attempt,
                    total_cost_usd=total_cost,
                )
            else:
                # Validation failed - analyze error intelligently
                last_error = self._format_validation_error(validation_result)
                last_error_analysis = self.intelligence.analyze_error(last_error, task, attempt)
                logger.info(f"Error analysis: {last_error_analysis.error_type}, strategy: {last_error_analysis.retry_strategy}")
                task.increment_attempt(last_error)
                logger.warning(f"Validation failed: {len(validation_result.get_all_errors())} errors")

                # Check if we should escalate early
                if last_error_analysis.retry_strategy == 'escalate':
                    logger.warning("Intelligence suggests escalation")
                    break

        # All retries exhausted - track modified files for downstream awareness
        files_after = self._get_git_status()
        modified_during_task = list(files_after - files_before)
        if modified_during_task:
            task.metadata.modified_files = modified_during_task
            logger.warning(
                f"Task {task.id} failed but modified {len(modified_during_task)} files: "
                f"{', '.join(modified_during_task[:5])}"
            )

        # Escalate
        logger.error(f"Task {task.id} failed after {task.max_retries} attempts")
        self.task_queue.update_status(task.id, TaskStatus.ESCALATED, last_error)

        # Record failed outcome for learning
        error_type = last_error_analysis.error_type if last_error_analysis else 'unknown'
        self.intelligence.record_outcome(
            task, success=False, error_type=error_type, attempts=attempt
        )

        self._escalate_to_human(task, last_error)

        return ExecutionResult(
            task_id=task.id,
            status=TaskStatus.ESCALATED,
            message=f"Failed after {task.max_retries} attempts",
            last_error=last_error,
            attempts=attempt,
            total_cost_usd=total_cost,
        )

    def _select_model_for_task(self, task: Task, insight=None) -> str:
        """Select appropriate model based on task complexity and intelligence analysis."""
        # Check if task has explicit model override
        if task.metadata.assigned_model:
            return task.metadata.assigned_model

        # Use intelligence recommendation (now complexity-aware)
        if insight and insight.recommended_model:
            return insight.recommended_model

        # Fallback: simple keyword-based selection
        goal_lower = task.goal.lower()
        simple_indicators = ['__init__', 'init.py', 'index.ts', 'export', 'register', 'urls']
        if task.type == TaskType.DOCS or any(kw in goal_lower for kw in simple_indicators):
            return "haiku"

        return self.settings.claude.model

    def _select_max_turns(self, task: Task, insight=None) -> int:
        """Select max agentic turns based on task complexity."""
        base = self.settings.claude.max_turns
        if insight:
            complexity = insight.complexity
            if complexity == "simple":
                return min(base, 15)
            elif complexity == "moderate":
                return min(base, 30)
            else:  # complex
                return base
        # Fallback: simple tasks get fewer turns
        if task.type == TaskType.DOCS:
            return min(base, 10)
        return base

    def _select_tools_for_task(
        self, task: Task
    ) -> tuple[Optional[list[str]], Optional[list[str]]]:
        """Select allowed/disallowed tools based on task type."""
        allowed = list(self.settings.claude.allowed_tools)
        disallowed = list(self.settings.claude.disallowed_tools)

        # Docs tasks don't need Bash
        if task.type == TaskType.DOCS and "Bash" in allowed:
            allowed.remove("Bash")

        # Test tasks need Bash for running tests
        if task.type == TaskType.TEST and "Bash" not in allowed:
            allowed.append("Bash")

        return allowed if allowed else None, disallowed if disallowed else None

    def _build_system_prompt(
        self, project_patterns: str, prior_context: str, task: Task
    ) -> str:
        """Build system prompt for --append-system-prompt CLI flag.

        Moves project patterns and context from prompt body to system prompt,
        keeping the main prompt focused on the task itself.
        """
        sections = []

        if project_patterns:
            sections.append(
                f"## Project Patterns\nFollow these conventions:\n{project_patterns}"
            )

        if prior_context:
            sections.append(
                f"## Prior Work (from dependency tasks)\n{prior_context}"
            )

        # Task-specific scope rules
        if task.scope.exclude:
            excluded = ", ".join(task.scope.exclude)
            sections.append(
                f"## Excluded Files\nDo NOT modify these files: {excluded}"
            )

        return "\n\n".join(sections)

    def _get_session_for_task(
        self, task: Task
    ) -> tuple[Optional[str], bool]:
        """Pick the best existing Claude session to continue from.

        Strategy (in priority order):
        1. Direct dependency session — Claude already knows the code this task builds on
        2. Same-scope session — Claude already read the same files/directories
        3. Last session used — Claude at least has project-level context

        This avoids starting a brand new Claude chat for every task, which wastes
        time re-reading files and loses all accumulated context.
        """
        if not self.settings.claude.session_reuse:
            return None, False

        # 1. Direct dependency — best match, Claude built the code we depend on
        for dep_id in reversed(task.depends_on):
            if dep_id in self._session_map:
                session_id = self._session_map[dep_id]
                logger.info(
                    f"Continuing session from dependency {dep_id} "
                    f"(session {session_id[:12]}...)"
                )
                return session_id, True

        # 2. Same scope area — Claude already read these files/dirs
        scope_key = self._scope_key(task)
        if scope_key in self._scope_sessions:
            session_id = self._scope_sessions[scope_key]
            logger.info(
                f"Continuing session from same scope area "
                f"(session {session_id[:12]}...)"
            )
            return session_id, True

        # 3. Last session — Claude at least has project-level context
        if self._last_session_id:
            logger.info(
                f"Continuing last session "
                f"(session {self._last_session_id[:12]}...)"
            )
            return self._last_session_id, True

        logger.info("Starting fresh Claude session (first task)")
        return None, False

    def _track_session(self, task: Task, session_id: str) -> None:
        """Record session for future task reuse."""
        self._session_map[task.id] = session_id
        self._scope_sessions[self._scope_key(task)] = session_id
        self._last_session_id = session_id

    @staticmethod
    def _scope_key(task: Task) -> str:
        """Generate a key representing the task's scope area.

        Tasks in the same directory share a scope key, so they can reuse
        Claude sessions that already have context for that area.
        """
        # Use the first directory as the primary scope identifier
        if task.scope.directories:
            # Group by top-level app/module directory
            first_dir = task.scope.directories[0]
            # e.g., "src/components/" -> "src/components/"
            return first_dir
        if task.scope.files:
            # Use the directory of the first file
            from pathlib import PurePosixPath
            return str(PurePosixPath(task.scope.files[0]).parent)
        return "project-root"

    def _get_git_status(self) -> set[str]:
        """Get set of currently modified files from git."""
        try:
            result = subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=self.settings.project_root,
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode != 0:
                return set()

            files = set()
            for line in result.stdout.strip().split("\n"):
                if line:
                    # Parse git status output (format: "XY filename")
                    parts = line.split(maxsplit=1)
                    if len(parts) >= 2:
                        files.add(parts[1].strip())
            return files
        except Exception as e:
            logger.warning(f"Failed to get git status: {e}")
            return set()

    def _check_scope_violations(
        self,
        task: Task,
        files_before: set[str],
    ) -> list[str]:
        """Check if any out-of-scope files were modified."""
        files_after = self._get_git_status()
        newly_modified = files_after - files_before

        if not newly_modified:
            return []

        # Check each newly modified file against scope
        violations = []
        allowed_dirs = set(task.scope.directories)
        allowed_files = set(task.scope.files)

        for file_path in newly_modified:
            # Check if file is explicitly allowed
            if file_path in allowed_files:
                continue

            # Check if file is in allowed directory
            in_scope = False
            for allowed_dir in allowed_dirs:
                if file_path.startswith(allowed_dir.rstrip("/") + "/"):
                    in_scope = True
                    break
                if file_path.startswith(allowed_dir):
                    in_scope = True
                    break

            if not in_scope:
                violations.append(file_path)

        return violations

    def _get_partial_diff(self, files_before: set[str]) -> str:
        """Get git diff of changes made since files_before snapshot."""
        try:
            result = subprocess.run(
                ["git", "diff"],
                cwd=self.settings.project_root,
                capture_output=True,
                text=True,
                timeout=15,
            )
            if result.returncode == 0 and result.stdout.strip():
                return result.stdout[:10000]  # Cap at 10KB
        except Exception as e:
            logger.debug(f"Failed to get partial diff: {e}")
        return ""

    def _log_out_of_scope_changes(self, task: Task, files: list[str]) -> None:
        """Log out-of-scope file modifications (never revert - other processes may edit same files)."""
        for file_path in files:
            logger.warning(f"Out-of-scope change detected: {file_path}")
        task.add_log(
            f"Out-of-scope files modified (not reverted): "
            f"{', '.join(files)}"
        )

    def _run_validation(
        self,
        task: Task,
        files_before: set[str],
    ) -> PipelineResult:
        """Run the validation pipeline for a task with incremental support."""
        # Get changed files for incremental validation
        files_after = self._get_git_status()
        changed_files = list(files_after - files_before)

        # Determine which tests to run
        test_scope = self._determine_test_scope(task, changed_files)

        pipeline = ValidationPipeline(
            working_dir=self.settings.project_root,
            validators=task.validators,
            fail_fast=self.settings.validation.fail_fast,
        )
        return pipeline.run(test_scope if test_scope else None)

    def _determine_test_scope(
        self,
        task: Task,
        changed_files: list[str],
    ) -> Optional[list[str]]:
        """Determine which test files to run based on changed files."""
        if not changed_files:
            return task.scope.files if task.scope.files else None

        # Map source files to test files
        test_files = []

        for src_file in changed_files:
            # Skip test files themselves
            if "test" in src_file.lower():
                test_files.append(src_file)
                continue

            # Convert source file to test file pattern
            # e.g., src/validators.py -> tests/test_validators.py
            base_name = Path(src_file).stem
            possible_tests = [
                f"tests/test_{base_name}.py",
                f"test/test_{base_name}.py",
                f"tests/{base_name}_test.py",
            ]

            for test_path in possible_tests:
                full_path = self.settings.project_root / test_path
                if full_path.exists():
                    test_files.append(test_path)
                    break

        # If we found specific test files, use them
        if test_files:
            logger.info(f"Running incremental tests: {test_files}")
            return test_files

        # Fall back to task scope or full suite
        return task.scope.files if task.scope.files else None

    def _format_validation_error(self, validation_result: PipelineResult) -> str:
        """Format validation errors for smart retry prompts."""
        errors = validation_result.get_all_errors()

        # Categorize errors
        test_failures = []
        syntax_errors = []
        import_errors = []
        lint_errors = []
        other_errors = []

        for error in errors:
            error_lower = error.lower()
            if "failed" in error_lower or "assert" in error_lower:
                test_failures.append(error)
            elif "syntax" in error_lower or "invalid syntax" in error_lower:
                syntax_errors.append(error)
            elif "import" in error_lower or "module" in error_lower:
                import_errors.append(error)
            elif any(code in error for code in ["E501", "W", "F", "C"]):
                lint_errors.append(error)
            else:
                other_errors.append(error)

        # Build structured error message
        sections = []

        if test_failures:
            sections.append("TEST FAILURES:\n" + "\n".join(test_failures[:5]))

        if syntax_errors:
            sections.append("SYNTAX ERRORS:\n" + "\n".join(syntax_errors[:3]))

        if import_errors:
            sections.append("IMPORT ERRORS:\n" + "\n".join(import_errors[:3]))

        if lint_errors:
            sections.append("LINT ERRORS:\n" + "\n".join(lint_errors[:5]))

        if other_errors:
            sections.append("OTHER ERRORS:\n" + "\n".join(other_errors[:3]))

        return validation_result.summary + "\n\n" + "\n\n".join(sections)

    def _auto_commit(self, task: Task) -> None:
        """Auto-commit changes for a completed task."""
        try:
            # Get list of changed files
            result = subprocess.run(
                ["git", "diff", "--name-only", "--cached"],
                cwd=self.settings.project_root,
                capture_output=True,
                text=True,
                timeout=10,
            )

            # Stage all changes
            subprocess.run(
                ["git", "add", "-A"],
                cwd=self.settings.project_root,
                capture_output=True,
                timeout=10,
            )

            # Generate commit message
            commit_msg = self._generate_commit_message(task)

            # Commit
            result = subprocess.run(
                ["git", "commit", "-m", commit_msg],
                cwd=self.settings.project_root,
                capture_output=True,
                text=True,
                timeout=30,
            )

            if result.returncode == 0:
                logger.info(f"Auto-committed: {commit_msg[:50]}...")
            else:
                logger.warning(f"Git commit failed: {result.stderr}")

        except Exception as e:
            logger.warning(f"Auto-commit failed: {e}")

    def _generate_commit_message(self, task: Task) -> str:
        """Generate a meaningful commit message for a task."""
        # Map task types to conventional commit prefixes
        prefix_map = {
            TaskType.FIX: "fix",
            TaskType.FEATURE: "feat",
            TaskType.REFACTOR: "refactor",
            TaskType.TEST: "test",
            TaskType.DOCS: "docs",
        }

        prefix = prefix_map.get(task.type, "chore")

        # Extract scope from task files
        scope = ""
        if task.scope.files:
            first_file = Path(task.scope.files[0]).stem
            scope = f"({first_file})"

        # Create message
        goal_short = task.goal[:50].replace("\n", " ")
        return f"{prefix}{scope}: {goal_short}\n\nTask ID: {task.id}"

    def _escalate_to_human(self, task: Task, error: Optional[str]) -> None:
        """Handle escalation when task cannot be completed."""
        logger.error("=" * 60)
        logger.error(f"ESCALATION: Task {task.id} requires human intervention")
        logger.error(f"Type: {task.type.value}")
        logger.error(f"Goal: {task.goal}")
        logger.error(f"Attempts: {task.metadata.attempts}")
        if error:
            logger.error(f"Last error:\n{error[:500]}")
        logger.error("=" * 60)

    def _save_checkpoint(self, stats: RunStats) -> None:
        """Save current progress to checkpoint file."""
        try:
            checkpoint = {
                "timestamp": datetime.utcnow().isoformat(),
                "stats": stats.to_dict(),
            }
            with open(self._checkpoint_file, "w") as f:
                json.dump(checkpoint, f, indent=2)
        except Exception as e:
            logger.warning(f"Failed to save checkpoint: {e}")

    def _load_checkpoint(self) -> Optional[RunStats]:
        """Load progress from checkpoint file."""
        try:
            with open(self._checkpoint_file) as f:
                checkpoint = json.load(f)
            logger.info(f"Loaded checkpoint from {checkpoint['timestamp']}")
            return checkpoint.get("stats")
        except Exception as e:
            logger.warning(f"Failed to load checkpoint: {e}")
            return None

    def run_single_task(self, task_id: str, dry_run: bool = False) -> ExecutionResult:
        """Run a specific task by ID."""
        task = self.task_queue.get(task_id)
        return self.process_task(task, dry_run=dry_run)

    def _collect_all_modified_files(self) -> list[str]:
        """Collect all files modified by completed tasks."""
        modified = set()
        for task in self.task_queue.iter_by_status(TaskStatus.COMPLETED):
            if task.metadata.modified_files:
                modified.update(task.metadata.modified_files)
        return list(modified)

    def get_status(self) -> dict:
        """Get current supervisor status."""
        return {
            "task_stats": self.task_queue.get_stats(),
            "night_mode": self.night_mode.get_status(),
            "project_root": str(self.settings.project_root),
            "tasks_file": str(self.settings.tasks_file),
        }
