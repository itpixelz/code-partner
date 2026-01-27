"""Intelligent task analysis and adaptive execution strategies."""

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

logger = logging.getLogger("code_partner.intelligence")


@dataclass
class CodeContext:
    """Context gathered about the codebase."""
    file_path: str
    imports: list[str] = field(default_factory=list)
    classes: list[str] = field(default_factory=list)
    functions: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    line_count: int = 0
    has_tests: bool = False


@dataclass
class TaskInsight:
    """Insights about a task for better execution."""
    complexity: str  # simple, moderate, complex
    estimated_files: list[str]
    related_code: dict[str, str]  # file -> relevant snippet
    similar_completed_tasks: list[str]
    suggested_approach: str
    potential_risks: list[str]
    recommended_model: str


@dataclass
class ErrorAnalysis:
    """Analysis of an error for smart retry."""
    error_type: str  # syntax, import, test_failure, runtime, timeout, unknown
    root_cause: str
    affected_files: list[str]
    suggested_fix: str
    retry_strategy: str  # same, targeted, decompose, escalate
    confidence: float  # 0-1


class CodeAnalyzer:
    """Analyzes code to extract context for better task execution."""

    def __init__(self, project_root: Path):
        self.project_root = project_root
        self._cache: dict[str, CodeContext] = {}

    def analyze_file(self, file_path: str) -> CodeContext:
        """Analyze a single file to extract context."""
        if file_path in self._cache:
            return self._cache[file_path]

        full_path = self.project_root / file_path
        if not full_path.exists():
            return CodeContext(file_path=file_path)

        try:
            content = full_path.read_text()
        except Exception:
            return CodeContext(file_path=file_path)

        ctx = CodeContext(file_path=file_path)
        ctx.line_count = len(content.splitlines())

        # Extract imports
        import_pattern = r'^(?:from\s+(\S+)\s+)?import\s+(.+)$'
        for match in re.finditer(import_pattern, content, re.MULTILINE):
            module = match.group(1) or match.group(2).split(',')[0].strip()
            ctx.imports.append(module)

        # Extract class names
        class_pattern = r'^class\s+(\w+)'
        ctx.classes = re.findall(class_pattern, content, re.MULTILINE)

        # Extract function names
        func_pattern = r'^def\s+(\w+)'
        ctx.functions = re.findall(func_pattern, content, re.MULTILINE)

        # Check for tests
        ctx.has_tests = 'test_' in file_path or any(
            f.startswith('test_') for f in ctx.functions
        )

        self._cache[file_path] = ctx
        return ctx

    def find_related_files(self, file_path: str) -> list[str]:
        """Find files related to the given file."""
        self.analyze_file(file_path)  # Populates cache as side-effect
        related = []

        # Find test file
        base_name = Path(file_path).stem
        test_patterns = [
            f"tests/test_{base_name}.py",
            f"test/test_{base_name}.py",
            f"tests/{base_name}_test.py",
        ]
        for pattern in test_patterns:
            if (self.project_root / pattern).exists():
                related.append(pattern)

        # Find files that import this module
        for py_file in self.project_root.rglob("*.py"):
            if py_file.name.startswith('.'):
                continue
            rel_path = str(py_file.relative_to(self.project_root))
            if rel_path == file_path:
                continue
            try:
                content = py_file.read_text()
                module_name = Path(file_path).stem
                if f"import {module_name}" in content or f"from {module_name}" in content:
                    related.append(rel_path)
            except Exception:
                pass

        return related[:5]  # Limit to 5 related files

    def get_code_snippet(self, file_path: str, pattern: str, context_lines: int = 5) -> Optional[str]:
        """Get a code snippet around a pattern match."""
        full_path = self.project_root / file_path
        if not full_path.exists():
            return None

        try:
            lines = full_path.read_text().splitlines()
            for i, line in enumerate(lines):
                if pattern in line:
                    start = max(0, i - context_lines)
                    end = min(len(lines), i + context_lines + 1)
                    return '\n'.join(lines[start:end])
        except Exception:
            pass
        return None


