"""Read existing project-directory identity without initializing or repairing it.

This is an inspection envelope, not a persistent project or story model.
It does not establish cloud ownership, source completeness, workflow state,
or permission to execute an operation.

Supported existing formats:
- project.json: preserve its exact "id".
- project_manifest.json: preserve its exact "projectId" alias and resolve the
  known create_project scaffold convention "sw_lg_" + directory/project ID.

Only fixed identity-file paths are read. Reads are bounded, resolved paths
must remain inside the selected root, and file replacement/change during
inspection is rejected. No directories or files are created.

CLI:
    python -B -m core.project_identity -- PROJECT_DIR
    python -B -m core.project_identity --batch -- PROJECT_DIR [PROJECT_DIR ...]

A completed inspection emits JSON and exits zero, including missing/invalid
results. Callers must inspect "outcome". Argument errors exit nonzero.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import stat
from pathlib import Path
from typing import Any

from core.windows_path import path_for_io


MAX_IDENTITY_JSON_BYTES = 4 * 1024 * 1024
MAX_BATCH_PROJECTS = 8

_CLOUD_MANIFEST = "project_manifest.json"
_LOCAL_MANIFEST = "project.json"
_ONBOARDING = "source_files/onboarding_config.json"
_IDENTITY_FILES = (_CLOUD_MANIFEST, _LOCAL_MANIFEST, _ONBOARDING)
_SCAFFOLD_PREFIX = "sw_lg_"

_FileStamp = tuple[int, ...]
_FileObservation = tuple[Path, _FileStamp] | None


class _InspectionProblem(Exception):
    def __init__(
        self,
        code: str,
        *,
        file: str | None = None,
        outcome: str = "invalid",
    ) -> None:
        super().__init__(code)
        self.code = code
        self.file = file
        self.outcome = outcome


def _display_path(path: Path) -> str:
    """Keep Win32 extended-length notation at the IO boundary."""
    value = os.fspath(path)
    if os.name == "nt":
        if value.startswith("\\\\?\\UNC\\"):
            return "\\\\" + value[8:]
        if value.startswith("\\\\?\\"):
            return value[4:]
    return value


def _failure(path: str, problem: _InspectionProblem) -> dict[str, Any]:
    # Invalid filesystem strings must not leak lone surrogates into the
    # response envelope, even when directory resolution itself failed.
    try:
        path.encode("utf-8", errors="strict")
    except UnicodeError:
        path = ""
    result: dict[str, Any] = {
        "outcome": problem.outcome,
        "path": path,
        "error": problem.code,
    }
    if problem.file is not None:
        result["file"] = problem.file
    return result


def _stamp(value: os.stat_result) -> _FileStamp:
    # Access time is intentionally excluded: reading can update it.
    return (
        value.st_dev,
        value.st_ino,
        stat.S_IFMT(value.st_mode) if os.name == "nt" else value.st_mode,
        value.st_size,
        value.st_mtime_ns,
        value.st_birthtime_ns if os.name == "nt" else value.st_ctime_ns,
    )


def _descriptor_stamp(value: os.stat_result) -> _FileStamp:
    # CPython Windows stat(path) reports creation time as ctime, while fstat
    # reports metadata change time (python/cpython#157671). Compare birthtime
    # across APIs and retain the richer fstat fields during the actual read.
    return _stamp(value) + (value.st_mode, value.st_ctime_ns)


def _root_identity(value: os.stat_result) -> tuple[int, int, int]:
    # Unrelated activity under a project must not invalidate identity reads.
    return value.st_dev, value.st_ino, stat.S_IFMT(value.st_mode)


def _check_root(
    root: Path,
    expected: tuple[int, int, int],
) -> None:
    try:
        if root.resolve(strict=True) != root:
            raise _InspectionProblem("project_directory_changed")
        current = root.stat()
        if not stat.S_ISDIR(current.st_mode):
            raise _InspectionProblem("project_directory_changed")
        if _root_identity(current) != expected:
            raise _InspectionProblem("project_directory_changed")
    except _InspectionProblem:
        raise
    except (OSError, RuntimeError, ValueError) as exc:
        raise _InspectionProblem("project_directory_changed") from exc


def _file_state(
    root: Path,
    relative: str,
) -> tuple[Path, os.stat_result] | None:
    """Resolve a fixed identity path before accessing its contents.

    Resolving with strict=False also detects a dangling link that points
    outside the project. A missing optional file is different from an
    existing file whose link target is missing.
    """
    logical = root / relative
    try:
        resolved = logical.resolve(strict=False)
        if resolved == root or not resolved.is_relative_to(root):
            raise _InspectionProblem(
                "identity_file_outside_project", file=relative
            )

        try:
            current = resolved.stat()
        except FileNotFoundError:
            try:
                logical.lstat()
            except FileNotFoundError:
                return None
            raise _InspectionProblem(
                "identity_file_target_missing", file=relative
            ) from None

        if not stat.S_ISREG(current.st_mode):
            raise _InspectionProblem(
                "identity_file_not_regular", file=relative
            )
        return resolved, current
    except _InspectionProblem:
        raise
    except (OSError, RuntimeError, ValueError) as exc:
        raise _InspectionProblem(
            "identity_file_unreadable", file=relative
        ) from exc


def _check_file(
    root: Path,
    relative: str,
    expected: _FileObservation,
) -> None:
    current = _file_state(root, relative)
    if expected is None:
        if current is not None:
            raise _InspectionProblem(
                "identity_file_changed", file=relative
            )
        return

    if (
        current is None
        or current[0] != expected[0]
        or _stamp(current[1]) != expected[1]
    ):
        raise _InspectionProblem(
            "identity_file_changed", file=relative
        )


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_json_key")
        result[key] = value
    return result


def _reject_nonfinite(value: str) -> Any:
    raise ValueError("nonfinite_json_number")


def _finite_float(value: str) -> float:
    result = float(value)
    # parse_constant rejects NaN/Infinity literals but does not intercept
    # valid JSON number spellings such as 1e9999 that overflow a float.
    if not math.isfinite(result):
        raise ValueError("nonfinite_json_number")
    return result


def _require_utf8_strings(document: Any) -> None:
    """Reject lone escaped surrogates in any returned JSON string or key."""
    pending = [document]
    while pending:
        current = pending.pop()
        if isinstance(current, str):
            current.encode("utf-8", errors="strict")
        elif isinstance(current, dict):
            pending.extend(current.keys())
            pending.extend(current.values())
        elif isinstance(current, list):
            pending.extend(current)


def _read_optional_json(
    root: Path,
    relative: str,
    root_identity: tuple[int, int, int],
) -> tuple[dict[str, Any] | None, _FileObservation]:
    initial = _file_state(root, relative)
    if initial is None:
        return None, None

    resolved, before = initial
    expected = (resolved, _stamp(before))
    if before.st_size > MAX_IDENTITY_JSON_BYTES:
        raise _InspectionProblem(
            "identity_file_too_large", file=relative
        )

    flags = (
        os.O_RDONLY
        | getattr(os, "O_BINARY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
    )
    try:
        descriptor = os.open(resolved, flags)
        try:
            opened = os.fstat(descriptor)
            if (
                not stat.S_ISREG(opened.st_mode)
                or _stamp(opened) != expected[1]
            ):
                raise _InspectionProblem(
                    "identity_file_changed", file=relative
                )

            opened_stamp = _descriptor_stamp(opened)
            _check_root(root, root_identity)
            _check_file(root, relative, expected)

            # The extra byte detects growth even when the original stat
            # reported a file inside the limit.
            with os.fdopen(
                descriptor, "rb", closefd=False
            ) as handle:
                raw = handle.read(MAX_IDENTITY_JSON_BYTES + 1)

            if _descriptor_stamp(os.fstat(descriptor)) != opened_stamp:
                raise _InspectionProblem(
                    "identity_file_changed", file=relative
                )
        finally:
            os.close(descriptor)
    except _InspectionProblem:
        raise
    except OSError as exc:
        raise _InspectionProblem(
            "identity_file_unreadable", file=relative
        ) from exc

    _check_root(root, root_identity)
    _check_file(root, relative, expected)

    if len(raw) > MAX_IDENTITY_JSON_BYTES:
        raise _InspectionProblem(
            "identity_file_too_large", file=relative
        )

    try:
        # Accept an existing UTF-8 BOM without rewriting the original bytes.
        document = json.loads(
            raw.decode("utf-8-sig"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_nonfinite,
            parse_float=_finite_float,
        )
        _require_utf8_strings(document)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise _InspectionProblem(
            "identity_json_invalid", file=relative
        ) from exc

    if not isinstance(document, dict):
        raise _InspectionProblem(
            "identity_json_not_object", file=relative
        )
    return document, expected


def _identifier(value: Any, *, file: str) -> str:
    """Preserve existing single-segment IDs; do not impose an ID generation era.

    Gateway directory routing already accepts a broader set than the
    narrower artifact/checkpoint/recall services. Inspection must not
    gratuitously rename or reject dotted or leading-underscore legacy IDs.

    These values remain data. They are never joined onto a filesystem path
    here and are not proof of authorization for a cloud route.
    """
    if (
        not isinstance(value, str)
        or value.strip() in {"", ".", "..", "__PROJECT_ID__"}
        or "/" in value
        or "\\" in value
        or any(ord(char) < 32 or ord(char) == 127 for char in value)
    ):
        raise _InspectionProblem(
            "project_identifier_invalid", file=file
        )
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeError as exc:
        raise _InspectionProblem(
            "project_identifier_invalid", file=file
        ) from exc
    # strip() above only tests blanks/placeholders; the exact valid ID stays.
    return value


def _display_name(*values: Any) -> str:
    for value in values:
        if isinstance(value, str) and value.strip():
            # Do not normalize the stored display value.
            return value
    raise AssertionError("A verified project ID must be supplied as fallback.")


def inspect_project_directory(
    project_dir: str | os.PathLike[str],
) -> dict[str, Any]:
    """Inspect existing identity only; never initialize or repair a directory."""
    display = str(project_dir)
    try:
        if isinstance(project_dir, str) and not project_dir:
            raise ValueError("empty_project_directory")
        root = path_for_io(Path(project_dir), force=True).resolve(strict=False)
        display = _display_path(root)
        display.encode("utf-8", errors="strict")
    except (OSError, RuntimeError, TypeError, ValueError):
        return _failure(
            display, _InspectionProblem("project_directory_invalid")
        )

    try:
        try:
            root_stat = root.stat()
        except FileNotFoundError:
            raise _InspectionProblem(
                "project_directory_missing", outcome="missing"
            ) from None

        if not stat.S_ISDIR(root_stat.st_mode):
            raise _InspectionProblem("project_directory_not_directory")
        root_identity = _root_identity(root_stat)

        records = {
            relative: _read_optional_json(root, relative, root_identity)
            for relative in _IDENTITY_FILES
        }

        # Recheck the complete identity-file set, including missing files,
        # so a file that appeared or changed during inspection is rejected.
        _check_root(root, root_identity)
        for relative, (_, observed) in records.items():
            _check_file(root, relative, observed)

        cloud = records[_CLOUD_MANIFEST][0]
        local = records[_LOCAL_MANIFEST][0]
        onboarding = records[_ONBOARDING][0]

        if cloud is None and local is None:
            raise _InspectionProblem(
                "project_manifest_missing", outcome="missing"
            )

        local_id = (
            _identifier(local.get("id"), file=_LOCAL_MANIFEST)
            if local is not None
            else None
        )

        if cloud is not None:
            alias = _identifier(
                cloud.get("projectId"), file=_CLOUD_MANIFEST
            )
            if alias.startswith(_SCAFFOLD_PREFIX):
                # Strip precisely one proven scaffold prefix.
                project_id = _identifier(
                    alias[len(_SCAFFOLD_PREFIX):],
                    file=_CLOUD_MANIFEST,
                )
                if root.name != project_id:
                    raise _InspectionProblem(
                        "project_directory_identity_conflict",
                        file=_CLOUD_MANIFEST,
                        outcome="conflict",
                    )
                if local_id is not None and local_id != project_id:
                    raise _InspectionProblem(
                        "project_manifest_identity_conflict",
                        file=_LOCAL_MANIFEST,
                        outcome="conflict",
                    )

                manifest = cloud
                manifest_file = _CLOUD_MANIFEST
                format_name = "project_manifest"
                expected_onboarding_id = alias
                name = _display_name(
                    cloud.get("projectName"),
                    (onboarding or {}).get("projectName"),
                    project_id,
                )
            elif local is not None and local_id == alias:
                project_id = local_id
                alias = None
                manifest = local
                manifest_file = _LOCAL_MANIFEST
                format_name = "project_json"
                expected_onboarding_id = project_id
                name = _display_name(local.get("name"), cloud.get("projectName"), project_id)
            else:
                raise _InspectionProblem(
                    "project_manifest_identity_unsupported",
                    file=_CLOUD_MANIFEST,
                )
        else:
            assert local is not None and local_id is not None
            project_id = local_id
            alias = None
            manifest = local
            manifest_file = _LOCAL_MANIFEST
            format_name = "project_json"
            expected_onboarding_id = project_id
            name = _display_name(local.get("name"), project_id)

        if onboarding is not None and "projectId" in onboarding:
            onboarding_id = _identifier(
                onboarding["projectId"], file=_ONBOARDING
            )
            if onboarding_id != expected_onboarding_id:
                raise _InspectionProblem(
                    "project_onboarding_identity_conflict",
                    file=_ONBOARDING,
                    outcome="conflict",
                )

        return {
            "outcome": "ok",
            "path": display,
            "identity": {
                "projectId": project_id,
                "legacyProjectId": alias,
                "format": format_name,
            },
            "display": {"name": name},
            "manifestFile": manifest_file,
            "manifest": manifest,
            "onboarding": onboarding,
        }
    except _InspectionProblem as problem:
        return _failure(display, problem)
    except (OSError, RuntimeError, ValueError):
        return _failure(
            display, _InspectionProblem("project_directory_unreadable")
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Inspect existing Morpheus project-directory identity."
    )
    parser.add_argument(
        "--batch",
        action="store_true",
        help=f"Inspect up to {MAX_BATCH_PROJECTS} directories.",
    )
    parser.add_argument("--identity-only", action="store_true", help="Omit raw manifest and onboarding contents.")
    parser.add_argument("project_dirs", nargs="+")
    args = parser.parse_args(argv)

    if not args.batch and len(args.project_dirs) != 1:
        parser.error("Use --batch when inspecting multiple directories.")
    if len(args.project_dirs) > MAX_BATCH_PROJECTS:
        parser.error(
            f"At most {MAX_BATCH_PROJECTS} directories may be inspected per call."
        )

    items = [
        inspect_project_directory(project_dir)
        for project_dir in args.project_dirs
    ]
    if args.identity_only:
        items = [{key: value for key, value in item.items() if key not in {"manifest", "onboarding"}} for item in items]
    payload = {"items": items} if args.batch else items[0]
    print(json.dumps(payload, ensure_ascii=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
