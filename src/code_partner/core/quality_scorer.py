"""Scores output quality to detect stubs, incomplete code, and low-quality output."""

import ast
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

logger = logging.getLogger("code_partner.quality_scorer")


@dataclass
class QualityReport:
    """Quality assessment of task output."""
    score: float  # 0.0 to 1.0
    stubs_found: list[str] = field(default_factory=list)
    syntax_errors: list[str] = field(default_factory=list)
    completeness_ratio: float = 1.0
    issues: list[str] = field(default_factory=list)

    @property
    def is_acceptable(self) -> bool:
        return self.score >= 0.7

    def summary(self) -> str:
        """Human-readable summary."""
        lines = [f"Quality Score: {self.score:.2f}/1.00"]
        if self.stubs_found:
            lines.append(f"Stubs found ({len(self.stubs_found)}):")
            for stub in self.stubs_found[:5]:
                lines.append(f"  - {stub}")
        if self.syntax_errors:
            lines.append(f"Syntax errors ({len(self.syntax_errors)}):")
            for err in self.syntax_errors[:3]:
                lines.append(f"  - {err}")
        if self.issues:
            lines.append(f"Issues ({len(self.issues)}):")
            for issue in self.issues[:5]:
                lines.append(f"  - {issue}")
        return "\n".join(lines)


class QualityScorer:
    """Scores the quality of code output from tasks."""

    # Patterns that indicate stub/incomplete code
    STUB_PATTERNS_PY = [
        (r'^\s*pass\s*$', 'Python pass statement (empty implementation)'),
        (r'raise NotImplementedError', 'NotImplementedError (stub)'),
        (r'#\s*TODO', 'TODO comment'),
        (r'#\s*FIXME', 'FIXME comment'),
        (r'#\s*HACK', 'HACK comment'),
        (r'\.\.\.', 'Ellipsis (stub body)'),
    ]

    STUB_PATTERNS_TS = [
        (r'throw new Error\([\'"]not implemented', 'Not implemented error'),
        (r'//\s*TODO', 'TODO comment'),
        (r'console\.log\([\'"]TODO', 'TODO console.log'),
        (r'alert\(', 'alert() call'),
        (r'return\s+null\s*;?\s*//\s*(?:todo|placeholder|stub)', 'Stub return null'),
    ]

    def __init__(self, project_root: Path):
        self.project_root = project_root

    def score_task_output(self, task, changed_files: list[str]) -> QualityReport:
        """Score the quality of files modified by a task."""
        report = QualityReport(score=1.0)

        if not changed_files:
            report.score = 0.5
            report.issues.append("No files were modified")
            return report

        total_deductions = 0.0

        for file_path in changed_files:
            full_path = self.project_root / file_path
            if not full_path.exists():
                continue

            try:
                content = full_path.read_text()
            except Exception:
                continue

            ext = full_path.suffix.lower()

            # Check for stubs
            stubs = self._check_stubs(content, file_path, ext)
            report.stubs_found.extend(stubs)

            # Check Python syntax
            if ext == '.py':
                syntax_err = self._check_python_syntax(content, file_path)
                if syntax_err:
                    report.syntax_errors.append(syntax_err)

            # Check for empty files
            lines = [
                line for line in content.splitlines()
                if line.strip() and not line.strip().startswith('#')
            ]
            if len(lines) < 3 and ext in ('.py', '.ts', '.js'):
                report.issues.append(f"{file_path}: Very few lines of code ({len(lines)})")

        # Calculate deductions
        if report.stubs_found:
            total_deductions += min(0.3, len(report.stubs_found) * 0.05)
            logger.info(f"Quality: {len(report.stubs_found)} stubs found")

        if report.syntax_errors:
            total_deductions += min(0.4, len(report.syntax_errors) * 0.2)
            logger.info(f"Quality: {len(report.syntax_errors)} syntax errors")

        if report.issues:
            total_deductions += min(0.2, len(report.issues) * 0.05)

        # Check completeness against done_when
        if task.done_when:
            done_count = sum(1 for _ in changed_files)  # Rough proxy
            criteria_count = len(task.done_when)
            report.completeness_ratio = min(1.0, done_count / max(1, criteria_count))
            if report.completeness_ratio < 0.5:
                total_deductions += 0.1

        report.score = max(0.0, 1.0 - total_deductions)
        return report

    def _check_stubs(self, content: str, file_path: str, ext: str) -> list[str]:
        """Check for stub/incomplete patterns in code."""
        stubs: list[str] = []

        if ext == '.py':
            patterns = self.STUB_PATTERNS_PY
        elif ext in ('.ts', '.js'):
            patterns = self.STUB_PATTERNS_TS
        else:
            return stubs

        for pattern, description in patterns:
            matches = re.findall(pattern, content, re.MULTILINE | re.IGNORECASE)
            if matches:
                # Filter out legitimate uses of pass (e.g., in abstract methods)
                if pattern == r'^\s*pass\s*$':
                    # Count pass statements vs total functions/methods
                    func_count = len(re.findall(r'def\s+\w+', content))
                    pass_count = len(matches)
                    # Only flag if >30% of functions are pass-only
                    if func_count > 0 and pass_count / func_count > 0.3:
                        stubs.append(
                            f"{file_path}: {pass_count} {description} "
                            f"({pass_count}/{func_count} functions)"
                        )
                else:
                    stubs.append(f"{file_path}: {len(matches)}x {description}")

        return stubs

    def _check_python_syntax(self, content: str, file_path: str) -> Optional[str]:
        """Check Python file for syntax errors."""
        try:
            ast.parse(content)
            return None
        except SyntaxError as e:
            return f"{file_path}:{e.lineno}: {e.msg}"

    def generate_quality_fix_prompt(self, report: QualityReport) -> str:
        """Generate a prompt to fix quality issues."""
        issues = []

        if report.stubs_found:
            issues.append("INCOMPLETE IMPLEMENTATIONS (stubs found):")
            for stub in report.stubs_found:
                issues.append(f"  - {stub}")
            issues.append("\nReplace all pass statements, TODO comments, and NotImplementedError "
                         "with actual working implementations.")

        if report.syntax_errors:
            issues.append("SYNTAX ERRORS:")
            for err in report.syntax_errors:
                issues.append(f"  - {err}")
            issues.append("\nFix all syntax errors.")

        return "\n".join(issues)
