"""Onboarding config normalization and validation.

This module defines the canonical project intake contract used by Phase 0.
Older onboarding configs are still accepted via aliases:
- `pipeline` -> `projectType`
- `outputSize` -> `projectSize`

Source intake contract:
- At least one real source file must exist in `source_files/`, or
- `sourceFiles` must explicitly list the uploaded documents to ingest.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


VALID_PROJECT_TYPES = {"story_upload", "pitch_idea", "music_video"}
VALID_PROJECT_SIZES = {"auto", "short", "small", "medium", "full", "feature"}
VALID_STICKINESS = {1, 2, 3, 4, 5}


@dataclass
class OnboardingValidationResult:
    raw: dict[str, Any]
    normalized: dict[str, Any]
    errors: list[str]
    warnings: list[str]
    discovered_source_files: list[str]


def load_and_validate_onboarding(config_path: str | Path) -> OnboardingValidationResult:
    """Load onboarding config and return normalized fields plus validation results."""
    path = Path(config_path)
    source_dir = path.parent

    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return OnboardingValidationResult(
            raw={},
            normalized={},
            errors=["onboarding_config.json must contain a JSON object"],
            warnings=[],
            discovered_source_files=_discover_source_files(source_dir),
        )

    discovered_source_files = _discover_source_files(source_dir)
    normalized = _normalize_onboarding(raw, discovered_source_files)
    errors: list[str] = []
    warnings: list[str] = []

    _require_non_empty(normalized, "projectId", errors)
    _require_non_empty(normalized, "projectName", errors)
    _require_non_empty(normalized, "projectType", errors)
    _require_non_empty(normalized, "projectSize", errors)
    _require_non_empty(normalized, "mediaType", errors)
    _require_non_empty(normalized, "sourceFiles", errors)

    project_type = normalized.get("projectType")
    if project_type and project_type not in VALID_PROJECT_TYPES:
        errors.append(
            f"projectType must be one of {sorted(VALID_PROJECT_TYPES)} (got {project_type!r})"
        )

    project_size = normalized.get("projectSize")
    if project_size and project_size not in VALID_PROJECT_SIZES:
        errors.append(
            f"projectSize must be one of {sorted(VALID_PROJECT_SIZES)} (got {project_size!r})"
        )

    stickiness = normalized.get("stickinessLevel")
    if stickiness is None:
        errors.append("stickinessLevel is required")
    elif stickiness not in VALID_STICKINESS:
        errors.append("stickinessLevel must be an integer from 1 to 5")

    source_files = normalized.get("sourceFiles") or []
    if not isinstance(source_files, list) or not all(isinstance(item, str) for item in source_files):
        errors.append("sourceFiles must be an array of filenames under source_files/")
        source_files = []

    missing = [name for name in source_files if name not in discovered_source_files]
    if missing:
        errors.append(
            "sourceFiles lists files that do not exist in source_files/: "
            + ", ".join(sorted(missing))
        )

    if not source_files and not discovered_source_files:
        errors.append(
            "No source material found. Add uploaded documents to source_files/ and list them in sourceFiles."
        )

    primary_source = normalized.get("primarySourceFile")
    if primary_source and primary_source not in discovered_source_files:
        errors.append(
            f"primarySourceFile {primary_source!r} does not exist in source_files/"
        )

    if "projectType" not in raw and "pipeline" in raw:
        warnings.append("Using legacy onboarding field `pipeline`; prefer `projectType`.")
    if "projectSize" not in raw and "outputSize" in raw:
        warnings.append("Using legacy onboarding field `outputSize`; prefer `projectSize`.")
    if "sourceFiles" not in raw and discovered_source_files:
        warnings.append(
            "sourceFiles is missing; Phase 0 inferred uploaded documents from source_files/."
        )
    if primary_source and source_files and primary_source not in source_files:
        warnings.append(
            "primarySourceFile is not listed in sourceFiles; the normalized config now includes it."
        )

    return OnboardingValidationResult(
        raw=raw,
        normalized=normalized,
        errors=errors,
        warnings=warnings,
        discovered_source_files=discovered_source_files,
    )


def _normalize_onboarding(raw: dict[str, Any], discovered_source_files: list[str]) -> dict[str, Any]:
    project_type = _first_present(raw, "projectType", "pipeline")
    project_size = _first_present(raw, "projectSize", "outputSize")
    source_files = raw.get("sourceFiles")
    if not source_files:
        source_files = list(discovered_source_files)
    elif isinstance(source_files, list):
        source_files = [item for item in source_files if isinstance(item, str) and item.strip()]

    primary_source = _first_present(raw, "primarySourceFile", "primarySource")
    if not primary_source and source_files:
        primary_source = source_files[0]
    if primary_source and primary_source not in source_files:
        source_files = [primary_source, *source_files]

    stickiness = raw.get("stickinessLevel")
    if isinstance(stickiness, str) and stickiness.isdigit():
        stickiness = int(stickiness)

    normalized = dict(raw)
    normalized["projectType"] = project_type
    normalized["pipeline"] = project_type
    normalized["projectSize"] = project_size
    normalized["outputSize"] = project_size
    normalized["stickinessLevel"] = stickiness
    normalized["sourceFiles"] = source_files
    normalized["primarySourceFile"] = primary_source
    return normalized


def _discover_source_files(source_dir: Path) -> list[str]:
    files: list[str] = []
    if not source_dir.exists():
        return files
    for item in sorted(source_dir.iterdir()):
        if not item.is_file():
            continue
        if item.name == "onboarding_config.json":
            continue
        files.append(item.name)
    return files


def _first_present(raw: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = raw.get(key)
        if value not in (None, "", []):
            return value
    return None


def _require_non_empty(config: dict[str, Any], key: str, errors: list[str]) -> None:
    value = config.get(key)
    if value in (None, "", []):
        errors.append(f"{key} is required")
