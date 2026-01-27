"""Detects project coding conventions for consistent code generation."""

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

logger = logging.getLogger("code_partner.pattern_detector")


@dataclass
class ProjectPatterns:
    """Detected project coding patterns and conventions."""
    import_style: str = "absolute"  # absolute or relative
    base_classes: list[str] = field(default_factory=list)
    decorator_patterns: list[str] = field(default_factory=list)
    naming_conventions: dict[str, str] = field(default_factory=dict)
    file_structure: dict[str, str] = field(default_factory=dict)
    common_imports: list[str] = field(default_factory=list)
    docstring_style: str = "google"  # google, numpy, sphinx
    test_framework: str = "pytest"

    def to_prompt_section(self) -> str:
        """Convert patterns to a prompt-friendly string."""
        lines = []

        if self.import_style:
            lines.append(f"- Import style: {self.import_style}")

        if self.base_classes:
            lines.append(f"- Base classes used: {', '.join(self.base_classes[:5])}")

        if self.decorator_patterns:
            lines.append(f"- Common decorators: {', '.join(self.decorator_patterns[:5])}")

        if self.naming_conventions:
            for key, val in list(self.naming_conventions.items())[:5]:
                lines.append(f"- {key}: {val}")

        if self.common_imports:
            lines.append(f"- Common imports: {', '.join(self.common_imports[:5])}")

        if self.docstring_style:
            lines.append(f"- Docstring style: {self.docstring_style}")

        if self.test_framework:
            lines.append(f"- Test framework: {self.test_framework}")

        return "\n".join(lines) if lines else "No specific patterns detected."


