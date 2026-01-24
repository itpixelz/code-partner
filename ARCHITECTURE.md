# Code Partner Architecture

This document describes the architecture and design patterns used in Code Partner.

## System Overview

Code Partner is a **supervisor system** that orchestrates Claude Code CLI to execute automated coding tasks. It provides safety controls, validation pipelines, and intelligent retry logic.

```
┌─────────────────────────────────────────────────────────────────┐
│                         CLI Interface                            │
│                        (cli.py - Entry Point)                    │
└─────────────────────────────────────────────────────────────────┘
                                  │
                                  ▼
┌─────────────────────────────────────────────────────────────────┐
│                      Supervisor (Orchestrator)                   │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────┐ │
│  │ Task Queue  │  │   Safety    │  │     Intelligence        │ │
│  │  Manager    │  │   Guards    │  │  (Smart Retry/Analysis) │ │
│  └─────────────┘  └─────────────┘  └─────────────────────────┘ │
└─────────────────────────────────────────────────────────────────┘
                                  │
                                  ▼
┌─────────────────────────────────────────────────────────────────┐
│                       Execution Layer                            │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────┐ │
│  │   Claude    │  │   Prompt    │  │    Parallel             │ │
│  │   Invoker   │  │   Engine    │  │    Executor             │ │
│  └─────────────┘  └─────────────┘  └─────────────────────────┘ │
└─────────────────────────────────────────────────────────────────┘
                                  │
                                  ▼
┌─────────────────────────────────────────────────────────────────┐
│                      Validation Pipeline                         │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────┐ │
│  │   Pytest    │  │    Ruff     │  │         Mypy            │ │
│  │  Validator  │  │  Validator  │  │       Validator         │ │
│  └─────────────┘  └─────────────┘  └─────────────────────────┘ │
└─────────────────────────────────────────────────────────────────┘
```

## Data Flow

### Task Execution Flow

```
1. Load Task Queue (tasks.json)
         │
         ▼
2. Get Next Task (priority + dependencies)
         │
         ▼
3. Pre-flight Checks
   ├── Night mode allowed?
   ├── Safety guards pass?
   └── Dependencies satisfied?
         │
         ▼
4. Generate Prompt (PromptEngine)
         │
         ▼
5. Invoke Claude CLI
   └── --print --output-format json
         │
         ▼
6. Post-flight Checks
   ├── Scope enforcement (files modified)
   └── Response safety scan
         │
         ▼
7. Run Validation Pipeline
   ├── pytest (tests)
   ├── ruff (linting)
   └── mypy (type checking)
         │
         ▼
8. Update Task Status
   ├── COMPLETED (all passed)
   ├── FAILED (retry if attempts < max)
   └── ESCALATED (max retries exceeded)
         │
         ▼
9. Auto-commit (if enabled)
         │
         ▼
10. Next Task or Exit
```

## Core Components

### 1. Task Queue (`core/task_queue.py`)

**Responsibility**: Manages task persistence, priority ordering, and dependency resolution.

```python
class TaskQueue:
    def get_next_task() -> Task          # Priority + dependency aware
    def update_status(task_id, status)   # Persist state changes
    def iter_by_status(status) -> Iterator[Task]
```

**Key Design Decisions**:
- JSON file persistence (human-readable, git-friendly)
- In-memory cache with disk sync on every write
- Priority order: CRITICAL > HIGH > MEDIUM > LOW
- Dependencies must be COMPLETED before task can start

### 2. Safety Guards (`safety/guards.py`)

**Responsibility**: Block dangerous operations before they execute.

```python
class SafetyGuards:
    def check_prompt(prompt) -> list[SafetyViolation]
    def check_file_access(path) -> list[SafetyViolation]
    def check_response(response) -> list[SafetyViolation]
```

**Protected Patterns**:
- Commands: `rm -rf /`, `curl | sh`, `eval()`, `chmod 777`
- SQL: `DROP DATABASE`, `TRUNCATE TABLE`, unfiltered DELETE
- Files: `.env*`, `secrets*`, `*.key`, `*.pem`, `.git/`, `.ssh/`

### 3. Scope Enforcer (`safety/scope_enforcer.py`)

**Responsibility**: Ensure file modifications stay within task-defined boundaries.

```python
class ScopeEnforcer:
    def is_file_allowed(path) -> bool
    def check_files(paths) -> list[Path]  # Returns violations
    def filter_allowed(paths) -> list[Path]
```

**Scope Definition**:
```json
{
  "scope": {
    "files": ["src/auth.py"],      // Explicit files
    "directories": ["src/"],        // Directory trees
    "exclude": ["**/test_*"]        // Glob patterns to exclude
  }
}
```

### 4. Claude Invoker (`core/claude_invoker.py`)

**Responsibility**: Subprocess wrapper for Claude Code CLI.

```python
class ClaudeInvoker:
    def invoke(prompt, allowed_dirs, timeout, budget, model) -> ClaudeResponse
    def invoke_for_task(prompt, scope_dirs, timeout_minutes) -> ClaudeResponse
```

**CLI Flags Used**:
- `--print` - Non-interactive mode
- `--output-format json` - Structured output
- `--dangerously-skip-permissions` - Automation mode (required)
- `--add-dir` - Scope directories
- `--max-budget-usd` - Cost limit

### 5. Prompt Engine (`core/prompt_engine.py`)

**Responsibility**: Generate structured prompts from task definitions.

```python
class PromptEngine:
    def generate_prompt(task) -> str
    def generate_retry_prompt(task, error, attempt) -> str
    def generate_validation_fix_prompt(task, errors, attempt) -> str
```

