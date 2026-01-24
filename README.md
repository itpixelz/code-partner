# Code Partner

Claude Code CLI Supervisor for automated coding tasks.

## Quick Start

```bash
# Install
pip install -e ".[dev]"

# Initialize tasks.json
code-partner init

# Check status
code-partner status

# Run in dry-run mode first
code-partner run --dry-run

# Run a specific task
code-partner run --task-id your-task-id

# Run the supervisor loop
code-partner run --max-tasks 5
```

## Features

### Core Features
- **Task Queue**: JSON-based task definition with priorities and dependencies
- **Validation Pipeline**: Pluggable validators (pytest, ruff, mypy)
- **Smart Retries**: Error-aware retry prompts with targeted guidance
- **Safety Controls**: Night mode, scope enforcement, dangerous pattern blocking

### New Features (v2.0)

#### Parallel Execution
Run multiple independent tasks simultaneously:
```bash
code-partner run --parallel 4
```

#### Auto-Commit
Automatically commit changes after successful tasks with meaningful messages:
```bash
code-partner run --auto-commit
```

#### Resume Capability
Resume interrupted runs from checkpoint:
```bash
code-partner run --resume
```

#### Web Dashboard
Live monitoring dashboard with real-time updates:
```bash
code-partner dashboard
# Or run with supervisor:
code-partner dashboard --run
```
Opens at http://localhost:8765

#### Analytics
View cost breakdown and success metrics:
```bash
code-partner analytics
```

#### GitHub Import
Import issues directly as tasks:
```bash
code-partner import github owner/repo
```

#### Task Reset
Reset failed tasks to try again:
```bash
code-partner reset --failed
```

#### Multi-Model Support
Automatic model selection by task type:
- `haiku` for documentation tasks (cheaper)
- `sonnet` for fixes, features, tests, refactoring

## CLI Commands

```bash
code-partner run [options]      # Run task execution loop
  --max-tasks N                 # Limit number of tasks
  --parallel N                  # Parallel workers (default: 1)
  --auto-commit                 # Auto-commit on success
  --resume                      # Resume from checkpoint
  --dry-run                     # Simulate without execution

code-partner status             # Show task queue status
code-partner show <task-id>     # Show task details
code-partner analytics          # Show metrics dashboard
code-partner validate           # Run validators only
code-partner init               # Create tasks.json template
code-partner reset [options]    # Reset task statuses
code-partner import github <repo>  # Import GitHub issues
code-partner dashboard          # Start web dashboard
```

## How It Works

1. Define tasks in `tasks.json` with clear goals, scope, and success criteria
2. The supervisor picks the highest priority pending task
3. Claude Code CLI executes the task
4. Scope is verified via git diff (out-of-scope changes reverted)
5. Validation runs (pytest, ruff, mypy)
6. If validation fails, retry with smart error analysis
7. If all retries fail, escalate to human
8. On success, optionally auto-commit with conventional message

## Task Schema

```json
{
  "id": "fix-bug-001",
  "type": "fix",           // fix, feature, refactor, test, docs
  "status": "pending",     // pending, in_progress, completed, failed, escalated
  "priority": "high",      // critical, high, medium, low
  "goal": "Fix the authentication bug",
  "scope": {
    "files": ["src/auth.py"],
    "directories": ["src/"],
    "exclude": ["**/test_*"]
  },
  "constraints": ["Do not change the API"],
  "done_when": ["pytest passes", "No ruff warnings"],
  "validators": ["pytest", "ruff"],
  "safety": "safe-auto",   // safe-auto, needs-review, needs-human
  "max_retries": 3,
  "timeout_minutes": 30,
  "depends_on": []         // Task IDs that must complete first
}
```

## Safety Features

- **Night mode**: Restricts task types during off-hours (22:00-06:00)
- **Scope enforcement**: Verifies git diff, reverts out-of-scope changes
- **Safety guards**: Blocks dangerous commands and protected files (.env, secrets, keys)
- **Checkpoint/Resume**: Never lose progress on interrupted runs

## Configuration

Create `config.yaml` in project root:

```yaml
project_root: "."
tasks_file: "tasks.json"
log_level: "INFO"

claude:
  model: "sonnet"
  timeout_seconds: 1800
  skip_permissions: true

safety:
  night_mode_enabled: true
  night_mode_start_hour: 22
  night_mode_end_hour: 6
  night_mode_allowed_types: ["test", "docs"]
  blocked_patterns:
    - "**/.env*"
    - "**/secrets*"
    - "**/*.key"

validation:
  default_validators: ["pytest", "ruff"]
  fail_fast: false
```

## Performance Tips

1. **Use parallel execution** for independent tasks: `--parallel 4`
2. **Incremental validation** runs only tests for changed files
3. **File caching** avoids redundant reads between tasks
4. **Smart retries** analyze error type for targeted fixes

## License

MIT
