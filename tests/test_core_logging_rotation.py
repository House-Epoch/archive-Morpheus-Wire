from __future__ import annotations

import logging
from pathlib import Path

from core.logging import _ContentionTolerantRotatingFileHandler


def test_rotating_file_handler_keeps_record_when_rollover_is_contended(
    tmp_path: Path,
) -> None:
    log_path = tmp_path / "runtime.log"
    handler = _ContentionTolerantRotatingFileHandler(
        log_path,
        maxBytes=1,
        backupCount=1,
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter("%(message)s"))

    def blocked_rollover() -> None:
        if handler.stream is not None:
            handler.stream.close()
            handler.stream = None
        raise PermissionError(32, "file is in use")

    handler.doRollover = blocked_rollover  # type: ignore[method-assign]
    try:
        handler.emit(logging.LogRecord("test", logging.INFO, __file__, 1, "kept", (), None))
    finally:
        handler.close()

    assert log_path.read_text(encoding="utf-8").strip() == "kept"
