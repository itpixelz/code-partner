# Claude Code Partner - AI Assistant Guide

This document provides guidance for AI assistants (like Claude) working on this codebase.

## Project Overview

Code Partner is a **Claude Code CLI Supervisor** that automates coding tasks through a structured task queue system. It orchestrates Claude Code to execute tasks with safety controls, validation pipelines, and intelligent retry logic.

## Quick Commands

```bash
# Development
pip install -e ".[dev]"     # Install with dev dependencies
pytest                       # Run all tests
pytest --cov                 # Run with coverage
ruff check src tests         # Lint code
mypy src/code_partner        # Type check

# Usage
code-partner init            # Create tasks.json template
code-partner status          # Show task queue status
code-partner run --dry-run   # Preview execution
code-partner run             # Execute tasks
code-partner validate        # Run validators only
```

## Architecture at a Glance

```
src/code_partner/
├── cli.py              # Entry point, all CLI commands
├── models/             # Pydantic data models
│   ├── task.py         # Task, TaskStatus, Priority, Scope
│   ├── result.py       # ExecutionResult, ValidationResult
│   └── exceptions.py   # Custom exception hierarchy
├── core/               # Business logic
│   ├── supervisor.py   # Main orchestration loop (861 lines)
│   ├── task_queue.py   # Queue management, persistence
│   ├── claude_invoker.py # Claude CLI subprocess wrapper
│   ├── prompt_engine.py  # Task-to-prompt generation
│   ├── intelligence.py   # Smart retry, error analysis
│   ├── parallel_executor.py # Concurrent execution
│   └── file_cache.py     # File content caching
├── safety/             # Safety controls
│   ├── guards.py       # Dangerous pattern blocking
│   ├── night_mode.py   # Time-based restrictions
│   └── scope_enforcer.py # File access control
├── validation/         # Code validation
│   ├── pipeline.py     # Orchestrates validators
│   ├── validator_base.py # Abstract base class
│   ├── pytest_validator.py
│   ├── ruff_validator.py
│   └── mypy_validator.py
└── config/             # Configuration
    └── settings.py     # Pydantic Settings with env vars
```

## Key Patterns

### Task Lifecycle
```
PENDING → IN_PROGRESS → COMPLETED
                     ↘ FAILED (retry) → ESCALATED
                     ↘ BLOCKED (dependencies)
```

### Safety Layers
1. **Pre-flight**: Night mode check, safety guards on prompt
2. **Execution**: Scope enforcement, timeout limits
3. **Post-flight**: Validation pipeline, scope verification on changes

### Extension Points
- **Custom Validators**: Extend `ValidatorBase`, register in `ValidationPipeline.VALIDATOR_REGISTRY`
- **Task Types**: Add to `TaskType` enum, update `PromptEngine.TYPE_INSTRUCTIONS`

## Naming Conventions

### Code Style
- **Classes**: PascalCase (`TaskQueue`, `SafetyGuards`)
- **Functions/Methods**: snake_case (`get_next_task`, `check_prompt`)
- **Constants**: UPPER_SNAKE_CASE (`DANGEROUS_COMMAND_PATTERNS`)
- **Private**: Prefix with underscore (`_load`, `_cache`)

### File Naming
- **Modules**: snake_case (`task_queue.py`, `night_mode.py`)
- **Tests**: `test_<module>.py` (`test_task_queue.py`)

### Task IDs
- Lowercase with hyphens: `fix-auth-bug-001`
- Descriptive and unique

## Public Safety Requirements

This project is designed for **public open-source release**. Before committing:

1. **No hardcoded credentials** - API keys, tokens, passwords
2. **No personal information** - Names, emails, company identifiers
3. **No internal references** - Private URLs, internal project names
4. **Use generic examples** - `example.com`, `user@example.com`

Run safety check before commits:
```bash
# Search for potential leaks
grep -r "sk-" --include="*.py" .
grep -r "password\s*=" --include="*.py" .
grep -r "@.*\.com" --include="*.py" . | grep -v example
```

## Git Workflow

### Branches
- `master` - Stable release branch
- `feature/*` - New features
- `fix/*` - Bug fixes
- `docs/*` - Documentation updates

### Commits
Use [Conventional Commits](https://conventionalcommits.org/):
```
feat(validator): add eslint support
fix(safety): handle edge case in pattern matching
docs(readme): update installation instructions
test(queue): add dependency cycle tests
```

### Pull Requests
1. Create feature branch from `master`
2. Make changes with tests
3. Ensure CI passes (tests, lint, type check)
4. Update CHANGELOG.md
5. Request review

## Common Tasks for AI Assistants

### Adding a New Validator
1. Create `src/code_partner/validation/<name>_validator.py`
2. Extend `ValidatorBase` with `name`, `command`, `run()`, `parse_errors()`
3. Register in `ValidationPipeline.VALIDATOR_REGISTRY`
4. Add tests in `tests/unit/test_validators.py`

### Adding a CLI Command
1. Add function in `cli.py`: `def cmd_<name>(args):`
2. Register in argument parser with subparser
3. Add help text and arguments
4. Add tests (manual or integration)

### Fixing a Bug
1. Write a failing test first
2. Fix the code
3. Verify test passes
4. Check for regressions with full test suite

## Test Guidelines

```python
# Good test structure
class TestClassName:
    """Tests for ClassName."""

    @pytest.fixture
    def instance(self):
        """Create instance for testing."""
        return ClassName()

    def test_method_does_expected_thing(self, instance):
        """Test that method does expected thing."""
        result = instance.method()
        assert result == expected
```

## Configuration Reference

Environment variables (prefix `CODE_PARTNER_`):
- `CODE_PARTNER_LOG_LEVEL` - DEBUG, INFO, WARNING, ERROR
- `CODE_PARTNER_CLAUDE__MODEL` - haiku, sonnet, opus
- `CODE_PARTNER_SAFETY__NIGHT_MODE_ENABLED` - true/false

## Questions?

- Check existing tests for usage examples
- Read docstrings in source files
- Review CONTRIBUTING.md for development setup
