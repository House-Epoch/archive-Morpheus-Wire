from __future__ import annotations

import asyncio
import shutil
import subprocess
from pathlib import Path

import pytest

from pipeline.media import video_review as vr

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg not installed")


@pytest.fixture()
def clip(tmp_path: Path) -> tuple[Path, str]:
    root = tmp_path / "proj"
    (root / "media" / "video").mkdir(parents=True)
    out = root / "media" / "video" / "block_01.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=duration=3:size=320x180:rate=10",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=3", "-shortest", str(out),
    ], check=True, timeout=60)
    return root, "media/video/block_01.mp4"


@needs_ffmpeg
def test_inspect_extracts_timestamped_stills(clip: tuple[Path, str]) -> None:
    root, rel = clip
    result = vr.inspect_video_for_edit(root, rel, "make the jacket red", interval_sec=1.0)
    assert result["duration"] == pytest.approx(3.0, abs=0.2)
    assert [f["t"] for f in result["frames"]] == [0.0, 1.0, 2.0]
    assert all((root / f["path"]).is_file() for f in result["frames"])
    assert "morpheus_surgical_video_edit" in result["next"]


@needs_ffmpeg
def test_inspect_caps_frame_count(clip: tuple[Path, str]) -> None:
    root, rel = clip
    result = vr.inspect_video_for_edit(root, rel, interval_sec=0.25, max_frames=4)
    assert len(result["frames"]) <= 4


def test_inspect_refuses_paths_outside_the_project(tmp_path: Path) -> None:
    (tmp_path / "proj").mkdir()
    with pytest.raises(vr.VideoReviewError):
        vr.inspect_video_for_edit(tmp_path / "proj", "../secret.mp4")


def test_match_lines_flags_dropped_and_garbled_lines() -> None:
    transcript = "The signal is live. Step away from the cancel. Run!"
    report = vr.match_lines(["The signal is live.", "Step away from the console.", "We only have three minutes."], transcript)
    found = {r["line"]: r["found"] for r in report["lines"]}
    assert found["The signal is live."] is True
    assert found["We only have three minutes."] is False
    assert report["ok"] is False and "We only have three minutes." in report["missing"]


@needs_ffmpeg
def test_review_dialogue_uses_the_transcriber(clip: tuple[Path, str]) -> None:
    root, rel = clip
    seen: list[Path] = []

    def fake(wav: Path) -> str:
        seen.append(wav)
        assert wav.is_file() and wav.stat().st_size > 0
        return "the signal is live"

    result = vr.review_dialogue(root, rel, ["The signal is live."], transcriber=fake)
    assert result["ok"] is True and seen


def test_review_dialogue_without_whisper_says_what_to_install(monkeypatch: pytest.MonkeyPatch) -> None:
    import builtins

    real_import = builtins.__import__

    def no_whisper(name, *args, **kwargs):
        if name in {"faster_whisper", "whisper"}:
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_whisper)
    with pytest.raises(vr.VideoReviewError, match="faster-whisper"):
        vr._default_transcriber()


def test_mcp_never_invents_a_project(monkeypatch: pytest.MonkeyPatch) -> None:
    from mcp.morpheus_mcp_server import MorpheusMCPServer

    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("NEXT_PUBLIC_SUPABASE_URL", raising=False)
    server = MorpheusMCPServer(supabase_url="", supabase_key="")
    server.supabase_url = None
    context = asyncio.run(server._tool_get_project_context({"project_id": "nope"}))
    assert "error" in context and "Long Way Home" not in str(context)
    dispatched = asyncio.run(server._tool_dispatch_pipeline_stage({"project_id": "nope", "stage": "video_generation"}))
    assert dispatched["status"] == "error"


def test_chat_mcp_routes_stages_through_actions(monkeypatch: pytest.MonkeyPatch) -> None:
    from mcp.morpheus_mcp_server import MorpheusMCPServer

    monkeypatch.setenv("MORPHEUS_DIRECTOR_CHAT", "1")
    server = MorpheusMCPServer(supabase_url="", supabase_key="")
    result = asyncio.run(server._tool_dispatch_pipeline_stage({"project_id": "x", "stage": "video_generation"}))
    assert result["status"] == "use_chat_action"
    tools = {t["name"]: t for t in (d.to_mcp_schema() for d in server.handler.tools.values())}
    assert "morpheus_inspect_video_for_edit" in tools
    assert tools["morpheus_review_dialogue"]["inputSchema"]["properties"]["expected_lines"]["items"] == {"type": "string"}
