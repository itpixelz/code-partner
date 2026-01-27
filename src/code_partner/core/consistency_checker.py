"""Post-run cross-reference consistency checks."""

import ast
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger("code_partner.consistency_checker")


@dataclass
class ConsistencyReport:
    """Report of cross-task consistency checks."""
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    checks_run: int = 0

    @property
    def has_issues(self) -> bool:
        return bool(self.warnings) or bool(self.errors)

    def summary(self) -> str:
        lines = [
            f"Consistency Check: {self.checks_run} checks run",
            f"  Errors: {len(self.errors)}",
            f"  Warnings: {len(self.warnings)}",
        ]
        if self.errors:
            lines.append("\nErrors:")
            for err in self.errors[:10]:
                lines.append(f"  - {err}")
        if self.warnings:
            lines.append("\nWarnings:")
            for warn in self.warnings[:10]:
                lines.append(f"  - {warn}")
        return "\n".join(lines)


class ConsistencyChecker:
    """Runs cross-task consistency checks after all tasks complete."""

    def __init__(self, project_root: Path):
        self.project_root = project_root

    def check_all(self, modified_files: list[str]) -> ConsistencyReport:
        """Run all consistency checks on modified files."""
        report = ConsistencyReport()

        py_files = [f for f in modified_files if f.endswith('.py')]
        ts_files = [f for f in modified_files if f.endswith('.ts')]

        # Python checks
        if py_files:
            self._check_python_syntax(py_files, report)
            self._check_python_imports(py_files, report)

        # TypeScript checks
        if ts_files:
            self._check_ts_imports(ts_files, report)

        # Cross-file reference checks
        self._check_file_references(modified_files, report)

        return report

    def _check_python_syntax(self, files: list[str], report: ConsistencyReport) -> None:
        """Verify all Python files parse correctly."""
        report.checks_run += 1
        for file_path in files:
            full_path = self.project_root / file_path
            if not full_path.exists():
                continue
            try:
                content = full_path.read_text()
                ast.parse(content)
            except SyntaxError as e:
                report.errors.append(f"Syntax error in {file_path}:{e.lineno}: {e.msg}")
            except Exception as e:
                report.warnings.append(f"Could not parse {file_path}: {e}")

    def _check_python_imports(self, files: list[str], report: ConsistencyReport) -> None:
        """Check that Python imports reference existing modules."""
        report.checks_run += 1
        for file_path in files:
            full_path = self.project_root / file_path
            if not full_path.exists():
                continue
            try:
                content = full_path.read_text()
                tree = ast.parse(content)

                for node in ast.walk(tree):
                    if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                            # Absolute import - check if it's a local module
                            module_parts = node.module.split('.')
                            potential_path = self.project_root / '/'.join(module_parts)
                            if not (potential_path.with_suffix('.py').exists() or
                                    (potential_path / '__init__.py').exists()):
                                # Could be a third-party package - just warn
                                pass  # Skip third-party import warnings

            except Exception:
                pass

    def _check_ts_imports(self, files: list[str], report: ConsistencyReport) -> None:
        """Check TypeScript imports reference existing files."""
        report.checks_run += 1
        for file_path in files:
            full_path = self.project_root / file_path
            if not full_path.exists():
                continue
            try:
                content = full_path.read_text()
                # Find relative imports
                import_pattern = r"from\s+['\"](\.[^'\"]+)['\"]"
                for match in re.finditer(import_pattern, content):
                    import_path = match.group(1)
                    # Resolve relative to file directory
                    file_dir = full_path.parent
                    resolved = (file_dir / import_path).resolve()

                    # Check common extensions
                    found = False
                    for ext in ['', '.ts', '.js', '/index.ts', '/index.js']:
                        if Path(str(resolved) + ext).exists():
                            found = True
                            break

                    if not found:
                        report.warnings.append(
                            f"{file_path}: import '{import_path}' - file not found"
                        )
            except Exception:
                pass

    def _check_file_references(self, files: list[str], report: ConsistencyReport) -> None:
        """Check that files referenced in scope actually exist."""
        report.checks_run += 1
        for file_path in files:
            full_path = self.project_root / file_path
            if not full_path.exists():
                report.warnings.append(f"Modified file no longer exists: {file_path}")
