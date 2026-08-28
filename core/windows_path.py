"""Small Win32 long-path helpers for project-owned runtime artifacts.

The application deliberately keeps human-readable project and Story Atom
directory names.  On Windows, a deeply nested generated artifact can therefore
cross the legacy ``MAX_PATH`` boundary even though the same directory is fully
readable through the extended-length path namespace.  Callers should keep
normal paths for display and use these helpers only at the filesystem boundary.
"""

from __future__ import annotations

import os
from pathlib import Path


def path_for_io(path: Path | str) -> Path:
    """Return ``path`` in Win32 extended-length form when it is deeply nested."""
    candidate = Path(path)
    if os.name != "nt":
        return candidate
    raw = os.fspath(candidate)
    if raw.startswith(("\\\\?\\", "\\\\.\\")):
        return candidate
    absolute = os.path.abspath(raw)
    # Leave ordinary paths untouched.  The small safety margin covers an
    # additional temporary suffix used by atomic writers.
    if len(absolute) < 240:
        return candidate
    if absolute.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + absolute.lstrip("\\"))
    return Path("\\\\?\\" + absolute)


def path_is_file(path: Path | str) -> bool:
    try:
        return path_for_io(path).is_file()
    except OSError:
        return False


def path_is_dir(path: Path | str) -> bool:
    try:
        return path_for_io(path).is_dir()
    except OSError:
        return False


def path_stat(path: Path | str) -> os.stat_result:
    return path_for_io(path).stat()


def path_read_text(path: Path | str, *, encoding: str = "utf-8") -> str:
    return path_for_io(path).read_text(encoding=encoding)


__all__ = [
    "path_for_io",
    "path_is_dir",
    "path_is_file",
    "path_read_text",
    "path_stat",
]