class ErrorClassifier:
    """Classifies errors and suggests retry strategies."""

    ERROR_PATTERNS = {
        'syntax': [
            r'SyntaxError',
            r'IndentationError',
            r'invalid syntax',
            r'unexpected EOF',
        ],
        'import': [
            r'ImportError',
            r'ModuleNotFoundError',
            r'No module named',
            r'cannot import name',
        ],
        'test_failure': [
            r'FAILED',
            r'AssertionError',
            r'assert .* ==',
            r'Expected .* but got',
            r'test.*failed',
        ],
        'type_error': [
            r'TypeError',
            r'expected .* got',
            r'argument .* must be',
        ],
        'runtime': [
            r'RuntimeError',
            r'ValueError',
            r'KeyError',
            r'IndexError',
            r'AttributeError',
        ],
        'timeout': [
            r'timeout',
            r'timed out',
            r'exceeded.*time',
        ],
    }

    RETRY_STRATEGIES = {
        'syntax': ('targeted', 'Fix the syntax error by carefully reviewing the code structure'),
        'import': ('targeted', 'Check import statements and ensure modules exist'),
        'test_failure': ('same', 'Review test expectations and fix the logic'),
        'type_error': ('targeted', 'Fix type mismatches in function calls'),
        'runtime': ('same', 'Debug the runtime error and add error handling'),
        'timeout': ('decompose', 'Task may be too complex, consider breaking it down'),
        'unknown': ('same', 'Review the error and try again'),
    }

    def classify(self, error_text: str) -> ErrorAnalysis:
        """Classify an error and suggest a retry strategy."""
        # Detect error type
        error_type = 'unknown'
        for etype, patterns in self.ERROR_PATTERNS.items():
            for pattern in patterns:
                if re.search(pattern, error_text, re.IGNORECASE):
                    error_type = etype
                    break
            if error_type != 'unknown':
                break

        # Extract affected files
        file_pattern = r'(?:File\s+["\']([^"\']+)["\']|(\S+\.py):\d+)'
        files = []
        for match in re.finditer(file_pattern, error_text):
            f = match.group(1) or match.group(2)
            if f and f not in files:
                files.append(f)

        # Get retry strategy
        strategy, suggested_fix = self.RETRY_STRATEGIES.get(
            error_type, self.RETRY_STRATEGIES['unknown']
        )

        # Calculate confidence based on pattern match strength
        confidence = 0.8 if error_type != 'unknown' else 0.4

        # Extract root cause (first meaningful error line)
        root_cause = ""
        for line in error_text.split('\n'):
            if 'Error' in line or 'error' in line.lower():
                root_cause = line.strip()[:200]
                break

        return ErrorAnalysis(
            error_type=error_type,
            root_cause=root_cause or error_text[:200],
            affected_files=files[:3],
            suggested_fix=suggested_fix,
            retry_strategy=strategy,
            confidence=confidence,
        )


