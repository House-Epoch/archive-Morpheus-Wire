"""WP-12 Part H: paid work is durable and never discarded (Reliability Contract rule 1)."""
from __future__ import annotations

from pathlib import Path

import pytest

from observability import agent_telemetry
from pipeline.storyatom.packages import execute


def test_copy_verified_output_is_atomic_and_leaves_no_temp_files(tmp_path: Path) -> None:
    root = tmp_path / "project"
    src = tmp_path / "render.png"
    src.write_bytes(b"\x89PNG paid pixels")

    rel = execute._copy_verified_output(root, src, "frames/composed/frame_1.png", kind="frame")

    assert rel == "frames/composed/frame_1.png"
    assert (root / rel).read_bytes() == b"\x89PNG paid pixels"
    leftovers = [p for p in (root / "frames" / "composed").iterdir() if p.name != "frame_1.png"]
    assert leftovers == []


def test_copy_verified_output_refuses_an_empty_provider_file(tmp_path: Path) -> None:
    root = tmp_path / "project"
    src = tmp_path / "empty.mp4"
    src.write_bytes(b"")
    with pytest.raises(RuntimeError):
        execute._copy_verified_output(root, src, "video/clips/clip_1.mp4", kind="clip")


def test_agent_run_error_message_is_redacted() -> None:
    handle = agent_telemetry.AgentRunHandle.__new__(agent_telemetry.AgentRunHandle)
    handle.status = "running"
    handle.error_type = ""
    handle.error_message = ""
    secret = (
        "GET https://x.supabase.co/storage/v1/object/sign/a.png"
        "?token=eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJvd25lciJ9.abcdefghijklmnop "
        "failed for user owner@example.com"
    )

    handle.fail(RuntimeError(secret))

    assert handle.status == "failed"
    assert handle.error_type == "RuntimeError"
    assert "eyJhbGciOiJIUzI1NiJ9" not in handle.error_message
    assert "owner@example.com" not in handle.error_message


def test_cancellation_keeps_the_media_reservation_for_the_worker_to_settle() -> None:
    import asyncio

    # D-16: a Stop mid-render must not hand the credits back before the
    # worker's cancel settlement has billed what landed.
    assert execute._keep_reservation_on_failure(asyncio.CancelledError()) is True
    assert execute._keep_reservation_on_failure(RuntimeError("provider 500")) is False
    assert execute._keep_reservation_on_failure(KeyboardInterrupt()) is False
