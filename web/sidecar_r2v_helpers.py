"""R2V helper adapters for sidecar routes."""
from __future__ import annotations

from pathlib import Path
from typing import Any


def downsample_many_for_r2v(sources: list[Path], output_dir: Path, *, letterbox: bool) -> list[Any]:
    from media.downsample import downsample_many

    return downsample_many(sources, output_dir, letterbox=letterbox)
