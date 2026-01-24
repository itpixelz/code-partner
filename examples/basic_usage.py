#!/usr/bin/env python3
"""Basic usage example for Code Partner.

This example demonstrates how to programmatically create and manage tasks.
Run with: python examples/basic_usage.py
"""

from pathlib import Path
from code_partner.models.task import Task, TaskType, TaskStatus, Priority, TaskScope
from code_partner.core.task_queue import TaskQueue


def main():
    # Create a temporary tasks file
    tasks_file = Path("example_tasks.json")

    # Initialize the task queue
    queue = TaskQueue(tasks_file)
    print(f"Task queue initialized: {tasks_file}")

    # Create some example tasks
    tasks = [
        Task(
            id="example-fix-001",
            type=TaskType.FIX,
            priority=Priority.HIGH,
            goal="Fix the login validation bug",
            scope=TaskScope(
                files=["src/auth/login.py"],
                directories=["src/auth/"]
            ),
            constraints=[
                "Do not change the function signature",
                "Add proper error messages"
            ],
            done_when=[
                "Login works with valid credentials",
                "Invalid credentials show error message",
                "All tests pass"
            ],
            validators=["pytest", "ruff"],
            max_retries=3
        ),
        Task(
            id="example-test-001",
            type=TaskType.TEST,
            priority=Priority.MEDIUM,
            goal="Add unit tests for the login module",
            scope=TaskScope(directories=["tests/"]),
            done_when=["Coverage > 80%"],
            validators=["pytest"],
            depends_on=["example-fix-001"]  # Depends on the fix task
        ),
        Task(
            id="example-docs-001",
            type=TaskType.DOCS,
            priority=Priority.LOW,
            goal="Update README with new login flow",
            scope=TaskScope(files=["README.md"]),
            done_when=["README documents login process"]
        ),
    ]

    # Add tasks to the queue
    for task in tasks:
        queue.add(task)
        print(f"Added task: {task.id} ({task.type.value}, {task.priority.value})")

    print("\n" + "=" * 50)

    # Get queue statistics
    stats = queue.get_stats()
    print("Task Statistics:")
    for status, count in stats.items():
        print(f"  {status}: {count}")

    print("\n" + "=" * 50)

    # Get the next task to execute (respects priority and dependencies)
    next_task = queue.get_next_task()
    if next_task:
        print(f"Next task to execute: {next_task.id}")
        print(f"  Type: {next_task.type.value}")
        print(f"  Priority: {next_task.priority.value}")
        print(f"  Goal: {next_task.goal}")
        print(f"  Scope files: {next_task.scope.files}")
        print(f"  Validators: {next_task.validators}")

    print("\n" + "=" * 50)

    # Simulate task execution
    print("Simulating task execution...")

    # Mark task as in progress
    queue.update_status(next_task.id, TaskStatus.IN_PROGRESS)
    print(f"  {next_task.id} -> IN_PROGRESS")

    # Simulate completion
    queue.update_status(next_task.id, TaskStatus.COMPLETED)
    print(f"  {next_task.id} -> COMPLETED")

    # Now the dependent task should be available
    next_task = queue.get_next_task()
    if next_task:
        print(f"\nNext available task: {next_task.id}")
        print(f"  (Was blocked by dependency, now unblocked)")

    # Cleanup
    tasks_file.unlink()
    print(f"\nCleaned up: {tasks_file}")


if __name__ == "__main__":
    main()
