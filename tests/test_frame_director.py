from __future__ import annotations

from pathlib import Path

from PIL import Image

from pipeline.frame_continuity import apply_frame_continuity_ladder
from pipeline.frame_director import FrameDirectorContext, direct_frame_sync


def _write_frame(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (256, 144), (40, 50, 60))
    pixels = image.load()
    for x in range(0, 256, 4):
        for y in range(0, 144, 4):
            pixels[x, y] = ((x * 7) % 255, (y * 11) % 255, (x + y) % 255)
    image.save(path, format="PNG")


class _StubClient:
    def __init__(self, payload):
        self.payload = payload
        self.calls: list[dict] = []

    async def generate_json_with_images(self, **kwargs):
        self.calls.append(kwargs)
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


def test_direct_frame_sync_returns_grounded_direction(tmp_path: Path) -> None:
    prior = tmp_path / "frames" / "composed" / "f_001_gen.png"
    _write_frame(prior)
    stub = _StubClient(
        {
            "camera": "low-angle close-up from floor level, looking up at Lin",
            "changes": ["change Lin's pose from standing to kneeling over the orchid"],
            "keep": ["Lin's grey work clothes", "dusk lamp light"],
        }
    )

    direction = direct_frame_sync(
        prior_image=prior,
        expected_summary="Lin prunes orchid petals in the corridor.",
        context=FrameDirectorContext(xai_client=stub),
    )

    assert direction is not None
    assert direction.camera.startswith("low-angle")
    assert direction.changes and direction.keep
    # The prior image is always Image 1 in the vision call.
    assert stub.calls[0]["image_paths"][0] == str(prior)


def test_direct_frame_sync_attaches_location_ref_on_change(tmp_path: Path) -> None:
    prior = tmp_path / "f_001_gen.png"
    loc = tmp_path / "loc_corridor_east.png"
    _write_frame(prior)
    _write_frame(loc)
    stub = _StubClient({"camera": "wide", "changes": ["x"], "keep": []})

    direct_frame_sync(
        prior_image=prior,
        expected_summary="packet",
        location_changed=True,
        location_ref=loc,
        context=FrameDirectorContext(xai_client=stub),
    )

    assert stub.calls[0]["image_paths"] == [str(prior), str(loc)]
    assert "LOCATION CHANGED" in stub.calls[0]["prompt"]


def test_direct_frame_sync_fails_open(tmp_path: Path) -> None:
    prior = tmp_path / "f_001_gen.png"
    _write_frame(prior)

    assert (
        direct_frame_sync(
            prior_image=prior,
            expected_summary="packet",
            context=FrameDirectorContext(xai_client=_StubClient(RuntimeError("api down"))),
        )
        is None
    )
    # Missing prior image -> None without calling the client.
    missing_stub = _StubClient({})
    assert (
        direct_frame_sync(
            prior_image=tmp_path / "missing.png",
            expected_summary="packet",
            context=FrameDirectorContext(xai_client=missing_stub),
        )
        is None
    )
    assert missing_stub.calls == []


def test_ladder_edit_renders_director_change_and_keep_lines() -> None:
    updated = apply_frame_continuity_ladder(
        {"prompt": "packet", "reference_images": []},
        prior_frames=[("f_004", "frames/composed/f_004_gen.png")],
        append=True,
        camera_text="over-the-shoulder medium shot from behind Mei",
        change_lines=["change Lin to look up toward the balcony", "- move the kettle onto the counter"],
        keep_lines=["Mei's pale green robe", "red lanterns"],
    )
    prompt = updated["prompt"]
    assert "- change camera angle to: over-the-shoulder medium shot from behind Mei" in prompt
    assert "- change Lin to look up toward the balcony" in prompt
    assert "- move the kettle onto the counter" in prompt
    assert "KEEP: Mei's pale green robe; red lanterns" in prompt
