# Contributing to Code Partner

Thank you for your interest in contributing to Code Partner! This document provides guidelines and instructions for contributing.

## Table of Contents

- [Code of Conduct](#code-of-conduct)
- [Getting Started](#getting-started)
- [Development Setup](#development-setup)
- [Making Changes](#making-changes)
- [Testing](#testing)
- [Submitting Changes](#submitting-changes)
- [Style Guide](#style-guide)
- [Maintainer Setup](#maintainer-setup)
- [Reporting Issues](#reporting-issues)

## Code of Conduct

This project adheres to a [Code of Conduct](CODE_OF_CONDUCT.md). By participating, you are expected to uphold this code.

## Getting Started

1. Fork the repository on GitHub
2. Clone your fork locally:
   ```bash
   git clone https://github.com/YOUR-USERNAME/code-partner.git
   cd code-partner
   ```

## Development Setup

### Prerequisites

- Python 3.9 or higher
- [Claude Code CLI](https://github.com/anthropics/claude-code) installed and configured
- Git

### Installation

1. Create and activate a virtual environment:
   ```bash
   python -m venv .venv
   source .venv/bin/activate  # On Windows: .venv\Scripts\activate
   ```

2. Install the package in development mode with dev dependencies:
   ```bash
   pip install -e ".[dev]"
   ```

3. Verify installation:
   ```bash
   code-partner --help
   pytest --version
   ruff --version
   ```

### Running the Project

```bash
# Initialize a tasks file
code-partner init

# Check status
code-partner status

# Run in dry-run mode
code-partner run --dry-run
```

## Making Changes

### Branch Naming

Use descriptive branch names:
- `feature/add-custom-validator` - For new features
- `fix/parallel-execution-bug` - For bug fixes
- `docs/improve-readme` - For documentation
- `refactor/simplify-task-queue` - For refactoring

### Commit Messages

Follow [Conventional Commits](https://www.conventionalcommits.org/):

```
feat(validator): add eslint validator support

- Add EslintValidator class
- Register in validation pipeline
- Add tests for eslint integration
```

Types:
- `feat`: New feature
- `fix`: Bug fix
- `docs`: Documentation only
- `style`: Code style (formatting, missing semicolons, etc.)
- `refactor`: Code refactoring
- `test`: Adding or updating tests
- `chore`: Maintenance tasks

## Testing

### Running Tests

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=src/code_partner --cov-report=term-missing

# Run specific test file
pytest tests/unit/test_task_queue.py

# Run tests matching a pattern
pytest -k "test_safety"

# Run with verbose output
pytest -v
```

### Writing Tests

- Place unit tests in `tests/unit/`
- Place integration tests in `tests/integration/`
- Use descriptive test names: `test_get_next_task_respects_dependencies`
- Use fixtures for common setup (see `tests/conftest.py`)
- Aim for high coverage on new code

Example test:

```python
import pytest
from code_partner.safety.guards import SafetyGuards

def test_check_prompt_detects_dangerous_command():
    """Test that dangerous rm -rf command is detected."""
    guards = SafetyGuards()
    violations = guards.check_prompt("rm -rf /home")

    assert len(violations) > 0
    assert violations[0].severity == "block"
    assert "dangerous" in violations[0].description.lower()
```

### Linting

```bash
# Run ruff linter
ruff check src tests

# Auto-fix issues
ruff check --fix src tests

# Run type checking
mypy src/code_partner
```

## Submitting Changes

### Pull Request Process

1. Update documentation if needed
2. Add tests for new functionality
3. Ensure all tests pass: `pytest`
4. Ensure code passes linting: `ruff check src tests`
5. Update CHANGELOG.md with your changes
6. Create a pull request with a clear description

### Pull Request Template

```markdown
## Description
Brief description of changes

## Type of Change
- [ ] Bug fix
- [ ] New feature
- [ ] Documentation update
- [ ] Refactoring

## Testing
- [ ] Tests added/updated
- [ ] All tests passing

## Checklist
- [ ] Code follows project style
- [ ] Self-reviewed code
- [ ] Documentation updated
- [ ] CHANGELOG.md updated
```

## Style Guide

### Python Style

- Follow [PEP 8](https://peps.python.org/pep-0008/)
- Use type hints for function arguments and return values
- Maximum line length: 100 characters
- Use docstrings for public functions and classes

### Code Organization

```
src/code_partner/
├── models/          # Data models (Pydantic)
├── core/            # Core business logic
├── config/          # Configuration management
├── safety/          # Safety controls
├── validation/      # Validation pipeline
├── dashboard/       # Web dashboard
└── cli.py           # CLI commands
```

### Documentation

- Use Google-style docstrings
- Include examples in docstrings for complex functions
- Keep README.md up to date

Example docstring:

```python
def generate_prompt(self, task: Task) -> str:
    """Generate a complete prompt for the given task.

    Args:
        task: The Task object containing task details.

    Returns:
        A formatted string containing the complete prompt.

    Example:
        >>> engine = PromptEngine()
        >>> task = Task(id="fix-bug", type=TaskType.FIX, goal="Fix login")
        >>> prompt = engine.generate_prompt(task)
    """
```

## Maintainer Setup

This section is for project maintainers who need to configure CI/CD services.

### Setting Up Codecov (Coverage Reporting)

Codecov provides code coverage reporting and tracking for pull requests.

1. **Create Codecov Account**
   - Go to [codecov.io](https://codecov.io)
   - Sign in with your GitHub account
   - Authorize Codecov to access your repositories

2. **Add Repository**
   - Click "Add new repository"
   - Select `code-partner` from the list
   - Codecov will provide a `CODECOV_TOKEN`

3. **Add Token to GitHub Secrets**
   - Go to your repository on GitHub
   - Navigate to **Settings** > **Secrets and variables** > **Actions**
   - Click **New repository secret**
   - Name: `CODECOV_TOKEN`
   - Value: Paste the token from Codecov
   - Click **Add secret**

4. **Verify Setup**
   - Push a commit or create a PR
   - Check the Actions tab for the CI workflow
   - Coverage reports will appear on Codecov and in PR comments

### Setting Up PyPI (Package Publishing)

PyPI tokens allow automated package publishing on releases.

1. **Create PyPI Account**
   - Go to [pypi.org](https://pypi.org)
   - Create an account or sign in
   - Enable 2FA for security (required for new projects)

2. **Create API Token**
   - Go to **Account settings** > **API tokens**
   - Click **Add API token**
   - Token name: `code-partner-github-actions`
   - Scope: Select "Entire account" (for first upload) or specific project
   - Click **Create token**
   - **Copy the token immediately** (it won't be shown again)

3. **Add Token to GitHub Secrets**
   - Go to your repository on GitHub
   - Navigate to **Settings** > **Secrets and variables** > **Actions**
   - Click **New repository secret**
   - Name: `PYPI_TOKEN`
   - Value: Paste the token (starts with `pypi-`)
   - Click **Add secret**

4. **First Release Process**
   ```bash
   # Ensure version is set in pyproject.toml
   # Create and push a git tag
   git tag v0.1.0
   git push origin v0.1.0

   # Create a GitHub Release
   # Go to Releases > Create new release
   # Select the tag, add release notes
   # Publish release
   ```

5. **Verify Setup**
   - The release workflow will trigger automatically
   - Check Actions tab for the publish workflow
   - Verify package appears on PyPI

### Setting Up Test PyPI (Optional)

For testing releases before publishing to production PyPI:

1. **Create Test PyPI Account**
   - Go to [test.pypi.org](https://test.pypi.org)
   - Create a separate account

2. **Create Test API Token**
   - Same process as PyPI, but on test.pypi.org

3. **Add Test Token to GitHub Secrets**
   - Name: `TEST_PYPI_TOKEN`

4. **Manual Test Upload**
   ```bash
   # Build the package
   python -m build

   # Upload to Test PyPI
   twine upload --repository testpypi dist/*

   # Test installation
   pip install --index-url https://test.pypi.org/simple/ code-partner
   ```

### Repository Settings Checklist

For maintainers setting up a new fork or the main repository:

- [ ] **Branch Protection** (Settings > Branches)
  - Require PR reviews before merging
  - Require status checks to pass (CI workflow)
  - Require branches to be up to date

- [ ] **Secrets** (Settings > Secrets and variables > Actions)
  - `CODECOV_TOKEN` - For coverage reporting
  - `PYPI_TOKEN` - For package publishing

- [ ] **Actions Permissions** (Settings > Actions > General)
  - Allow GitHub Actions to create PRs (for dependabot)

- [ ] **Dependabot** (Settings > Code security and analysis)
  - Enable Dependabot alerts
  - Enable Dependabot security updates

## Reporting Issues

### Bug Reports

Include:
- Python version (`python --version`)
- Code Partner version (`code-partner --version`)
- Claude CLI version (`claude --version`)
- Steps to reproduce
- Expected behavior
- Actual behavior
- Error messages (if any)

### Feature Requests

Include:
- Clear description of the feature
- Use case / motivation
- Proposed implementation (optional)
- Alternatives considered (optional)

## Questions?

- Open a [GitHub Discussion](https://github.com/anthropics/code-partner/discussions)
- Check existing issues for similar questions

Thank you for contributing!
