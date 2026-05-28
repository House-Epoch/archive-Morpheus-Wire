"""Thin wrapper around ffmpeg/ffprobe for media processing and introspection."""
from __future__ import annotations

import logging
import subprocess
from typing import Any

LOGGER = logging.getLogger("morpheuswire-media")

# Kwargs that callers pass for logging / dry-run semantics but which are NOT
# valid ``subprocess.run`` parameters. We consume them locally and refuse to
# forward them to ``subprocess.run`` (which would raise ``TypeError`` — see
# Devin Review BUG_0001 on PR #19).
_LOCAL_KWARGS = ("step_label", "dry_run")


def _split_local_kwargs(kwargs: dict[str, Any]) -> tuple[str, bool, dict[str, Any]]:
    step_label = str(kwargs.pop("step_label", "") or "")
    dry_run = bool(kwargs.pop("dry_run", False))
    return step_label, dry_run, kwargs


def _dry_run_result(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")


def _log_step(tool: str, step_label: str, cmd: list[str]) -> None:
    if not step_label:
        return
    LOGGER.info("%s step=%s cmd=%s", tool, step_label, " ".join(cmd))


def run_ffprobe(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess:
    """Run ffprobe with the given arguments.

    Accepts ``step_label`` (string, logged at INFO) and ``dry_run`` (bool;
    short-circuits to a zero-status :class:`~subprocess.CompletedProcess`) in
    addition to any valid :func:`subprocess.run` keyword arguments.
    """
    step_label, dry_run, kwargs = _split_local_kwargs(kwargs)
    cmd = ["ffprobe", *args]
    if dry_run:
        LOGGER.info("[DRY-RUN] ffprobe step=%s cmd=%s", step_label or "<unlabeled>", " ".join(cmd))
        return _dry_run_result(cmd)
    _log_step("ffprobe", step_label, cmd)
    kwargs.setdefault("capture_output", True)
    kwargs.setdefault("text", True)
    return subprocess.run(cmd, **kwargs)


def run_ffmpeg(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess:
    """Run ffmpeg with the given arguments.

    Accepts ``step_label`` (string, logged at INFO) and ``dry_run`` (bool;
    short-circuits to a zero-status :class:`~subprocess.CompletedProcess`) in
    addition to any valid :func:`subprocess.run` keyword arguments.
    """
    step_label, dry_run, kwargs = _split_local_kwargs(kwargs)
    cmd = ["ffmpeg", *args]
    if dry_run:
        LOGGER.info("[DRY-RUN] ffmpeg step=%s cmd=%s", step_label or "<unlabeled>", " ".join(cmd))
        return _dry_run_result(cmd)
    _log_step("ffmpeg", step_label, cmd)
    kwargs.setdefault("capture_output", True)
    kwargs.setdefault("text", True)
    return subprocess.run(cmd, **kwargs)