class TaskDecomposer:
    """Decomposes complex tasks into smaller subtasks."""

    COMPLEXITY_THRESHOLDS = {
        'simple': 1,      # Single file, single function
        'moderate': 3,    # Few files, straightforward
        'complex': 5,     # Multiple files, dependencies
    }

    def __init__(self, analyzer: CodeAnalyzer):
        self.analyzer = analyzer

    def assess_complexity(self, task) -> str:
        """Assess task complexity based on scope and goal."""
        score = 0

        # File count
        file_count = len(task.scope.files)
        score += file_count

        # Directory scope (broader = more complex)
        if task.scope.directories:
            score += len(task.scope.directories)

        # Goal complexity (word count as proxy)
        word_count = len(task.goal.split())
        if word_count > 50:
            score += 2
        elif word_count > 20:
            score += 1

        # Task type
        if task.type.value in ('feature', 'refactor'):
            score += 1

        # Dependencies
        score += len(task.depends_on)

        if score <= self.COMPLEXITY_THRESHOLDS['simple']:
            return 'simple'
        elif score <= self.COMPLEXITY_THRESHOLDS['moderate']:
            return 'moderate'
        return 'complex'

    def should_decompose(self, task, failure_count: int = 0) -> bool:
        """Determine if a task should be decomposed."""
        complexity = self.assess_complexity(task)

        # Decompose if complex and has failed
        if complexity == 'complex' and failure_count >= 1:
            return True

        # Decompose if moderate and failed multiple times
        return complexity == 'moderate' and failure_count >= 2

    def suggest_subtasks(self, task) -> list[dict]:
        """Suggest how to decompose a task into subtasks."""
        subtasks = []

        # For multi-file tasks, create per-file subtasks
        if len(task.scope.files) > 1:
            for i, file_path in enumerate(task.scope.files):
                subtasks.append({
                    'id': f"{task.id}-part-{i+1}",
                    'type': task.type.value,
                    'priority': task.priority.value,
                    'goal': f"Part {i+1}: Work on {file_path} for: {task.goal}",
                    'scope': {
                        'files': [file_path],
                        'directories': task.scope.directories,
                        'exclude': task.scope.exclude,
                    },
                    'depends_on': [f"{task.id}-part-{i}"] if i > 0 else task.depends_on,
                })
            return subtasks

        # For single-file tasks, try to break by functionality
        # This is a simplified heuristic
        goal_parts = task.goal.split(' and ')
        if len(goal_parts) > 1:
            for i, part in enumerate(goal_parts):
                subtasks.append({
                    'id': f"{task.id}-part-{i+1}",
                    'type': task.type.value,
                    'priority': task.priority.value,
                    'goal': part.strip(),
                    'scope': task.scope.model_dump(),
                    'depends_on': [f"{task.id}-part-{i}"] if i > 0 else task.depends_on,
                })
            return subtasks

        # Can't decompose further
        return []


class LearningMemory:
    """Stores learnings from task executions to improve future runs."""

    def __init__(self, memory_file: Path):
        self.memory_file = memory_file
        self.data = self._load()

    def _load(self) -> dict:
        """Load memory from file."""
        if self.memory_file.exists():
            try:
                with open(self.memory_file) as f:
                    return json.load(f)
            except Exception:
                pass
        return {
            'task_outcomes': [],  # History of task results
            'error_patterns': {},  # Error type -> successful fix patterns
            'file_patterns': {},  # File -> common issues
            'successful_prompts': [],  # Prompts that worked well
        }

    def _save(self) -> None:
        """Save memory to file."""
        try:
            self.memory_file.parent.mkdir(parents=True, exist_ok=True)
            with open(self.memory_file, 'w') as f:
                json.dump(self.data, f, indent=2, default=str)
        except Exception as e:
            logger.warning(f"Failed to save learning memory: {e}")

    def record_outcome(self, task_id: str, task_type: str, success: bool,
                       error_type: Optional[str] = None, attempts: int = 1) -> None:
        """Record a task outcome for learning."""
        self.data['task_outcomes'].append({
            'task_id': task_id,
            'task_type': task_type,
            'success': success,
            'error_type': error_type,
            'attempts': attempts,
        })
        # Keep last 100 outcomes
        self.data['task_outcomes'] = self.data['task_outcomes'][-100:]
        self._save()

    def record_successful_fix(self, error_type: str, fix_approach: str) -> None:
        """Record a successful error fix for future reference."""
        if error_type not in self.data['error_patterns']:
            self.data['error_patterns'][error_type] = []
        self.data['error_patterns'][error_type].append(fix_approach)
        # Keep last 10 per error type
        self.data['error_patterns'][error_type] = self.data['error_patterns'][error_type][-10:]
        self._save()

    def get_success_rate(self, task_type: Optional[str] = None) -> float:
        """Get success rate for tasks."""
        outcomes = self.data['task_outcomes']
        if task_type:
            outcomes = [o for o in outcomes if o['task_type'] == task_type]
        if not outcomes:
            return 0.5  # Default
        return sum(1 for o in outcomes if o['success']) / len(outcomes)

    def get_similar_fixes(self, error_type: str) -> list[str]:
        """Get successful fixes for similar errors."""
        return self.data['error_patterns'].get(error_type, [])


