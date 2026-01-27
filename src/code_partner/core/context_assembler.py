"""Assembles context from prior completed tasks for downstream tasks."""

import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger("code_partner.context_assembler")

# Max bytes of context per dependency
MAX_CONTEXT_PER_DEP = 8192


class ContextAssembler:
    """Gathers code context from completed dependency tasks."""

    def __init__(self, project_root: Path):
        self.project_root = project_root

    def gather_dependency_context(
        self,
        task,
        completed_tasks: dict,
        failed_tasks: Optional[dict] = None,
    ) -> str:
        """Gather context from completed dependency tasks.

        Args:
            task: The current task that needs context
            completed_tasks: Dict of task_id -> Task for completed dependencies
            failed_tasks: Dict of task_id -> Task for failed tasks (for warnings)

        Returns:
            Formatted string of prior work context to inject into prompt
        """
        sections = []

        # Add context from completed dependencies
        for dep_id in task.depends_on:
            if dep_id in completed_tasks:
                dep_task = completed_tasks[dep_id]
                context = self._extract_task_context(dep_task)
                if context:
                    sections.append(f"### From completed task `{dep_id}`:\n{context}")

        # Add warnings about failed tasks that touched files in our scope
        if failed_tasks:
            warnings = self._get_failure_warnings(task, failed_tasks)
            if warnings:
                sections.append(f"### Warnings:\n{warnings}")

        if not sections:
            return ""

        return "\n\n".join(sections)

    def _extract_task_context(self, task) -> str:
        """Extract relevant code context from a completed task's scope files."""
        context_parts = []
        total_size = 0

        for file_path in task.scope.files:
            if total_size >= MAX_CONTEXT_PER_DEP:
                break

            full_path = self.project_root / file_path
            if not full_path.exists():
                continue

            try:
                content = full_path.read_text()
                # Truncate large files
                if len(content) > MAX_CONTEXT_PER_DEP // 2:
                    content = content[:MAX_CONTEXT_PER_DEP // 2] + "\n... (truncated)"

                ext = full_path.suffix
                lang = self._ext_to_lang(ext)
                context_parts.append(f"`{file_path}`:\n```{lang}\n{content}\n```")
                total_size += len(content)
            except Exception as e:
                logger.debug(f"Could not read {file_path}: {e}")

        # Also include files from directories (limited)
        for directory in task.scope.directories[:2]:
            if total_size >= MAX_CONTEXT_PER_DEP:
                break
            dir_path = self.project_root / directory
            if not dir_path.exists():
                continue
            for ext_pattern in ('*.py', '*.ts'):
                for f in sorted(dir_path.glob(ext_pattern))[:3]:
                    if total_size >= MAX_CONTEXT_PER_DEP:
                        break
                    try:
                        content = f.read_text()
                        if len(content) > 2000:
                            content = content[:2000] + "\n... (truncated)"
                        rel_path = f.relative_to(self.project_root)
                        lang = self._ext_to_lang(f.suffix)
                        context_parts.append(f"`{rel_path}`:\n```{lang}\n{content}\n```")
                        total_size += len(content)
                    except Exception:
                        continue

        return "\n\n".join(context_parts) if context_parts else ""

    def _get_failure_warnings(self, task, failed_tasks: dict) -> str:
        """Generate warnings about failed tasks that may affect the current task."""
        warnings = []

        task_scope_files = set(task.scope.files)
        task_scope_dirs = set(task.scope.directories)

        for failed_id, failed_task in failed_tasks.items():
            # Check if failed task modified files in our scope
            modified = getattr(failed_task.metadata, 'modified_files', [])
            if not modified:
                continue

            overlapping = []
            for mod_file in modified:
                if mod_file in task_scope_files or any(mod_file.startswith(d.rstrip('/') + '/') for d in task_scope_dirs):
                    overlapping.append(mod_file)

            if overlapping:
                warnings.append(
                    f"- Task `{failed_id}` FAILED but modified files in your scope: "
                    f"{', '.join(overlapping[:5])}. These files may contain partial/incorrect code."
                )

        return "\n".join(warnings) if warnings else ""

    @staticmethod
    def _ext_to_lang(ext: str) -> str:
        """Map file extension to language name for code blocks."""
        mapping = {
            '.py': 'python',
            '.ts': 'typescript',
            '.js': 'javascript',
            '.html': 'html',
            '.scss': 'scss',
            '.css': 'css',
            '.json': 'json',
            '.yaml': 'yaml',
            '.yml': 'yaml',
        }
        return mapping.get(ext, '')