class PatternDetector:
    """Scans existing code to detect project conventions."""

    def __init__(self, project_root: Path):
        self.project_root = project_root
        self._cache: Optional[ProjectPatterns] = None

    def detect(self) -> ProjectPatterns:
        """Detect patterns from existing project code. Results are cached."""
        if self._cache is not None:
            return self._cache

        patterns = ProjectPatterns()

        # Scan Python files
        py_files = self._find_source_files("*.py", limit=30)
        if py_files:
            self._detect_python_patterns(py_files, patterns)

        # Scan TypeScript files
        ts_files = self._find_source_files("*.ts", limit=20)
        if ts_files:
            self._detect_typescript_patterns(ts_files, patterns)

        # Detect test framework
        self._detect_test_framework(patterns)

        # Detect file structure patterns
        self._detect_file_structure(patterns)

        self._cache = patterns
        logger.info(f"Detected {len(patterns.base_classes)} base classes, "
                     f"{len(patterns.decorator_patterns)} decorator patterns")
        return patterns

    def _find_source_files(self, glob_pattern: str, limit: int = 30) -> list[Path]:
        """Find source files, excluding common non-source directories."""
        exclude_dirs = {'.git', 'node_modules', '__pycache__', '.venv', 'venv',
                        'dist', 'build', '.tox', '.eggs', 'migrations'}
        files = []
        for f in self.project_root.rglob(glob_pattern):
            if any(d in f.parts for d in exclude_dirs):
                continue
            files.append(f)
            if len(files) >= limit:
                break
        return files

    def _detect_python_patterns(self, files: list[Path], patterns: ProjectPatterns) -> None:
        """Detect Python-specific patterns."""
        relative_imports = 0
        absolute_imports = 0
        base_classes: dict[str, int] = {}
        decorators: dict[str, int] = {}
        common_imports: dict[str, int] = {}

        for file_path in files:
            try:
                content = file_path.read_text(errors='ignore')
            except Exception:
                continue

            # Import style
            for _match in re.finditer(r'^from\s+\.', content, re.MULTILINE):
                relative_imports += 1
            for _match in re.finditer(r'^from\s+[a-zA-Z]', content, re.MULTILINE):
                absolute_imports += 1

            # Base classes
            for match in re.finditer(r'class\s+\w+\(([^)]+)\)', content):
                bases = match.group(1).split(',')
                for base in bases:
                    base = base.strip().split('.')[-1]
                    if base and base not in ('object', 'Exception', 'ABC'):
                        base_classes[base] = base_classes.get(base, 0) + 1

            # Decorators
            for match in re.finditer(r'^@(\w+(?:\.\w+)*)', content, re.MULTILINE):
                dec = match.group(1)
                decorators[dec] = decorators.get(dec, 0) + 1

            # Common imports
            for match in re.finditer(r'^(?:from\s+\S+\s+)?import\s+(.+)$', content, re.MULTILINE):
                imp = match.group(1).split(',')[0].strip().split(' as ')[0]
                common_imports[imp] = common_imports.get(imp, 0) + 1

            # Docstring style detection
            if '    Args:' in content or 'Args:' in content:
                patterns.docstring_style = "google"
            elif '    Parameters' in content and '    ----------' in content:
                patterns.docstring_style = "numpy"
            elif ':param ' in content:
                patterns.docstring_style = "sphinx"

        # Set import style
        patterns.import_style = "relative" if relative_imports > absolute_imports else "absolute"

        # Top base classes (used 2+ times)
        patterns.base_classes = [
            name for name, count in sorted(base_classes.items(), key=lambda x: -x[1])
            if count >= 2
        ][:10]

        # Top decorators (used 2+ times)
        patterns.decorator_patterns = [
            f"@{name}" for name, count in sorted(decorators.items(), key=lambda x: -x[1])
            if count >= 2
        ][:10]

        # Top imports (used 3+ times)
        patterns.common_imports = [
            name for name, count in sorted(common_imports.items(), key=lambda x: -x[1])
            if count >= 3
        ][:10]

    def _detect_typescript_patterns(self, files: list[Path], patterns: ProjectPatterns) -> None:
        """Detect TypeScript-specific patterns."""
        for file_path in files:
            try:
                content = file_path.read_text(errors='ignore')
            except Exception:
                continue

            # Detect Angular patterns
            if '@Component' in content or '@Injectable' in content:
                patterns.naming_conventions['framework'] = 'Angular'
            elif 'React' in content or 'useState' in content:
                patterns.naming_conventions['framework'] = 'React'

            # Detect module patterns
            if 'export class' in content:
                patterns.naming_conventions['ts_export'] = 'named exports'
            elif 'export default' in content:
                patterns.naming_conventions['ts_export'] = 'default exports'

    def _detect_test_framework(self, patterns: ProjectPatterns) -> None:
        """Detect which test framework is used."""
        # Python
        if (self.project_root / 'pytest.ini').exists() or \
           (self.project_root / 'pyproject.toml').exists() or (self.project_root / 'setup.cfg').exists():
            patterns.test_framework = "pytest"

        # JS/TS
        if (self.project_root / 'karma.conf.js').exists():
            patterns.test_framework = "jasmine/karma"
        elif (self.project_root / 'jest.config.js').exists() or \
             (self.project_root / 'jest.config.ts').exists():
            patterns.test_framework = "jest"

    def _detect_file_structure(self, patterns: ProjectPatterns) -> None:
        """Detect how the project organizes files."""
        src_dir = self.project_root / 'src'
        if src_dir.exists():
            patterns.file_structure['source'] = 'src/'

        for common_dir in ['tests', 'test', 'spec']:
            if (self.project_root / common_dir).exists():
                patterns.file_structure['tests'] = f'{common_dir}/'
                break

        # Django patterns
        if (self.project_root / 'manage.py').exists():
            patterns.file_structure['framework'] = 'Django'
            patterns.naming_conventions['models'] = 'models.py or models/ package'
            patterns.naming_conventions['views'] = 'views.py or views/ package'

        # Angular patterns
        angular_json = self.project_root / 'angular.json'
        if angular_json.exists():
            patterns.file_structure['framework'] = 'Angular'
            patterns.naming_conventions['components'] = '*.component.ts'
            patterns.naming_conventions['services'] = '*.service.ts'
