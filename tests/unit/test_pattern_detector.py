"""Unit tests for pattern detection of project coding conventions."""


import pytest

from code_partner.core.pattern_detector import PatternDetector, ProjectPatterns


class TestProjectPatterns:
    """Tests for ProjectPatterns dataclass."""

    def test_to_prompt_section_defaults(self):
        """Test to_prompt_section with default values."""
        patterns = ProjectPatterns()
        result = patterns.to_prompt_section()

        assert "Import style: absolute" in result
        assert "Docstring style: google" in result
        assert "Test framework: pytest" in result

    def test_to_prompt_section_with_base_classes(self):
        """Test to_prompt_section includes base classes."""
        patterns = ProjectPatterns(base_classes=["BaseModel", "APIView"])
        result = patterns.to_prompt_section()

        assert "Base classes used: BaseModel, APIView" in result

    def test_to_prompt_section_with_decorators(self):
        """Test to_prompt_section includes decorator patterns."""
        patterns = ProjectPatterns(decorator_patterns=["@property", "@staticmethod"])
        result = patterns.to_prompt_section()

        assert "Common decorators: @property, @staticmethod" in result

    def test_to_prompt_section_with_naming_conventions(self):
        """Test to_prompt_section includes naming conventions."""
        patterns = ProjectPatterns(naming_conventions={"framework": "Django"})
        result = patterns.to_prompt_section()

        assert "framework: Django" in result

    def test_to_prompt_section_with_common_imports(self):
        """Test to_prompt_section includes common imports."""
        patterns = ProjectPatterns(common_imports=["logging", "os"])
        result = patterns.to_prompt_section()

        assert "Common imports: logging, os" in result

    def test_to_prompt_section_truncates_long_lists(self):
        """Test to_prompt_section caps base classes at 5."""
        patterns = ProjectPatterns(
            base_classes=["A", "B", "C", "D", "E", "F", "G"]
        )
        result = patterns.to_prompt_section()

        # Only first 5 should appear
        assert "A, B, C, D, E" in result
        assert "F" not in result

    def test_to_prompt_section_empty(self):
        """Test to_prompt_section with all empty values."""
        patterns = ProjectPatterns(
            import_style="",
            base_classes=[],
            decorator_patterns=[],
            naming_conventions={},
            common_imports=[],
            docstring_style="",
            test_framework="",
        )
        result = patterns.to_prompt_section()

        assert result == "No specific patterns detected."


class TestPatternDetector:
    """Tests for PatternDetector."""

    @pytest.fixture
    def project_root(self, tmp_path):
        """Create a minimal project directory."""
        return tmp_path

    @pytest.fixture
    def detector(self, project_root):
        """Create a PatternDetector instance."""
        return PatternDetector(project_root)

    def test_detect_returns_project_patterns(self, detector):
        """Test detect() returns a ProjectPatterns instance."""
        result = detector.detect()

        assert isinstance(result, ProjectPatterns)

    def test_detect_caches_results(self, detector):
        """Test detect() returns the same cached object on second call."""
        first = detector.detect()
        second = detector.detect()

        assert first is second

    def test_detect_cache_is_same_object(self, detector):
        """Test detect() cache is the exact same object reference."""
        result = detector.detect()

        assert detector._cache is result


class TestFindSourceFiles:
    """Tests for _find_source_files() method."""

    @pytest.fixture
    def project_root(self, tmp_path):
        """Create project with various directories."""
        # Source files
        src_dir = tmp_path / "src"
        src_dir.mkdir()
        (src_dir / "app.py").write_text("import os")
        (src_dir / "utils.py").write_text("import sys")

        # Excluded directories
        git_dir = tmp_path / ".git"
        git_dir.mkdir()
        (git_dir / "config.py").write_text("git internal")

        node_modules = tmp_path / "node_modules"
        node_modules.mkdir()
        (node_modules / "index.py").write_text("node module")

        pycache = tmp_path / "__pycache__"
        pycache.mkdir()
        (pycache / "cached.py").write_text("cached bytecode")

        venv_dir = tmp_path / ".venv"
        venv_dir.mkdir()
        (venv_dir / "activate.py").write_text("venv")

        return tmp_path

    @pytest.fixture
    def detector(self, project_root):
        """Create a PatternDetector."""
        return PatternDetector(project_root)

    def test_finds_source_files(self, detector):
        """Test that source files in src/ are found."""
        files = detector._find_source_files("*.py")

        file_names = [f.name for f in files]
        assert "app.py" in file_names
        assert "utils.py" in file_names

    def test_excludes_git_directory(self, detector):
        """Test that .git directory is excluded."""
        files = detector._find_source_files("*.py")

        file_parts = [part for f in files for part in f.parts]
        assert ".git" not in file_parts

    def test_excludes_node_modules(self, detector):
        """Test that node_modules directory is excluded."""
        files = detector._find_source_files("*.py")

        file_parts = [part for f in files for part in f.parts]
        assert "node_modules" not in file_parts

    def test_excludes_pycache(self, detector):
        """Test that __pycache__ directory is excluded."""
        files = detector._find_source_files("*.py")

        file_parts = [part for f in files for part in f.parts]
        assert "__pycache__" not in file_parts

    def test_excludes_venv(self, detector):
        """Test that .venv directory is excluded."""
        files = detector._find_source_files("*.py")

        file_parts = [part for f in files for part in f.parts]
        assert ".venv" not in file_parts

    def test_respects_limit(self, tmp_path):
        """Test that limit parameter caps the number of files returned."""
        src_dir = tmp_path / "src"
        src_dir.mkdir()
        for i in range(10):
            (src_dir / f"file_{i}.py").write_text(f"# file {i}")

        detector = PatternDetector(tmp_path)
        files = detector._find_source_files("*.py", limit=3)

        assert len(files) == 3


