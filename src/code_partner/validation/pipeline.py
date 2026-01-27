"""Validation pipeline orchestration."""

import logging
from pathlib import Path
from typing import Optional

from ..models.result import PipelineResult, ValidationResult
from .build_validator import AngularBuildValidator, DjangoBuildValidator
from .mypy_validator import MypyValidator
from .pytest_validator import PytestValidator
from .ruff_validator import RuffValidator
from .validator_base import ValidatorBase

logger = logging.getLogger("code_partner.validation")


class ValidationPipeline:
    """Orchestrates multiple validators."""

    VALIDATOR_REGISTRY: dict[str, type[ValidatorBase]] = {
        "pytest": PytestValidator,
        "ruff": RuffValidator,
        "mypy": MypyValidator,
        "django_check": DjangoBuildValidator,
        "angular_build": AngularBuildValidator,
    }

    def __init__(
        self,
        working_dir: Path,
        validators: list[str],
        fail_fast: bool = False,
        validator_args: Optional[dict[str, list[str]]] = None,
    ):
        self.working_dir = working_dir
        self.fail_fast = fail_fast
        self._validators: list[ValidatorBase] = []

        validator_args = validator_args or {}

        for name in validators:
            if name in self.VALIDATOR_REGISTRY:
                args = validator_args.get(name, [])
                validator = self.VALIDATOR_REGISTRY[name](working_dir, args)
                if validator.is_available():
                    self._validators.append(validator)
                    logger.debug(f"Validator '{name}' loaded")
                else:
                    logger.warning(f"Validator '{name}' not available, skipping")
            else:
                logger.warning(f"Unknown validator '{name}', skipping")

    def run(self, scope_files: Optional[list[str]] = None) -> PipelineResult:
        """Run all validators and aggregate results."""
        results: list[ValidationResult] = []
        all_passed = True

        logger.info(f"Running {len(self._validators)} validators")

        for validator in self._validators:
            logger.info(f"Running validator: {validator.name}")
            result = validator.run(scope_files)
            results.append(result)

            status = "PASS" if result.passed else "FAIL"
            logger.info(
                f"  {validator.name}: {status} "
                f"({result.duration_seconds:.1f}s, {len(result.errors)} errors)"
            )

            if not result.passed:
                all_passed = False
                if self.fail_fast:
                    logger.info("Fail fast enabled, stopping validation")
                    break

        summary = self._generate_summary(results)

        return PipelineResult(
            all_passed=all_passed,
            results=results,
            summary=summary,
        )

    def _generate_summary(self, results: list[ValidationResult]) -> str:
        """Generate a human-readable summary."""
        lines = ["Validation Summary:", "=" * 40]

        total_errors = 0
        total_duration = 0.0

        for result in results:
            status = "PASS" if result.passed else "FAIL"
            lines.append(
                f"{result.validator_name}: {status} "
                f"({result.duration_seconds:.1f}s)"
            )

            if result.errors:
                total_errors += len(result.errors)
                # Show first few errors
                for error in result.errors[:5]:
                    lines.append(f"  - {error[:100]}")
                if len(result.errors) > 5:
                    lines.append(f"  ... and {len(result.errors) - 5} more errors")

            total_duration += result.duration_seconds

        lines.append("=" * 40)
        lines.append(f"Total: {total_errors} errors in {total_duration:.1f}s")

        return "\n".join(lines)

    def get_available_validators(self) -> list[str]:
        """Return names of available validators."""
        return [v.name for v in self._validators]

    @classmethod
    def register_validator(cls, name: str, validator_class: type[ValidatorBase]) -> None:
        """Register a custom validator class."""
        cls.VALIDATOR_REGISTRY[name] = validator_class
