"""Task-type-specific prompt generation for Claude."""

from ..models.task import Task, TaskType


class PromptEngine:
    """Generates structured prompts for different task types."""

    # Base template for all tasks
    BASE_TEMPLATE = """You are a senior software engineer working on an automated task.

## Task: {task_id}
**Type**: {task_type}
**Goal**: {goal}

### Scope
{scope_section}

### Constraints
{constraints_section}

### Success Criteria
{done_when_section}

### Instructions
{type_specific_instructions}

**Important Rules:**
- Work autonomously without asking questions
- Only modify files within the specified scope
- Stop when the success criteria are met
- If you encounter a blocking issue, explain it clearly and stop

After completing the task, provide a brief summary of changes made.
"""

    TYPE_INSTRUCTIONS = {
        TaskType.FIX: """
You are fixing a bug or error. Follow these steps:
1. First, understand the error by reading relevant files and error messages
2. Identify the root cause (not just symptoms)
3. Implement the minimal fix that resolves the issue
4. Ensure the fix doesn't introduce regressions
5. Add or update tests to prevent recurrence if appropriate
""",
        TaskType.REFACTOR: """
You are refactoring existing code. Follow these steps:
1. Understand the current implementation thoroughly
2. Identify the specific improvements to make
3. Refactor incrementally, testing after each change
4. Maintain all existing functionality (no behavior changes)
5. Improve readability, maintainability, or performance as specified
""",
        TaskType.TEST: """
You are writing or improving tests. Follow these steps:
1. Understand the code being tested
2. Identify edge cases and important scenarios
3. Write clear, focused test cases with descriptive names
4. Use appropriate assertions and fixtures
5. Aim for meaningful coverage, not just line coverage
""",
        TaskType.DOCS: """
You are writing or improving documentation. Follow these steps:
1. Understand the code/feature being documented
2. Write clear, accurate documentation
3. Include examples where helpful
4. Follow existing documentation style in the project
5. Update any related documentation that references this content
""",
        TaskType.FEATURE: """
You are implementing a new feature. Follow these steps:
1. Understand the requirements fully before coding
2. Design the implementation approach
3. Implement incrementally with tests
4. Follow existing patterns and conventions in the codebase
5. Document the new feature appropriately
""",
    }

    MINIMAL_TEMPLATE = """## Task: {task_id}
**Goal**: {goal}

### Scope
{scope_section}

### Success Criteria
{done_when_section}

Work autonomously. Only modify files in scope. Stop when criteria are met.
"""

    def generate_minimal_prompt(self, task: Task) -> str:
        """Generate a minimal prompt for simple tasks (~200 tokens)."""
        scope_section = self._format_scope(task)
        done_when_section = self._format_done_when(task)

        return self.MINIMAL_TEMPLATE.format(
            task_id=task.id,
            goal=task.goal,
            scope_section=scope_section,
            done_when_section=done_when_section,
        )

    def generate_prompt_for_complexity(self, task: Task, complexity: str = "moderate",
                                       prior_context: str = "",
                                       project_patterns: str = "") -> str:
        """Generate a prompt sized to task complexity with optional context."""
        if complexity == "simple":
            prompt = self.generate_minimal_prompt(task)
        else:
            prompt = self.generate_prompt(task)

        if project_patterns:
            prompt += f"\n\n### Project Patterns\nFollow these conventions:\n{project_patterns}\n"

        if prior_context:
            prompt += f"\n\n### Prior Work (from dependency tasks)\n{prior_context}\n"

        return prompt

    def generate_prompt(self, task: Task) -> str:
        """Generate a complete prompt for the given task.

        Args:
            task: The Task object containing task details including id, type, goal,
                scope, constraints, and success criteria.

        Returns:
            A formatted string containing the complete prompt that includes the task
            details, scope, constraints, success criteria, and type-specific
            instructions.

        Example:
            >>> engine = PromptEngine()
            >>> task = Task(id="fix-bug", type=TaskType.FIX, goal="Fix login bug")
            >>> prompt = engine.generate_prompt(task)
        """
        scope_section = self._format_scope(task)
        constraints_section = self._format_constraints(task)
        done_when_section = self._format_done_when(task)
        type_instructions = self.TYPE_INSTRUCTIONS.get(task.type, "")

        return self.BASE_TEMPLATE.format(
            task_id=task.id,
            task_type=task.type.value,
            goal=task.goal,
            scope_section=scope_section,
            constraints_section=constraints_section,
            done_when_section=done_when_section,
            type_specific_instructions=type_instructions,
        )

    def _format_scope(self, task: Task) -> str:
        """Format the scope section of the prompt.

        Args:
            task: The Task object containing scope information (files, directories,
                and exclusions).

        Returns:
            A formatted string listing files to modify, directories to work in, and
            excluded items, or a message indicating no scope restrictions.
        """
        lines = []

        if task.scope.files:
            lines.append("**Files to modify:**")
            for f in task.scope.files:
                lines.append(f"- `{f}`")

        if task.scope.directories:
            lines.append("**Directories to work in:**")
            for d in task.scope.directories:
                lines.append(f"- `{d}`")

        if task.scope.exclude:
            lines.append("**Excluded (do not touch):**")
            for e in task.scope.exclude:
                lines.append(f"- `{e}`")

        return "\n".join(lines) if lines else "No specific scope restrictions."

    def _format_constraints(self, task: Task) -> str:
        """Format constraints as a numbered list.

        Args:
            task: The Task object containing a list of constraints.

        Returns:
            A formatted string with numbered constraints, or a message indicating
            no specific constraints.
        """
        if not task.constraints:
            return "No specific constraints."
        return "\n".join(
            f"{i+1}. {c}"
            for i, c in enumerate(task.constraints)
        )

    def _format_done_when(self, task: Task) -> str:
        """Format success criteria as a checklist.

        Args:
            task: The Task object containing success criteria (done_when list).

        Returns:
            A formatted string with checkbox-style success criteria, or a message
            indicating no specific criteria defined.
        """
        if not task.done_when:
            return "No specific success criteria defined."
        return "\n".join(
            f"- [ ] {criterion}"
            for criterion in task.done_when
        )

    def generate_retry_prompt(
        self,
        task: Task,
        previous_error: str,
        attempt_number: int,
    ) -> str:
        """Generate a prompt for retrying after a failure.

        Args:
            task: The Task object being retried.
            previous_error: The error message or output from the failed attempt.
                Will be truncated to 2000 characters in the output.
            attempt_number: The current attempt number (used to show progress
                against max_retries).

        Returns:
            A complete prompt string that includes the base task prompt plus a
            retry section with the error details and guidance for the next attempt.

        Example:
            >>> engine = PromptEngine()
            >>> task = Task(id="fix-bug", type=TaskType.FIX, goal="Fix bug", max_retries=3)
            >>> error = "TypeError: undefined is not a function"
            >>> prompt = engine.generate_retry_prompt(task, error, 2)
        """
        base_prompt = self.generate_prompt(task)

        retry_section = f"""

---

### Previous Attempt Failed (Attempt {attempt_number}/{task.max_retries})

The previous attempt resulted in the following error:

```
{previous_error[:2000]}
```

Please analyze this error and try a different approach. Focus on:
1. Understanding WHY the previous attempt failed
2. Avoiding the same mistake
3. Testing your changes before considering the task complete
"""
        return base_prompt + retry_section

    def generate_validation_fix_prompt(
        self,
        task: Task,
        validation_errors: list[str],
        attempt_number: int,
    ) -> str:
        """Generate a prompt specifically for fixing validation failures.

        Args:
            task: The Task object that had validation failures.
            validation_errors: A list of validation error messages (e.g., test
                failures, linting errors). Only the first 20 errors are included
                in the output.
            attempt_number: The current attempt number (used to show progress
                against max_retries).

        Returns:
            A complete prompt string that includes the base task prompt plus a
            validation fix section with specific error details and focused
            guidance to fix only the validation issues.

        Example:
            >>> engine = PromptEngine()
            >>> task = Task(id="add-feature", type=TaskType.FEATURE, goal="Add feature", max_retries=3)
            >>> errors = ["test_login failed: AssertionError", "E501 line too long"]
            >>> prompt = engine.generate_validation_fix_prompt(task, errors, 1)
        """
        base_prompt = self.generate_prompt(task)

        errors_text = "\n".join(f"- {e}" for e in validation_errors[:20])

        fix_section = f"""

---

### Validation Failed (Attempt {attempt_number}/{task.max_retries})

The code changes were made but validation failed. Here are the specific errors:

{errors_text}

Please fix ONLY these validation errors. Do not make unrelated changes.
Focus on making the tests pass and fixing any linting issues.
"""
        return base_prompt + fix_section

    def generate_smart_retry_prompt(
        self,
        task: Task,
        previous_error: str,
        attempt_number: int,
    ) -> str:
        """Generate a smart retry prompt that analyzes error type and provides targeted guidance.

        Args:
            task: The Task object being retried.
            previous_error: The error message or output from the failed attempt.
            attempt_number: The current attempt number.

        Returns:
            A prompt with targeted guidance based on error analysis.
        """
        base_prompt = self.generate_prompt(task)

        # Analyze error type
        error_analysis = self._analyze_error(previous_error)

        retry_section = f"""

---

### Previous Attempt Failed (Attempt {attempt_number}/{task.max_retries})

**Error Analysis:** {error_analysis['type']}

{error_analysis['guidance']}

**Specific Errors:**
```
{previous_error[:3000]}
```

**Action Items:**
{error_analysis['action_items']}

Focus on fixing the root cause, not just the symptoms. Test your changes before considering the task complete.
"""
        return base_prompt + retry_section

    def _analyze_error(self, error: str) -> dict:
        """Analyze error and return type, guidance, and action items."""
        error_lower = error.lower()

        # Test failures
        if "failed" in error_lower and ("assert" in error_lower or "test" in error_lower):
            return {
                "type": "Test Failure",
                "guidance": """The tests are failing. This usually means:
1. The implementation doesn't match expected behavior
2. Edge cases aren't handled
3. Return values or data structures are incorrect""",
                "action_items": """
1. Read the failing test carefully to understand what's expected
2. Compare expected vs actual values in the assertion
3. Trace through your code to find where behavior diverges
4. Fix the implementation to match the test's expectations
5. Run the specific failing test to verify the fix"""
            }

        # Syntax errors
        if "syntaxerror" in error_lower or "invalid syntax" in error_lower:
            return {
                "type": "Syntax Error",
                "guidance": """There's a Python syntax error. Common causes:
1. Missing or extra parentheses, brackets, or braces
2. Missing colons after if/for/def/class statements
3. Incorrect indentation
4. Missing commas in lists or function calls""",
                "action_items": """
1. Go to the exact line number mentioned in the error
2. Check for missing/extra punctuation
3. Verify indentation is consistent (spaces vs tabs)
4. Look at the line BEFORE the error - often the issue is there
5. Run python -m py_compile <file> to verify syntax"""
            }

        # Import errors
        if "importerror" in error_lower or "modulenotfounderror" in error_lower or "no module named" in error_lower:
            return {
                "type": "Import Error",
                "guidance": """A module or package couldn't be imported. Common causes:
1. Module doesn't exist or isn't installed
2. Circular import between modules
3. Typo in module name
4. Wrong relative/absolute import path""",
                "action_items": """
1. Check if the module name is spelled correctly
2. Verify the module exists at the expected path
3. If it's a third-party package, ensure it's in requirements
4. Check for circular imports between files
5. Try using absolute imports instead of relative"""
            }

        # Type errors
        if "typeerror" in error_lower:
            return {
                "type": "Type Error",
                "guidance": """An operation received an unexpected type. Common causes:
1. Calling a method on None (NoneType)
2. Wrong number of arguments to a function
3. Mixing incompatible types (string + int)
4. Incorrect return type from a function""",
                "action_items": """
1. Check what type the variable actually is (add debug prints if needed)
2. Trace where the unexpected None/type comes from
3. Verify function signatures match their calls
4. Add type checks or default values where appropriate"""
            }

        # Attribute errors
        if "attributeerror" in error_lower:
            return {
                "type": "Attribute Error",
                "guidance": """An object doesn't have the expected attribute/method. Common causes:
1. Typo in attribute/method name
2. Object is None when it should be something else
3. Wrong object type (list vs dict, etc.)
4. Missing import or initialization""",
                "action_items": """
1. Check the spelling of the attribute/method
2. Verify the object isn't None at that point
3. Print type(obj) to see what you're actually working with
4. Check if the class/object definition is correct"""
            }

        # Name errors
        if "nameerror" in error_lower:
            return {
                "type": "Name Error",
                "guidance": """A variable or name isn't defined. Common causes:
1. Typo in variable name
2. Variable used before assignment
3. Missing import statement
4. Variable defined in different scope""",
                "action_items": """
1. Check spelling of the undefined name
2. Ensure the variable is defined before use
3. Add missing import if it's a module/class
4. Check variable scope (local vs global)"""
            }

        # Index/Key errors
        if "indexerror" in error_lower or "keyerror" in error_lower:
            return {
                "type": "Index/Key Error",
                "guidance": """Trying to access an invalid index or key. Common causes:
1. List index out of bounds
2. Dictionary key doesn't exist
3. Empty collection being accessed
4. Off-by-one error in loop""",
                "action_items": """
1. Check if the collection is empty before accessing
2. Use .get() for dictionaries to provide defaults
3. Verify loop bounds are correct
4. Add bounds checking before index access"""
            }

        # Lint errors
        if any(code in error for code in ["E501", "E302", "F401", "W503", "C901"]):
            return {
                "type": "Linting Error",
                "guidance": """Code style/quality issues detected. Common issues:
- E501: Line too long (>88/120 chars)
- F401: Unused import
- F841: Unused variable
- E302: Expected 2 blank lines""",
                "action_items": """
1. For long lines: break into multiple lines or use parentheses
2. For unused imports: remove them
3. For unused variables: remove or prefix with _
4. For spacing: add/remove blank lines as needed
5. Run 'ruff check --fix' to auto-fix simple issues"""
            }

        # Scope violation
        if "out-of-scope" in error_lower or "scope violation" in error_lower:
            return {
                "type": "Scope Violation",
                "guidance": """Files were modified that aren't in the allowed scope.
Only modify files explicitly listed in the task scope.""",
                "action_items": """
1. Review which files you modified
2. Only change files in the scope.files list
3. Only work within scope.directories
4. If you need to modify other files, explain why in comments"""
            }

        # Generic error
        return {
            "type": "Execution Error",
            "guidance": """The previous attempt encountered an error. Review the error message carefully.""",
            "action_items": """
1. Read the full error message and traceback
2. Identify the exact line and file causing the issue
3. Understand what operation failed and why
4. Fix the root cause, not just the symptom
5. Test thoroughly before completing"""
        }

    def generate_retry_with_diff_prompt(
        self,
        task: Task,
        previous_error: str,
        partial_diff: str,
        attempt_number: int,
    ) -> str:
        """Generate a retry prompt that includes the partial diff from the failed attempt."""
        base_prompt = self.generate_prompt(task)

        return f"""{base_prompt}

---

### Continuing From Partial Work (Attempt {attempt_number}/{task.max_retries})

The previous attempt made progress but failed. Here's what was changed so far:

```diff
{partial_diff[:5000]}
```

**Error encountered:**
```
{previous_error[:2000]}
```

Continue from where the previous attempt left off. Fix the error and complete the remaining work.
Do NOT redo work that's already been done correctly.
"""

    def generate_batch_prompt(self, tasks: list[Task]) -> str:
        """Generate a single prompt for multiple related tasks."""
        sections = []
        for i, task in enumerate(tasks, 1):
            scope = self._format_scope(task)
            done_when = self._format_done_when(task)
            sections.append(f"""## Task {i}: {task.id}
**Type**: {task.type.value}
**Goal**: {task.goal}

### Scope
{scope}

### Success Criteria
{done_when}
""")

        return f"""You are a senior software engineer working on multiple related automated tasks.
Complete ALL of the following tasks in order. Work autonomously without asking questions.
Only modify files within each task's specified scope.

{'---'.join(sections)}

**Important Rules:**
- Complete each task fully before moving to the next
- Only modify files within each task's specified scope
- Stop when all success criteria are met for all tasks
- If you encounter a blocking issue, explain it clearly and stop

After completing all tasks, provide a brief summary of changes made for each task.
"""
