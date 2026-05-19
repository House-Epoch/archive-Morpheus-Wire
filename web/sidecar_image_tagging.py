"""Image tagging helpers for sidecar routes."""
from __future__ import annotations

from pathlib import Path
from typing import Any


def tag_all_project_images(project_dir: Path) -> Any:
    from media.image_tagger import tag_all_project_images as _tag_all_project_images

    return _tag_all_project_images(project_dir)
