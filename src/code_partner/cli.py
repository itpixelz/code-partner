"""Command-line interface for the supervisor."""

import argparse
import json
import subprocess
import sys
import logging
from datetime import datetime
from pathlib import Path

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn
from rich.live import Live
from rich.layout import Layout
from rich.text import Text

from .core.task_queue import TaskQueue, create_initial_tasks_file
from .config.settings import load_settings
from .validation.pipeline import ValidationPipeline

console = Console()


class QuietSupervisor:
    """Wrapper that runs supervisor with clean progress output."""

    def __init__(self, supervisor, console):
        self.supervisor = supervisor
        self.console = console
        self.progress = None
        self.main_task = None
        self.active_tasks: dict[str, str] = {}  # task_id -> status
        self.completed_tasks: list[tuple[str, bool, float]] = []  # (task_id, success, cost)
        self.start_time = None

    def run_with_progress(self, max_tasks=None, dry_run=False, parallel=1, auto_commit=False, resume=False):
        """Run supervisor with nice progress display."""
        import time
        self.start_time = time.time()

        # Suppress logging to console during run (including submodules)
        logging.getLogger("code_partner").setLevel(logging.ERROR)

        queue = self.supervisor.task_queue
        from .models.task import TaskStatus
        total_pending = sum(1 for _ in queue.iter_by_status(TaskStatus.PENDING))

        if max_tasks:
            total_pending = min(total_pending, max_tasks)

        self.console.print()
        self.console.print(Panel.fit(
            "[bold cyan]Code Partner[/bold cyan] - Automated Task Execution",
            border_style="cyan"
        ))
        self.console.print()

        if dry_run:
            self.console.print("[yellow]DRY RUN MODE[/yellow] - No changes will be made\n")

        if parallel > 1:
            self.console.print(f"[cyan]Parallel Mode:[/cyan] {parallel} workers\n")

        with Progress(
            SpinnerColumn(),
            TextColumn("[bold blue]{task.description}"),
            BarColumn(complete_style="green", finished_style="green"),
            TaskProgressColumn(),
            TextColumn("•"),
            TextColumn("[green]${task.fields[cost]:.2f}[/green]"),
            TextColumn("•"),
            TextColumn("[dim]{task.fields[elapsed]}[/dim]"),
            console=self.console,
            transient=False,
            refresh_per_second=4,
        ) as progress:
            self.progress = progress

            self.main_task = progress.add_task(
                f"Starting...",
                total=total_pending,
                cost=0.0,
                elapsed="0:00"
            )

            def format_elapsed():
                elapsed = int(time.time() - self.start_time)
                mins, secs = divmod(elapsed, 60)
                return f"{mins}:{secs:02d}"

            def on_task_start(task):
                """Called when a task starts processing."""
                self.active_tasks[task.id] = "running"

                # Build status line showing all active tasks
                active_str = " | ".join([f"[yellow]⟳[/yellow] {tid}" for tid in self.active_tasks.keys()])

                progress.update(
                    self.main_task,
                    description=f"Running: {active_str}",
                    elapsed=format_elapsed()
                )

                # Print task start
                task_desc = task.goal[:50] + "..." if len(task.goal) > 50 else task.goal
                progress.console.print(
                    f"  [yellow]▶[/yellow] [cyan]{task.id}[/cyan] [dim]({task.type.value})[/dim]: {task_desc}",
                    highlight=False
                )

            def on_task_complete(task, result, stats):
                """Called when a task completes."""
                # Remove from active, add to completed
                self.active_tasks.pop(task.id, None)
                is_success = result.status.value in ("completed", "pending")
                self.completed_tasks.append((task.id, is_success, result.total_cost_usd))

                # Print completion status
                status_icon = "[green]✓[/green]" if is_success else "[red]✗[/red]"
                cost_str = f"[dim]${result.total_cost_usd:.2f}[/dim]" if result.total_cost_usd > 0 else ""
                progress.console.print(
                    f"  {status_icon} [cyan]{task.id}[/cyan] {cost_str}",
                    highlight=False
                )

                # Update progress bar
                completed_count = stats.completed + stats.failed + stats.escalated
                if self.active_tasks:
                    active_str = " | ".join([f"[yellow]⟳[/yellow] {tid}" for tid in self.active_tasks.keys()])
                    desc = f"Running: {active_str}"
                else:
                    desc = f"[green]Completed {completed_count}/{total_pending}[/green]"

                progress.update(
                    self.main_task,
                    completed=completed_count,
                    cost=stats.total_cost_usd,
                    description=desc,
                    elapsed=format_elapsed()
                )

            # Run the actual supervisor loop with callbacks
            stats = self.supervisor.run_loop(
                max_tasks=max_tasks,
                dry_run=dry_run,
                parallel=parallel,
                auto_commit=auto_commit,
                resume=resume,
                on_task_start=on_task_start,
                on_task_complete=on_task_complete,
            )

            # Final update
            success = stats['completed']
            failed = stats['failed'] + stats['escalated']
            if failed > 0:
                final_desc = f"[green]✓ {success} passed[/green] • [red]✗ {failed} failed[/red]"
            else:
                final_desc = f"[green]✓ {success} tasks completed[/green]"

            progress.update(
                self.main_task,
                completed=total_pending,
                description=final_desc,
                cost=stats["total_cost_usd"],
                elapsed=format_elapsed()
            )

        return stats


