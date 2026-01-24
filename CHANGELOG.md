# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Comprehensive test suite with near-complete coverage
- GitHub Actions CI/CD workflows
- Contributing guidelines (CONTRIBUTING.md)
- Security policy (SECURITY.md)
- Code of Conduct (CODE_OF_CONDUCT.md)
- Example configuration files

### Fixed
- Syntax error in CLI error handling
- Bare exception clause in generate command

## [0.1.0] - 2024-01-01

### Added

#### Core Features
- **Task Queue System**: JSON-based task definition with priorities and dependencies
- **Task Model**: Pydantic-based task schema with validation
  - Task types: fix, feature, refactor, test, docs
  - Priority levels: critical, high, medium, low
  - Status tracking: pending, in_progress, completed, failed, escalated, blocked
  - Dependency resolution between tasks
- **Supervisor Loop**: Main orchestration for automated task execution
- **Claude CLI Integration**: Subprocess wrapper with JSON output parsing

#### Validation Pipeline
- **Pluggable Validators**: Extensible architecture for code validation
- **Pytest Validator**: Run tests and capture results
- **Ruff Validator**: Linting with auto-fix support
- **Mypy Validator**: Type checking integration
- **Fail-fast Mode**: Stop on first validation failure (optional)

#### Safety Controls
- **Safety Guards**: Block dangerous commands and patterns
  - rm -rf, curl|sh, eval() detection
  - SQL injection pattern detection
- **Protected Files**: Automatic blocking of sensitive files
  - .env files, secrets, credentials, keys
- **Scope Enforcement**: Verify modifications stay within task scope
  - Git diff verification
  - Automatic revert of out-of-scope changes
- **Night Mode**: Time-based restrictions for unattended operation
  - Configurable hours (default 22:00-06:00)
  - Task type restrictions during night hours

#### Intelligence Layer
- **Task Analysis**: Complexity assessment and file estimation
- **Error Classification**: Categorize errors for targeted retries
- **Smart Retry Prompts**: Error-aware retry guidance
- **Learning Memory**: Track outcomes for improved execution

#### Execution Features
- **Parallel Execution**: Run independent tasks concurrently
- **Auto-Commit**: Generate conventional commit messages
- **Checkpoint/Resume**: Save and restore progress
- **Incremental Validation**: Run only relevant tests

#### CLI Commands
- `code-partner run`: Execute task queue
- `code-partner status`: Show task status
- `code-partner show <id>`: Display task details
- `code-partner validate`: Run validators only
- `code-partner init`: Create tasks.json template
- `code-partner reset`: Reset task statuses
- `code-partner analytics`: Show metrics and costs
- `code-partner dashboard`: Web-based monitoring
- `code-partner generate`: AI-powered task generation
- `code-partner add`: Add single task
- `code-partner analyze`: Task intelligence analysis
- `code-partner import github`: Import GitHub issues

#### Configuration
- **Pydantic Settings**: Type-safe configuration
- **Environment Variables**: CODE_PARTNER_ prefix support
- **YAML Config**: Optional config.yaml file
- **Nested Configuration**: Claude, safety, and validation settings

#### Dashboard
- **Web Interface**: Real-time task monitoring
- **Progress Display**: Visual execution feedback

### Dependencies
- pydantic>=2.0
- pydantic-settings>=2.0
- pyyaml>=6.0
- rich>=13.0

### Developer Dependencies
- pytest>=7.0
- pytest-cov>=4.0
- pytest-mock>=3.0
- ruff>=0.1.0
- mypy>=1.0

[Unreleased]: https://github.com/anthropics/code-partner/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/anthropics/code-partner/releases/tag/v0.1.0