class TestDetectPythonPatterns:
    """Tests for _detect_python_patterns() method."""

    @pytest.fixture
    def project_root(self, tmp_path):
        """Create project root."""
        return tmp_path

    @pytest.fixture
    def detector(self, project_root):
        """Create detector instance."""
        return PatternDetector(project_root)

    def test_detects_relative_import_style(self, project_root, detector):
        """Test detection of relative import style when relative > absolute."""
        src = project_root / "src"
        src.mkdir()

        (src / "a.py").write_text(
            "from .models import User\n"
            "from .utils import helper\n"
            "from .views import index\n"
        )
        (src / "b.py").write_text(
            "from .serializers import UserSerializer\n"
            "from os import path\n"
        )

        files = [src / "a.py", src / "b.py"]
        patterns = ProjectPatterns()
        detector._detect_python_patterns(files, patterns)

        assert patterns.import_style == "relative"

    def test_detects_absolute_import_style(self, project_root, detector):
        """Test detection of absolute import style when absolute > relative."""
        src = project_root / "src"
        src.mkdir()

        (src / "a.py").write_text(
            "from myapp.models import User\n"
            "from myapp.utils import helper\n"
            "from myapp.views import index\n"
        )
        (src / "b.py").write_text(
            "from django.db import models\n"
            "from .local import thing\n"
        )

        files = [src / "a.py", src / "b.py"]
        patterns = ProjectPatterns()
        detector._detect_python_patterns(files, patterns)

        assert patterns.import_style == "absolute"

    def test_detects_base_classes_used_twice_or_more(self, project_root, detector):
        """Test that base classes used 2+ times are detected."""
        src = project_root / "src"
        src.mkdir()

        (src / "a.py").write_text(
            "class UserView(APIView):\n"
            "    pass\n\n"
            "class ItemView(APIView):\n"
            "    pass\n\n"
            "class OneOff(UniqueBase):\n"
            "    pass\n"
        )

        files = [src / "a.py"]
        patterns = ProjectPatterns()
        detector._detect_python_patterns(files, patterns)

        assert "APIView" in patterns.base_classes
        assert "UniqueBase" not in patterns.base_classes

    def test_detects_decorator_patterns_used_twice_or_more(self, project_root, detector):
        """Test that decorators used 2+ times are detected."""
        src = project_root / "src"
        src.mkdir()

        (src / "a.py").write_text(
            "@property\n"
            "def name(self): pass\n\n"
            "@property\n"
            "def age(self): pass\n\n"
            "@rare_decorator\n"
            "def unique(self): pass\n"
        )

        files = [src / "a.py"]
        patterns = ProjectPatterns()
        detector._detect_python_patterns(files, patterns)

        assert "@property" in patterns.decorator_patterns
        assert "@rare_decorator" not in patterns.decorator_patterns

    def test_excludes_builtin_base_classes(self, project_root, detector):
        """Test that object, Exception, ABC are excluded from base classes."""
        src = project_root / "src"
        src.mkdir()

        (src / "a.py").write_text(
            "class MyError(Exception):\n    pass\n\n"
            "class Other(Exception):\n    pass\n\n"
            "class Base(ABC):\n    pass\n\n"
            "class Base2(ABC):\n    pass\n"
        )

        files = [src / "a.py"]
        patterns = ProjectPatterns()
        detector._detect_python_patterns(files, patterns)

        assert "Exception" not in patterns.base_classes
        assert "ABC" not in patterns.base_classes

    def test_detects_google_docstring_style(self, project_root, detector):
        """Test detection of Google-style docstrings."""
        src = project_root / "src"
        src.mkdir()

        (src / "a.py").write_text(
            '"""Module.\n\n    Args:\n        x: value\n    """\n'
        )

        files = [src / "a.py"]
        patterns = ProjectPatterns()
        detector._detect_python_patterns(files, patterns)

        assert patterns.docstring_style == "google"

    def test_detects_numpy_docstring_style(self, project_root, detector):
        """Test detection of NumPy-style docstrings."""
        src = project_root / "src"
        src.mkdir()

        (src / "a.py").write_text(
            '"""Module.\n\n    Parameters\n    ----------\n    x : int\n    """\n'
        )

        files = [src / "a.py"]
        patterns = ProjectPatterns()
        detector._detect_python_patterns(files, patterns)

        assert patterns.docstring_style == "numpy"

    def test_detects_sphinx_docstring_style(self, project_root, detector):
        """Test detection of Sphinx-style docstrings."""
        src = project_root / "src"
        src.mkdir()

        (src / "a.py").write_text(
            '"""Module.\n\n:param x: value\n:param y: other\n"""\n'
        )

        files = [src / "a.py"]
        patterns = ProjectPatterns()
        detector._detect_python_patterns(files, patterns)

        assert patterns.docstring_style == "sphinx"