def cmd_run(args: argparse.Namespace) -> int:
    """Run the supervisor loop."""
    try:
        from .core.supervisor import Supervisor

        settings = load_settings(args.config if args.config else None)

        # Suppress all logging before supervisor init in non-verbose mode
        if not args.verbose:
            logging.getLogger("code_partner").setLevel(logging.CRITICAL)

        supervisor = Supervisor(settings)

        # Re-apply log suppression after supervisor init (which calls setup_logging)
        if not args.verbose:
            logging.getLogger("code_partner").setLevel(logging.CRITICAL)
            # Remove all handlers to prevent any console output
            for handler in logging.getLogger("code_partner").handlers[:]:
                logging.getLogger("code_partner").removeHandler(handler)

        if args.task_id:
            # Run a specific task - show minimal output
            console.print(f"\n[bold]Running task:[/bold] {args.task_id}\n")

            with console.status(f"[cyan]Executing {args.task_id}...[/cyan]"):
                result = supervisor.run_single_task(args.task_id, dry_run=args.dry_run)

            _print_task_result(result)
            return 0 if result.status.value == "completed" else 1
        else:
            # Run the loop with progress display
            if args.verbose:
                # Verbose mode - show all logs
                console.print("[bold]Starting supervisor loop...[/bold]")
                stats = supervisor.run_loop(
                    max_tasks=args.max_tasks,
                    dry_run=args.dry_run,
                    parallel=args.parallel,
                    auto_commit=args.auto_commit,
                    resume=args.resume,
                )
            else:
                # Clean progress mode
                quiet = QuietSupervisor(supervisor, console)
                stats = quiet.run_with_progress(
                    max_tasks=args.max_tasks,
                    dry_run=args.dry_run,
                    parallel=args.parallel,
                    auto_commit=args.auto_commit,
                    resume=args.resume,
                )

            # Print summary
            _print_run_summary(stats)

            return 0 if stats["failed"] == 0 and stats["escalated"] == 0 else 1

    except FileNotFoundError as e:
        console.print(f"[red]Error:[/red] {e}")
        return 1
    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted by user[/yellow]")
        return 130
    except Exception as e:
        console.print(f"[red]Error:[/red] {e}")
        if args.verbose:
            console.print_exception()
        return 1


def _print_task_result(result) -> None:
    """Print result of a single task."""
    status = result.status.value
    color = {
        "completed": "green",
        "failed": "red",
        "escalated": "yellow",
        "blocked": "magenta",
    }.get(status, "white")

    console.print(f"Status: [{color}]{status}[/{color}]")

    if result.total_cost_usd > 0:
        console.print(f"Cost: [green]${result.total_cost_usd:.4f}[/green]")

    if result.attempts > 0:
        console.print(f"Attempts: {result.attempts}")

    if result.last_error and status != "completed":
        console.print(f"\n[red]Error:[/red] {result.last_error[:200]}...")