class IntelligentSupervisor:
    """Adds intelligence layer to task supervision."""

    def __init__(self, project_root: Path, memory_file: Optional[Path] = None):
        self.project_root = project_root
        self.analyzer = CodeAnalyzer(project_root)
        self.error_classifier = ErrorClassifier()
        self.decomposer = TaskDecomposer(self.analyzer)
        self.memory = LearningMemory(
            memory_file or (project_root / ".code-partner-memory.json")
        )

    def analyze_task(self, task) -> TaskInsight:
        """Analyze a task to gather insights for better execution."""
        # Assess complexity
        complexity = self.decomposer.assess_complexity(task)

        # Gather file context
        related_code = {}
        estimated_files = list(task.scope.files)

        for file_path in task.scope.files:
            # Get related files
            related = self.analyzer.find_related_files(file_path)
            estimated_files.extend(related)

            # Get relevant code snippets
            ctx = self.analyzer.analyze_file(file_path)
            if ctx.functions:
                # Include function signatures
                snippet = self.analyzer.get_code_snippet(file_path, 'def ', 2)
                if snippet:
                    related_code[file_path] = snippet

        # Find similar completed tasks (from memory)
        similar_tasks = []
        for outcome in self.memory.data['task_outcomes']:
            if outcome['success'] and outcome['task_type'] == task.type.value:
                similar_tasks.append(outcome['task_id'])

        # Determine recommended model with complexity-aware tiering
        recommended_model = self._recommend_model(task, complexity)

        # Identify potential risks
        risks = []
        if len(estimated_files) > 5:
            risks.append("Large scope - many files may be affected")
        if task.type.value == 'refactor':
            risks.append("Refactoring may break existing functionality")
        if not any(f.startswith('test') for f in estimated_files):
            risks.append("No associated test files found")

        # Suggest approach
        approach = self._suggest_approach(task, complexity)

        return TaskInsight(
            complexity=complexity,
            estimated_files=list(set(estimated_files))[:10],
            related_code=related_code,
            similar_completed_tasks=similar_tasks[-3:],
            suggested_approach=approach,
            potential_risks=risks,
            recommended_model=recommended_model,
        )

    # Keywords that indicate simple tasks suitable for haiku
    SIMPLE_TASK_KEYWORDS = [
        '__init__', 'init.py', 'index.ts', 'urls.py', 'admin.py',
        'export all', 'register', 'barrel file', 'routing',
    ]

    # Keywords that indicate complex tasks requiring opus
    COMPLEX_TASK_KEYWORDS = [
        'ai ', 'machine learning', 'mcp', 'stripe', 'payment processing',
        'pdf generation', 'email template', 'celery', 'websocket',
        'real-time', 'integration test', 'e2e test', 'complex',
    ]

    def _recommend_model(self, task, complexity: str) -> str:
        """Recommend model based on task complexity and content."""
        goal_lower = task.goal.lower()

        # Simple tasks -> haiku (fast, cheap)
        if complexity == 'simple' or task.type.value == 'docs':
            return 'haiku'

        # Check for simple task keywords
        if any(kw in goal_lower for kw in self.SIMPLE_TASK_KEYWORDS):
            return 'haiku'

        # Complex tasks -> opus (highest quality)
        if complexity == 'complex':
            # Check for truly complex keywords
            if any(kw in goal_lower for kw in self.COMPLEX_TASK_KEYWORDS):
                return 'opus'
            # Complex but not keyword-matching -> sonnet
            return 'sonnet'

        # Check scope size - many files = more complex
        file_count = len(task.scope.files) + len(task.scope.directories)
        if file_count > 5:
            return 'sonnet'

        # Default: sonnet for moderate tasks
        return 'sonnet'

    def _suggest_approach(self, task, complexity: str) -> str:
        """Suggest an approach for the task."""
        approaches = {
            'fix': "1. Identify the bug location\n2. Understand the expected behavior\n3. Fix with minimal changes\n4. Verify with tests",
            'feature': "1. Understand requirements\n2. Design the interface\n3. Implement core logic\n4. Add error handling\n5. Write tests",
            'refactor': "1. Understand current implementation\n2. Identify improvement areas\n3. Make incremental changes\n4. Verify tests pass after each change",
            'test': "1. Identify edge cases\n2. Write test functions\n3. Use descriptive names\n4. Include both positive and negative tests",
            'docs': "1. Read the code\n2. Add docstrings\n3. Include examples\n4. Document parameters and returns",
        }
        base_approach = approaches.get(task.type.value, approaches['feature'])

        if complexity == 'complex':
            base_approach = "Note: Complex task - consider breaking into smaller steps\n\n" + base_approach

        return base_approach

    def analyze_error(self, error_text: str, task, attempt: int) -> ErrorAnalysis:
        """Analyze an error with context for smart retry."""
        analysis = self.error_classifier.classify(error_text)

        # Check if we've seen similar errors
        similar_fixes = self.memory.get_similar_fixes(analysis.error_type)
        if similar_fixes:
            analysis.suggested_fix += "\n\nPrevious successful fixes:\n- " + "\n- ".join(similar_fixes[-3:])

        # Adjust strategy based on attempts
        if attempt >= 2 and analysis.retry_strategy == 'same':
            analysis.retry_strategy = 'targeted'
        if attempt >= 3:
            if self.decomposer.should_decompose(task, attempt):
                analysis.retry_strategy = 'decompose'
            else:
                analysis.retry_strategy = 'escalate'

        return analysis

    def enhance_prompt(self, base_prompt: str, task, insight: TaskInsight) -> str:
        """Enhance a prompt with gathered intelligence."""
        enhancements = []

        # Add complexity note
        if insight.complexity == 'complex':
            enhancements.append(
                "NOTE: This is a complex task. Focus on one aspect at a time and ensure tests pass."
            )

        # Add related code context
        if insight.related_code:
            code_context = "\n\nRelevant existing code:\n"
            for file_path, snippet in list(insight.related_code.items())[:2]:
                code_context += f"\n{file_path}:\n```python\n{snippet}\n```\n"
            enhancements.append(code_context)

        # Add potential risks
        if insight.potential_risks:
            enhancements.append(
                "\nPotential risks to watch for:\n- " + "\n- ".join(insight.potential_risks)
            )

        # Add approach suggestion
        enhancements.append(f"\nSuggested approach:\n{insight.suggested_approach}")

        if enhancements:
            return base_prompt + "\n\n---\nAdditional Context:\n" + "\n".join(enhancements)
        return base_prompt

    def generate_retry_prompt(self, task, error_analysis: ErrorAnalysis,
                              original_prompt: str, attempt: int) -> str:
        """Generate an intelligent retry prompt based on error analysis."""
        if error_analysis.retry_strategy == 'targeted':
            return f"""Previous attempt failed with: {error_analysis.error_type}

Error details:
{error_analysis.root_cause}

Affected files: {', '.join(error_analysis.affected_files) or 'unknown'}

{error_analysis.suggested_fix}

Please fix this specific issue. Focus only on the error - don't make other changes.

Original task: {task.goal}
"""
        elif error_analysis.retry_strategy == 'decompose':
            return f"""The task appears too complex. Let's break it down.

Original goal: {task.goal}

Previous error: {error_analysis.root_cause}

Please complete just the first logical step of this task. We'll handle the rest in subsequent tasks.
"""
        else:
            # 'same' strategy - just add error context
            return f"""Previous attempt failed:
{error_analysis.root_cause}

{error_analysis.suggested_fix}

Please try again, fixing the issue mentioned above.

Original task: {task.goal}
"""

    def record_outcome(self, task, success: bool, error_type: Optional[str] = None,
                       attempts: int = 1, fix_approach: Optional[str] = None) -> None:
        """Record task outcome for learning."""
        self.memory.record_outcome(
            task_id=task.id,
            task_type=task.type.value,
            success=success,
            error_type=error_type,
            attempts=attempts,
        )
        if success and error_type and fix_approach:
            self.memory.record_successful_fix(error_type, fix_approach)