class TestDetectTestFramework:
    """Tests for _detect_test_framework() method."""

    def test_detects_pytest_from_pytest_ini(self, tmp_path):
        """Test detection of pytest from pytest.ini file."""
        (tmp_path / "pytest.ini").write_text("[pytest]\n")

        detector = PatternDetector(tmp_path)
        patterns = ProjectPatterns(test_framework="")
        detector._detect_test_framework(patterns)

        assert patterns.test_framework == "pytest"

    def test_detects_pytest_from_pyproject_toml(self, tmp_path):
        """Test detection of pytest from pyproject.toml file."""
        (tmp_path / "pyproject.toml").write_text("[tool.pytest]\n")

        detector = PatternDetector(tmp_path)
        patterns = ProjectPatterns(test_framework="")
        detector._detect_test_framework(patterns)

        assert patterns.test_framework == "pytest"

    def test_detects_jest(self, tmp_path):
        """Test detection of jest from jest.config.js."""
        (tmp_path / "jest.config.js").write_text("module.exports = {};\n")

        detector = PatternDetector(tmp_path)
        patterns = ProjectPatterns(test_framework="")
        detector._detect_test_framework(patterns)

        assert patterns.test_framework == "jest"

    def test_detects_karma(self, tmp_path):
        """Test detection of jasmine/karma from karma.conf.js."""
        (tmp_path / "karma.conf.js").write_text("module.exports = {};\n")

        detector = PatternDetector(tmp_path)
        patterns = ProjectPatterns(test_framework="")
        detector._detect_test_framework(patterns)

        assert patterns.test_framework == "jasmine/karma"


class TestDetectFileStructure:
    """Tests for _detect_file_structure() method."""

    def test_detects_src_directory(self, tmp_path):
        """Test detection of src/ directory."""
        (tmp_path / "src").mkdir()

        detector = PatternDetector(tmp_path)
        patterns = ProjectPatterns()
        detector._detect_file_structure(patterns)

        assert patterns.file_structure.get("source") == "src/"

    def test_detects_tests_directory(self, tmp_path):
        """Test detection of tests/ directory."""
        (tmp_path / "tests").mkdir()

        detector = PatternDetector(tmp_path)
        patterns = ProjectPatterns()
        detector._detect_file_structure(patterns)

        assert patterns.file_structure.get("tests") == "tests/"

    def test_detects_test_directory(self, tmp_path):
        """Test detection of test/ directory (singular)."""
        (tmp_path / "test").mkdir()

        detector = PatternDetector(tmp_path)
        patterns = ProjectPatterns()
        detector._detect_file_structure(patterns)

        assert patterns.file_structure.get("tests") == "test/"

    def test_detects_django_framework(self, tmp_path):
        """Test detection of Django from manage.py."""
        (tmp_path / "manage.py").write_text("#!/usr/bin/env python\n")

        detector = PatternDetector(tmp_path)
        patterns = ProjectPatterns()
        detector._detect_file_structure(patterns)

        assert patterns.file_structure.get("framework") == "Django"
        assert "models" in patterns.naming_conventions
        assert "views" in patterns.naming_conventions

    def test_detects_angular_framework(self, tmp_path):
        """Test detection of Angular from angular.json."""
        (tmp_path / "angular.json").write_text("{}\n")

        detector = PatternDetector(tmp_path)
        patterns = ProjectPatterns()
        detector._detect_file_structure(patterns)

        assert patterns.file_structure.get("framework") == "Angular"
        assert "components" in patterns.naming_conventions
        assert "services" in patterns.naming_conventions

    def test_no_structure_detected(self, tmp_path):
        """Test when no known structure is present."""
        detector = PatternDetector(tmp_path)
        patterns = ProjectPatterns()
        detector._detect_file_structure(patterns)

        assert "source" not in patterns.file_structure
        assert "tests" not in patterns.file_structure