def _print_run_summary(stats: dict) -> None:
    """Print a formatted run summary."""
    console.print()

    # Create summary table
    table = Table(title="Run Summary", show_header=False, box=None, padding=(0, 2))
    table.add_column("Metric", style="cyan")
    table.add_column("Value", justify="right")

    table.add_row("Completed", f"[green]{stats['completed']}[/green]")
    table.add_row("Failed", f"[red]{stats['failed']}[/red]" if stats['failed'] > 0 else "0")
    table.add_row("Escalated", f"[yellow]{stats['escalated']}[/yellow]" if stats['escalated'] > 0 else "0")
    table.add_row("Total Cost", f"[green]${stats['total_cost_usd']:.4f}[/green]")

    if stats.get('duration_seconds'):
        duration = stats['duration_seconds']
        if duration >= 60:
            minutes = int(duration // 60)
            seconds = int(duration % 60)
            table.add_row("Duration", f"{minutes}m {seconds}s")
        else:
            table.add_row("Duration", f"{duration:.1f}s")

    console.print(table)

    # Cost breakdown if available
    if stats.get('cost_by_type') and len(stats['cost_by_type']) > 1:
        console.print("\n[dim]Cost by type:[/dim]", end=" ")
        parts = [f"{t}: ${c:.2f}" for t, c in sorted(stats['cost_by_type'].items())]
        console.print("[dim]" + " • ".join(parts) + "[/dim]")

    console.print()


def cmd_status(args: argparse.Namespace) -> int:
    """Show task queue status."""
    try:
        settings = load_settings()
        queue = TaskQueue(settings.tasks_file)

        stats = queue.get_stats()
        total = sum(stats.values())

        console.print()

        # Compact status display
        completed = stats.get('completed', 0)
        pending = stats.get('pending', 0)
        failed = stats.get('failed', 0) + stats.get('escalated', 0)
        in_progress = stats.get('in_progress', 0)

        status_line = []
        if completed > 0:
            status_line.append(f"[green]✓ {completed} done[/green]")
        if pending > 0:
            status_line.append(f"[dim]{pending} pending[/dim]")
        if in_progress > 0:
            status_line.append(f"[yellow]⟳ {in_progress} running[/yellow]")
        if failed > 0:
            status_line.append(f"[red]✗ {failed} failed[/red]")

        console.print(Panel(
            " • ".join(status_line) if status_line else "[dim]No tasks[/dim]",
            title=f"[bold]Tasks ({total})[/bold]",
            border_style="blue"
        ))

        if args.verbose:
            console.print()
            for task in queue.iter_all():
                status_icon = {
                    "pending": "[dim]○[/dim]",
                    "in_progress": "[yellow]◐[/yellow]",
                    "completed": "[green]●[/green]",
                    "failed": "[red]✗[/red]",
                    "escalated": "[red]![/red]",
                    "blocked": "[magenta]◌[/magenta]",
                }.get(task.status.value, "○")

                type_badge = f"[dim]{task.type.value}[/dim]"
                goal_short = task.goal[:50] + "..." if len(task.goal) > 50 else task.goal

                console.print(f"  {status_icon} [cyan]{task.id}[/cyan] {type_badge}")
                console.print(f"    [dim]{goal_short}[/dim]")

        console.print()
        return 0

    except FileNotFoundError:
        console.print("[yellow]No tasks.json found. Run 'code-partner init' to create one.[/yellow]")
        return 1


def cmd_validate(args: argparse.Namespace) -> int:
    """Run validators without Claude."""
    settings = load_settings()

    validators = args.validators or settings.validation.default_validators

    console.print(f"\n[bold]Running validators:[/bold] {', '.join(validators)}\n")

    with console.status("[cyan]Validating...[/cyan]"):
        pipeline = ValidationPipeline(
            working_dir=settings.project_root,
            validators=validators,
        )
        result = pipeline.run()

    if result.all_passed:
        console.print("[green]✓ All validators passed[/green]\n")
    else:
        console.print("[red]✗ Validation failed[/red]\n")
        for r in result.results:
            if not r.passed:
                console.print(f"  [red]{r.validator_name}:[/red]")
                for err in r.errors[:5]:
                    console.print(f"    {err[:80]}")

    return 0 if result.all_passed else 1


def cmd_init(args: argparse.Namespace) -> int:
    """Initialize a new tasks.json."""
    path = Path(args.path) if args.path else Path("tasks.json")

    if path.exists() and not args.force:
        console.print(f"[yellow]{path} already exists. Use --force to overwrite.[/yellow]")
        return 1

    create_initial_tasks_file(path)
    console.print(f"[green]✓ Created {path}[/green]")
    console.print("[dim]Edit this file to add your tasks.[/dim]")
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    """Show details of a specific task."""
    try:
        settings = load_settings()
        queue = TaskQueue(settings.tasks_file)
        task = queue.get(args.task_id)

        console.print()
        console.print(Panel(
            f"[bold]{task.goal}[/bold]",
            title=f"[cyan]{task.id}[/cyan] ({task.type.value})",
            subtitle=f"Status: {task.status.value} • Priority: {task.priority.value}",
            border_style="blue"
        ))

        if task.scope.files:
            console.print("\n[bold]Files:[/bold]", ", ".join(task.scope.files))

        if task.constraints:
            console.print("\n[bold]Constraints:[/bold]")
            for c in task.constraints:
                console.print(f"  • {c}")

        if task.done_when:
            console.print("\n[bold]Done when:[/bold]")
            for d in task.done_when:
                console.print(f"  • {d}")

        if task.metadata.total_cost_usd > 0:
            console.print(f"\n[bold]Cost:[/bold] ${task.metadata.total_cost_usd:.4f}")

        if task.metadata.last_error:
            console.print(f"\n[red]Last Error:[/red]\n{task.metadata.last_error[:300]}...")

        console.print()
        return 0

    except Exception as e:
        console.print(f"[red]Error:[/red] {e}")
        return 1


def cmd_analytics(args: argparse.Namespace) -> int:
    """Show analytics and metrics."""
    try:
        settings = load_settings()
        queue = TaskQueue(settings.tasks_file)

        # Collect metrics
        total_tasks = len(queue)
        from .models.task import TaskStatus
        completed = sum(1 for t in queue.iter_all() if t.status == TaskStatus.COMPLETED)
        failed = sum(1 for t in queue.iter_all() if t.status in (TaskStatus.FAILED, TaskStatus.ESCALATED))

        # Calculate costs by type
        cost_by_type: dict[str, float] = {}
        total_cost = 0.0

        for task in queue.iter_all():
            task_type = task.type.value
            cost = task.metadata.total_cost_usd
            total_cost += cost
            cost_by_type[task_type] = cost_by_type.get(task_type, 0.0) + cost

        console.print()
        console.print(Panel.fit("[bold]Analytics[/bold]", border_style="cyan"))
        console.print()

        # Summary
        success_rate = (completed / total_tasks * 100) if total_tasks > 0 else 0
        console.print(f"  Tasks: [cyan]{total_tasks}[/cyan] total, [green]{completed}[/green] completed, [red]{failed}[/red] failed")
        console.print(f"  Success Rate: [{'green' if success_rate > 90 else 'yellow'}]{success_rate:.0f}%[/]")
        console.print(f"  Total Cost: [green]${total_cost:.4f}[/green]")

        # Cost breakdown
        if cost_by_type:
            console.print("\n  [bold]By Type:[/bold]")
            for task_type, cost in sorted(cost_by_type.items(), key=lambda x: -x[1]):
                bar_len = int(cost / max(cost_by_type.values()) * 20) if cost_by_type else 0
                bar = "█" * bar_len + "░" * (20 - bar_len)
                console.print(f"    {task_type:10} [dim]{bar}[/dim] ${cost:.4f}")

        console.print()
        return 0

    except Exception as e:
        console.print(f"[red]Error:[/red] {e}")
        return 1


def cmd_import_github(args: argparse.Namespace) -> int:
    """Import GitHub issues as tasks."""
    try:
        repo = args.repo
        if "github.com" in repo:
            parts = repo.rstrip("/").split("/")
            repo = f"{parts[-2]}/{parts[-1]}"

        console.print(f"\n[bold]Importing from:[/bold] {repo}\n")

        with console.status("[cyan]Fetching issues...[/cyan]"):
            result = subprocess.run(
                ["gh", "issue", "list", "--repo", repo, "--json",
                 "number,title,body,labels", "--limit", str(args.limit)],
                capture_output=True,
                text=True,
                timeout=30,
            )

        if result.returncode != 0:
            console.print(f"[red]Failed:[/red] {result.stderr}")
            return 1

        issues = json.loads(result.stdout)

        # Convert to tasks
        tasks = []
        for issue in issues:
            labels = [l["name"].lower() for l in issue.get("labels", [])]

            task_type = "feature"
            if "bug" in labels:
                task_type = "fix"
            elif "test" in labels:
                task_type = "test"
            elif "docs" in labels or "documentation" in labels:
                task_type = "docs"

            priority = "medium"
            if "critical" in labels or "urgent" in labels:
                priority = "critical"
            elif "high" in labels:
                priority = "high"
            elif "low" in labels:
                priority = "low"

            tasks.append({
                "id": f"gh-{issue['number']}",
                "type": task_type,
                "status": "pending",
                "priority": priority,
                "goal": f"{issue['title']}\n\n{issue.get('body', '')[:500]}",
                "scope": {"files": [], "directories": ["src/"], "exclude": []},
                "constraints": [f"GitHub Issue #{issue['number']}"],
                "done_when": ["Implementation complete", "Tests pass"],
                "validators": ["pytest"],
                "safety": "needs-review",
                "max_retries": 3,
                "timeout_minutes": 30,
                "depends_on": []
            })

        # Load and update tasks file
        settings = load_settings()
        if settings.tasks_file.exists():
            with open(settings.tasks_file, "r") as f:
                data = json.load(f)
        else:
            data = {"version": "1.0", "tasks": []}

        existing_ids = {t["id"] for t in data.get("tasks", [])}
        added = 0

        for task in tasks:
            if task["id"] not in existing_ids:
                data["tasks"].append(task)
                added += 1
                console.print(f"  [green]+[/green] {task['id']}: {task['goal'].split(chr(10))[0][:50]}...")

        with open(settings.tasks_file, "w") as f:
            json.dump(data, f, indent=2)

        console.print(f"\n[green]Added {added} tasks[/green]\n")
        return 0

    except FileNotFoundError:
        console.print("[red]gh CLI not found.[/red] Install from https://cli.github.com/")
        return 1
    except Exception as e:
        console.print(f"[red]Error:[/red] {e}")
        return 1


def cmd_reset(args: argparse.Namespace) -> int:
    """Reset task statuses."""
    try:
        settings = load_settings()
        queue = TaskQueue(settings.tasks_file)
        from .models.task import TaskStatus

        reset_count = 0

        if args.task_id:
            queue.update_status(args.task_id, TaskStatus.PENDING)
            reset_count = 1
        elif args.failed:
            for task in list(queue.iter_by_status(TaskStatus.FAILED)):
                queue.update_status(task.id, TaskStatus.PENDING)
                reset_count += 1
            for task in list(queue.iter_by_status(TaskStatus.ESCALATED)):
                queue.update_status(task.id, TaskStatus.PENDING)
                reset_count += 1
        elif args.all:
            for task in queue.iter_all():
                if task.status != TaskStatus.PENDING:
                    queue.update_status(task.id, TaskStatus.PENDING)
                    reset_count += 1

        console.print(f"[green]Reset {reset_count} tasks[/green]")
        return 0

    except Exception as e:
        console.print(f"[red]Error:[/red] {e}")
        return 1


def cmd_generate(args: argparse.Namespace) -> int:
    """Generate tasks using Claude CLI."""
    try:
        import subprocess
        import json

        settings = load_settings()

        # Build the prompt for Claude
        prompt = f"""Analyze this codebase and generate tasks in JSON format.

Goal: {args.goal}

Generate tasks as a JSON array. Each task should have this structure:
{{
  "id": "short-kebab-case-id",
  "type": "fix|feature|refactor|test|docs",
  "priority": "critical|high|medium|low",
  "goal": "Clear description of what to do",
  "scope": {{
    "files": ["specific/files/to/modify.py"],
    "directories": ["src/"],
    "exclude": []
  }},
  "constraints": ["Important constraints"],
  "done_when": ["Success criteria"],
  "validators": ["pytest"],
  "max_retries": 3,
  "timeout_minutes": 10,
  "depends_on": []
}}

IMPORTANT:
- Output ONLY valid JSON array, no markdown, no explanation
- Be specific about files to modify
- Create focused, atomic tasks
- Set realistic priorities
- Include proper dependencies between tasks

Generate {args.count} tasks."""

        console.print(f"\n[bold]Generating tasks with Claude CLI...[/bold]")
        console.print(f"[dim]Goal: {args.goal}[/dim]\n")

        with console.status("[cyan]Claude is analyzing the codebase...[/cyan]"):
            result = subprocess.run(
                ["claude", "--print", "--output-format", "json", "--dangerously-skip-permissions"],
                input=prompt,
                text=True,
                capture_output=True,
                timeout=300,  # 5 minutes
                cwd=settings.project_root,
            )

        if result.returncode != 0:
            console.print(f"[red]Claude CLI failed:[/red] {result.stderr}")
            return 1

        # Parse Claude's response
        try:
            response = json.loads(result.stdout)
            claude_output = response.get("result", "")
        except json.JSONDecodeError:
            claude_output = result.stdout

        # Extract JSON array from Claude's output
        # Try to find JSON array in the response
        import re
        json_match = re.search(r'\[[\s\S]*\]', claude_output)
        if not json_match:
            console.print("[red]Could not find JSON array in Claude's response[/red]")
            console.print(f"[dim]Response: {claude_output[:500]}...[/dim]")
            return 1

        try:
            new_tasks = json.loads(json_match.group())
        except json.JSONDecodeError as e:
            console.print(f"[red]Invalid JSON from Claude:[/red] {e}")
            return 1

        # Validate and add default fields
        for task in new_tasks:
            task.setdefault("status", "pending")
            task.setdefault("safety", "safe-auto")
            task.setdefault("metadata", {})

        # Load existing tasks
        if settings.tasks_file.exists():
            with open(settings.tasks_file, "r") as f:
                data = json.load(f)
        else:
            data = {"version": "1.0", "tasks": []}

        existing_ids = {t["id"] for t in data.get("tasks", [])}
        added = 0

        for task in new_tasks:
            if task["id"] not in existing_ids:
                data["tasks"].append(task)
                added += 1
                console.print(f"  [green]+[/green] [cyan]{task['id']}[/cyan] ({task['type']})")
                console.print(f"    [dim]{task['goal'][:60]}...[/dim]")
            else:
                console.print(f"  [yellow]~[/yellow] [dim]{task['id']} (already exists)[/dim]")

        # Save updated tasks
        with open(settings.tasks_file, "w") as f:
            json.dump(data, f, indent=2)

        console.print(f"\n[green]Added {added} tasks[/green]")

        # Show cost
        try:
            cost = response.get("total_cost_usd", 0)
            if cost > 0:
                console.print(f"[dim]Generation cost: ${cost:.4f}[/dim]")
        except (KeyError, AttributeError, TypeError):
            pass

        if args.run:
            console.print("\n[bold]Running generated tasks...[/bold]\n")
            # Re-run with the run command
            from .core.supervisor import Supervisor
            supervisor = Supervisor(settings)
            quiet = QuietSupervisor(supervisor, console)
            stats = quiet.run_with_progress(
                max_tasks=added,
                parallel=args.parallel,
            )
            _print_run_summary(stats)

        return 0

    except subprocess.TimeoutExpired:
        console.print("[red]Claude CLI timed out[/red]")
        return 1
    except FileNotFoundError:
        console.print("[red]Claude CLI not found.[/red] Install from https://github.com/anthropics/claude-code")
        return 1
    except Exception as e:
        console.print(f"[red]Error:[/red] {e}")
        if getattr(args, 'verbose', False):
            console.print_exception()
        return 1


def cmd_analyze(args: argparse.Namespace) -> int:
    """Analyze a task using the intelligence layer."""
    try:
        from .core.intelligence import IntelligentSupervisor

        settings = load_settings()
        queue = TaskQueue(settings.tasks_file)

        intelligence = IntelligentSupervisor(settings.project_root)

        if args.task_id:
            # Analyze a specific task
            task = queue.get(args.task_id)
            tasks_to_analyze = [task]
        else:
            # Analyze all pending tasks
            from .models.task import TaskStatus
            tasks_to_analyze = list(queue.iter_by_status(TaskStatus.PENDING))[:args.limit]

        if not tasks_to_analyze:
            console.print("[yellow]No tasks to analyze[/yellow]")
            return 0

        console.print()
        console.print(Panel.fit("[bold]Task Intelligence Analysis[/bold]", border_style="cyan"))

        for task in tasks_to_analyze:
            insight = intelligence.analyze_task(task)

            # Complexity color
            complexity_color = {
                'simple': 'green',
                'moderate': 'yellow',
                'complex': 'red',
            }.get(insight.complexity, 'white')

            console.print()
            console.print(f"[bold cyan]{task.id}[/bold cyan] ({task.type.value})")
            console.print(f"  [dim]{task.goal[:60]}{'...' if len(task.goal) > 60 else ''}[/dim]")
            console.print()
            console.print(f"  [bold]Complexity:[/bold] [{complexity_color}]{insight.complexity}[/{complexity_color}]")
            console.print(f"  [bold]Recommended Model:[/bold] {insight.recommended_model}")

            if insight.estimated_files:
                console.print(f"  [bold]Estimated Files:[/bold] {len(insight.estimated_files)}")
                for f in insight.estimated_files[:5]:
                    console.print(f"    • [dim]{f}[/dim]")
                if len(insight.estimated_files) > 5:
                    console.print(f"    [dim]...and {len(insight.estimated_files) - 5} more[/dim]")

            if insight.potential_risks:
                console.print(f"  [bold]Potential Risks:[/bold]")
                for risk in insight.potential_risks:
                    console.print(f"    [yellow]⚠[/yellow] {risk}")

            if insight.similar_completed_tasks:
                console.print(f"  [bold]Similar Completed:[/bold] {', '.join(insight.similar_completed_tasks)}")

            if args.verbose:
                console.print(f"\n  [bold]Suggested Approach:[/bold]")
                for line in insight.suggested_approach.split('\n'):
                    console.print(f"    {line}")

                if insight.related_code:
                    console.print(f"\n  [bold]Related Code Context:[/bold]")
                    for file_path, snippet in list(insight.related_code.items())[:2]:
                        console.print(f"    [dim]{file_path}[/dim]")

            console.print()
            console.print("  " + "─" * 50)

        # Summary statistics
        complexities = [intelligence.analyze_task(t).complexity for t in tasks_to_analyze]
        console.print()
        console.print("[bold]Summary:[/bold]")
        console.print(f"  Simple: [green]{complexities.count('simple')}[/green]")
        console.print(f"  Moderate: [yellow]{complexities.count('moderate')}[/yellow]")
        console.print(f"  Complex: [red]{complexities.count('complex')}[/red]")

        # Check learning memory
        success_rate = intelligence.memory.get_success_rate()
        if intelligence.memory.data['task_outcomes']:
            console.print(f"\n[bold]Learning Memory:[/bold]")
            console.print(f"  Historical Success Rate: {success_rate * 100:.0f}%")
            console.print(f"  Tasks Recorded: {len(intelligence.memory.data['task_outcomes'])}")

        console.print()
        return 0

    except Exception as e:
        console.print(f"[red]Error:[/red] {e}")
        if args.verbose:
            console.print_exception()
        return 1


def cmd_add(args: argparse.Namespace) -> int:
    """Add a single task interactively or from arguments."""
    try:
        import json

        settings = load_settings()

        # Build task from arguments
        task = {
            "id": args.id,
            "type": args.type,
            "status": "pending",
            "priority": args.priority,
            "goal": args.goal,
            "scope": {
                "files": args.files.split(",") if args.files else [],
                "directories": args.dirs.split(",") if args.dirs else ["src/"],
                "exclude": []
            },
            "constraints": args.constraints.split("|") if args.constraints else [],
            "done_when": args.done_when.split("|") if args.done_when else ["pytest passes"],
            "validators": ["pytest"],
            "safety": "safe-auto",
            "max_retries": 3,
            "timeout_minutes": args.timeout,
            "depends_on": args.depends.split(",") if args.depends else [],
            "metadata": {}
        }

        # Load existing tasks
        if settings.tasks_file.exists():
            with open(settings.tasks_file, "r") as f:
                data = json.load(f)
        else:
            data = {"version": "1.0", "tasks": []}

        # Check for duplicate
        existing_ids = {t["id"] for t in data.get("tasks", [])}
        if task["id"] in existing_ids:
            console.print(f"[red]Task '{task['id']}' already exists[/red]")
            return 1

        data["tasks"].append(task)

        with open(settings.tasks_file, "w") as f:
            json.dump(data, f, indent=2)

        console.print(f"[green]✓ Added task:[/green] [cyan]{task['id']}[/cyan]")
        console.print(f"  [dim]{task['goal']}[/dim]")

        return 0

    except Exception as e:
        console.print(f"[red]Error:[/red] {e}")
        return 1


def cmd_dashboard(args: argparse.Namespace) -> int:
    """Run the web dashboard."""
    try:
        from .dashboard.server import DashboardServer, setup_dashboard_logging
        from .core.supervisor import Supervisor

        setup_dashboard_logging()

        server = DashboardServer(host=args.host, port=args.port)
        url = server.start()

        console.print(f"\n[bold green]Dashboard running at {url}[/bold green]")

        if args.run:
            console.print("[dim]Starting supervisor...[/dim]\n")
            settings = load_settings()
            supervisor = Supervisor(settings)

            stats = supervisor.run_loop(
                max_tasks=args.max_tasks,
                parallel=args.parallel,
                auto_commit=args.auto_commit,
            )
            _print_run_summary(stats)
        else:
            console.print("[dim]Press Ctrl+C to stop[/dim]\n")
            import time
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                pass

        server.stop()
        return 0

    except Exception as e:
        console.print(f"[red]Error:[/red] {e}")
        return 1


def main() -> int:
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(
        description="Code Partner - Automated coding task execution",
        prog="code-partner",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")

    subparsers = parser.add_subparsers(dest="command", help="Commands")

    # Run
    run_p = subparsers.add_parser("run", help="Execute tasks")
    run_p.add_argument("-n", "--max-tasks", type=int, help="Max tasks to process")
    run_p.add_argument("--dry-run", action="store_true", help="Simulate only")
    run_p.add_argument("-t", "--task-id", help="Run specific task")
    run_p.add_argument("-c", "--config", type=Path, help="Config file")
    run_p.add_argument("-p", "--parallel", type=int, default=1, help="Parallel workers")
    run_p.add_argument("--auto-commit", action="store_true", help="Auto-commit changes")
    run_p.add_argument("--resume", action="store_true", help="Resume from checkpoint")

    # Status
    status_p = subparsers.add_parser("status", help="Show task status")
    status_p.add_argument("-v", "--verbose", action="store_true", help="Show task details")

    # Validate
    val_p = subparsers.add_parser("validate", help="Run validators")
    val_p.add_argument("--validators", nargs="+", help="Validators to run")

    # Init
    init_p = subparsers.add_parser("init", help="Create tasks.json")
    init_p.add_argument("-p", "--path", help="Output path")
    init_p.add_argument("-f", "--force", action="store_true", help="Overwrite")

    # Show
    show_p = subparsers.add_parser("show", help="Show task details")
    show_p.add_argument("task_id", help="Task ID")

    # Analytics
    subparsers.add_parser("analytics", help="Show metrics")

    # Import
    imp_p = subparsers.add_parser("import", help="Import tasks")
    imp_sub = imp_p.add_subparsers(dest="source")
    gh_p = imp_sub.add_parser("github", help="Import GitHub issues")
    gh_p.add_argument("repo", help="owner/repo or URL")
    gh_p.add_argument("-l", "--limit", type=int, default=20, help="Max issues")

    # Reset
    reset_p = subparsers.add_parser("reset", help="Reset tasks")
    reset_p.add_argument("-t", "--task-id", help="Reset specific task")
    reset_p.add_argument("--failed", action="store_true", help="Reset failed tasks")
    reset_p.add_argument("--all", action="store_true", help="Reset all tasks")

    # Dashboard
    dash_p = subparsers.add_parser("dashboard", help="Web dashboard")
    dash_p.add_argument("--host", default="localhost", help="Host")
    dash_p.add_argument("--port", type=int, default=8765, help="Port")
    dash_p.add_argument("--run", action="store_true", help="Also run supervisor")
    dash_p.add_argument("-n", "--max-tasks", type=int, help="Max tasks")
    dash_p.add_argument("-p", "--parallel", type=int, default=1, help="Parallel workers")
    dash_p.add_argument("--auto-commit", action="store_true", help="Auto-commit")

    # Generate tasks with Claude
    gen_p = subparsers.add_parser("generate", help="Generate tasks using Claude CLI")
    gen_p.add_argument("goal", help="What you want to accomplish (e.g., 'add user authentication')")
    gen_p.add_argument("-n", "--count", type=int, default=5, help="Number of tasks to generate")
    gen_p.add_argument("--run", action="store_true", help="Run tasks after generating")
    gen_p.add_argument("-p", "--parallel", type=int, default=1, help="Parallel workers (if --run)")

    # Add single task
    add_p = subparsers.add_parser("add", help="Add a single task")
    add_p.add_argument("id", help="Task ID (kebab-case)")
    add_p.add_argument("goal", help="Task goal/description")
    add_p.add_argument("-t", "--type", default="feature", choices=["fix", "feature", "refactor", "test", "docs"])
    add_p.add_argument("-p", "--priority", default="medium", choices=["critical", "high", "medium", "low"])
    add_p.add_argument("-f", "--files", help="Comma-separated list of files")
    add_p.add_argument("-d", "--dirs", help="Comma-separated list of directories")
    add_p.add_argument("--constraints", help="Pipe-separated constraints")
    add_p.add_argument("--done-when", help="Pipe-separated success criteria")
    add_p.add_argument("--depends", help="Comma-separated task IDs this depends on")
    add_p.add_argument("--timeout", type=int, default=10, help="Timeout in minutes")

    # Analyze tasks with intelligence layer
    analyze_p = subparsers.add_parser("analyze", help="Analyze tasks using intelligence layer")
    analyze_p.add_argument("-t", "--task-id", help="Analyze specific task")
    analyze_p.add_argument("-l", "--limit", type=int, default=10, help="Max tasks to analyze")
    analyze_p.add_argument("-v", "--verbose", action="store_true", help="Show detailed analysis")

    args = parser.parse_args()

    commands = {
        "run": cmd_run,
        "status": cmd_status,
        "validate": cmd_validate,
        "init": cmd_init,
        "show": cmd_show,
        "analytics": cmd_analytics,
        "reset": cmd_reset,
        "dashboard": cmd_dashboard,
        "generate": cmd_generate,
        "add": cmd_add,
        "analyze": cmd_analyze,
    }

    if args.command == "import":
        if args.source == "github":
            return cmd_import_github(args)
        imp_p.print_help()
        return 0

    if args.command in commands:
        return commands[args.command](args)

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
