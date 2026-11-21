"""Small cross-platform advisory locks for shared project-state files."""

from __future__ import annotations

import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from core.windows_path import path_for_io


@contextmanager
def advisory_path_lock(
    target: Path | str,
    *,
    timeout_seconds: float = 30.0,
) -> Iterator[None]:
    """Hold an OS-released exclusive lock associated with ``target``.

    The sibling lock file is intentionally persistent and empty of project
    data. The OS releases the advisory lock if a process exits unexpectedly.
    """
    path = Path(target)
    lock_path = path.with_name(f".{path.name}.lock")
    # The lock is one basename longer than its protected target.  A fresh
    # project can therefore copy its scaffold successfully and then fail at
    # the very first production-state write on Windows once the sibling lock
    # crosses MAX_PATH.  Keep display paths normal, but use the shared
    # extended-length helper at the actual filesystem boundary.
    lock_io_path = path_for_io(lock_path)
    lock_io_path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(os.fspath(lock_io_path), os.O_RDWR | os.O_CREAT, 0o600)
    deadline = time.monotonic() + max(0.0, float(timeout_seconds))
    try:
        if os.name == "nt":
            import msvcrt

            if os.fstat(descriptor).st_size == 0:
                os.write(descriptor, b"0")
                os.fsync(descriptor)
            while True:
                try:
                    os.lseek(descriptor, 0, os.SEEK_SET)
                    msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f"Timed out locking {path}") from None
                    time.sleep(0.05)
            try:
                yield
            finally:
                os.lseek(descriptor, 0, os.SEEK_SET)
                msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            while True:
                try:
                    fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f"Timed out locking {path}") from None
                    time.sleep(0.05)
            try:
                yield
            finally:
                fcntl.flock(descriptor, fcntl.LOCK_UN)
    finally:
        os.close(descriptor)


__all__ = ["advisory_path_lock"]
