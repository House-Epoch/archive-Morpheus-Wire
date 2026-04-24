"""Thin wrapper around ffmpeg/ffprobe for media processing and introspection."""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any


def run_ffprobe(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess:
    """Run ffprobe with the given arguments.

    Falls back to ``subprocess.run(["ffprobe", *args], ...)``.
    """
    cmd = ["ffprobe", *args]
    return subprocess.run(cmd, capture_output=True, text=True, **kwargs)


def run_ffmpeg(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess:
    """Run ffmpeg with the given arguments.

    Falls back to ``subprocess.run(["ffmpeg", *args], ...)``.
    """
    cmd = ["ffmpeg", *args]
    return subprocess.run(cmd, capture_output=True, text=True, **kwargs)