**Prompt Structure**:
```
## Task: {id}
**Type**: {type}
**Goal**: {goal}

### Scope
{files and directories}

### Constraints
{numbered list}

### Success Criteria
{checklist}

### Instructions
{type-specific guidance}
```

### 6. Validation Pipeline (`validation/pipeline.py`)

**Responsibility**: Orchestrate code quality validators.

```python
class ValidationPipeline:
    VALIDATOR_REGISTRY = {"pytest": PytestValidator, ...}

    def run(scope_files) -> PipelineResult
    def register_validator(name, class)  # Extension point
```

**Validator Interface**:
```python
class ValidatorBase(ABC):
    name: str
    command: str

    def run(scope_files) -> ValidationResult
    def parse_errors(output) -> list[str]
    def is_available() -> bool
```

### 7. Intelligence Layer (`core/intelligence.py`)

**Responsibility**: Smart analysis and adaptive retry strategies.

```python
class IntelligentSupervisor:
    def analyze_task(task) -> TaskInsight
    def analyze_error(error, task, attempt) -> ErrorAnalysis
    def enhance_prompt(prompt, task, insight) -> str
    def generate_retry_prompt(task, analysis, original, attempt) -> str
```

**Error Classification**:
- `syntax` → Targeted fix prompt
- `import` → Module resolution guidance
- `test_failure` → Test expectation analysis
- `timeout` → Task decomposition suggestion

### 8. Parallel Executor (`core/parallel_executor.py`)

**Responsibility**: Execute independent tasks concurrently.

```python
class ParallelExecutor:
    def get_independent_tasks(tasks, completed) -> list[Task]
    def execute_parallel(tasks, process_func) -> ParallelExecutionResult
```

**Independence Rules**:
- Task A and B are independent if:
  - Neither depends on the other
  - They don't modify the same files (scope overlap check)

## Configuration System

### Settings Hierarchy

```
1. Defaults (code)
       ↓
2. Config file (config.yaml)
       ↓
3. Environment variables (CODE_PARTNER_*)
```

### Pydantic Settings Structure

```python
class SupervisorSettings(BaseSettings):
    project_root: Path
    tasks_file: Path
    log_level: str

    claude: ClaudeSettings      # model, timeout, budget
    safety: SafetySettings      # night mode, blocked patterns
    validation: ValidationSettings  # validators, args
```

## Error Handling Strategy

### Exception Hierarchy

```
CodePartnerError (base)
├── TaskNotFoundError
├── TaskValidationError
├── ClaudeInvocationError
│   └── ClaudeTimeoutError
├── SafetyViolationError
└── ScopeViolationError
```

### Retry Logic

```python
for attempt in range(task.max_retries):
    result = execute_task(task)
    if result.success:
        return COMPLETED

    if attempt < task.max_retries - 1:
        # Analyze error and generate targeted retry prompt
        analysis = intelligence.analyze_error(result.error)
        prompt = intelligence.generate_retry_prompt(analysis)
        continue

return ESCALATED  # Max retries exceeded
```

## Extension Points

### Adding a Validator

1. Create class extending `ValidatorBase`:
```python
class EslintValidator(ValidatorBase):
    name = "eslint"
    command = "eslint"

    def run(self, scope_files):
        # Implementation
        pass

    def parse_errors(self, output):
        # Parse eslint output format
        pass
```

2. Register in pipeline:
```python
ValidationPipeline.register_validator("eslint", EslintValidator)
```

### Adding a Task Type

1. Add to enum:
```python
class TaskType(str, Enum):
    # ... existing types
    SECURITY = "security"
```

2. Add instructions:
```python
PromptEngine.TYPE_INSTRUCTIONS[TaskType.SECURITY] = """
You are performing a security review...
"""
```

## Performance Considerations

### File Caching

`FileCache` reduces redundant disk reads:
- LRU eviction when max entries reached
- Staleness detection via mtime/size
- Configurable size limits

### Parallel Execution

- ThreadPoolExecutor for I/O-bound Claude invocations
- Automatic batching based on dependency graph
- Configurable worker count

### Checkpoint/Resume

- Checkpoint file saves progress after each task
- Resume from checkpoint on restart
- Useful for long-running task queues

## Security Model

### Trust Boundaries

```
┌─────────────────────────────────────┐
│           User Input                │  ← Untrusted
│  (tasks.json, CLI args, config)     │
└─────────────────────────────────────┘
                  │
                  ▼ (Validation)
┌─────────────────────────────────────┐
│         Safety Guards               │  ← Enforcement
│  (Pattern blocking, scope limits)   │
└─────────────────────────────────────┘
                  │
                  ▼
┌─────────────────────────────────────┐
│         Claude Code CLI             │  ← External
│  (Subprocess with restrictions)     │
└─────────────────────────────────────┘
                  │
                  ▼ (Verification)
┌─────────────────────────────────────┐
│        Post-execution Checks        │  ← Verification
│  (Scope enforcement, validation)    │
└─────────────────────────────────────┘
```

### Defense in Depth

1. **Input Validation**: Pydantic models validate task definitions
2. **Pre-execution**: Safety guards block dangerous prompts
3. **Execution Limits**: Timeouts, budget caps, scope restrictions
4. **Post-execution**: Scope verification, response scanning
5. **Night Mode**: Time-based restrictions for unattended runs

## Future Considerations

- **Async Execution**: Convert to asyncio for better concurrency
- **Plugin System**: Dynamic validator loading
- **Remote Execution**: Distribute tasks across machines
- **Web Dashboard**: Real-time monitoring UI
- **Cost Tracking**: Detailed usage analytics
