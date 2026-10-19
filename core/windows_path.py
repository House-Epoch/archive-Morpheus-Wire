"""Small Win32 long-path helpers for project-owned runtime artifacts.

The application deliberately keeps human-readable project and Story Atom
directory names.  On Windows, a deeply nested generated artifact can therefore
cross the legacy ``MAX_PATH`` boundary even though the same directory is fully
readable through the extended-length path namespace.  Callers should keep
normal paths for display and use these helpers only at the filesystem boundary.
"""

from __future__ import annotations

import os
import stat
import tempfile
import time
from pathlib import Path


def path_for_io(path: Path | str, *, force: bool = False) -> Path:
    """Return ``path`` in Win32 extended-length form when it is deeply nested.

    ``force`` is for directory roots whose own spelling is still short enough,
    but whose generated descendants are not.  Applying the namespace at the
    root ensures every later ``/ child`` operation remains long-path-safe.
    """
    candidate = Path(path)
    if os.name != "nt":
        return candidate
    raw = os.fspath(candidate)
    if raw.startswith(("\\\\?\\", "\\\\.\\")):
        return candidate
    absolute = os.path.abspath(raw)
    # Leave ordinary paths untouched.  The small safety margin covers an
    # additional temporary suffix used by atomic writers.
    if not force and len(absolute) < 240:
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


def path_write_bytes_atomic(path: Path | str, payload: bytes) -> None:
    """Atomically publish bytes without repeating a long destination basename.

    Media outputs commonly have descriptive names.  Building a temporary name
    from that basename (``.{name}.{pid}.tmp``) can cross legacy ``MAX_PATH``
    even when the final path itself is valid.  Use a compact sibling and the
    extended-length namespace for every filesystem operation instead.
    """
    destination = Path(path)
    parent = path_for_io(destination.parent)
    parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=os.fspath(parent), prefix=".mwa.", suffix=".tmp"
    )
    temporary = Path(temporary_name)
    src_io = os.fspath(path_for_io(temporary))
    dst_io = os.fspath(path_for_io(destination))
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        attempts = 10 if os.name == "nt" else 1
        for attempt in range(attempts):
            try:
                if os.name == "nt" and os.path.exists(dst_io):
                    try:
                        os.chmod(dst_io, stat.S_IWRITE | stat.S_IREAD)
                    except OSError:
                        pass
                os.replace(src_io, dst_io)
                break
            except PermissionError:
                if attempt + 1 >= attempts:
                    raise
                time.sleep(0.04 * (attempt + 1))
    finally:
        try:
            path_for_io(temporary).unlink(missing_ok=True)
        except OSError:
            pass


__all__ = [
    "path_for_io",
    "path_is_dir",
    "path_is_file",
    "path_read_text",
    "path_stat",
    "path_write_bytes_atomic",
]
