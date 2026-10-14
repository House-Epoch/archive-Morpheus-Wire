import json
import os
import subprocess
from pathlib import Path

from pipeline.handlers.models import CastImageInput, LocationGridInput, VideoClipInput
from pipeline.media.higgsfield_cli_adapter import HiggsfieldCLIAdapter
from pipeline.local_media_state import LocalMediaLedger


def _fake_cli(tmp_path: Path, result: Path) -> tuple[HiggsfieldCLIAdapter, Path]:
    os.environ["MORPHEUSWIRE_LOCAL_MEDIA_AUTHORIZED"] = "1"
    os.environ["MORPHEUSWIRE_LOCAL_MEDIA_DURATION_LIMIT_SECONDS"] = "15"
    (tmp_path / "project.json").write_text(json.dumps({"meta": {"conversation_context": {"agreed_duration_seconds": 15}}}), encoding="utf-8")
    LocalMediaLedger(tmp_path).bind_handoff("h1")
    log = tmp_path / "args.json"
    adapter = HiggsfieldCLIAdapter()
    adapter.locate_binary = lambda: "fake-higgsfield"
    def run(_binary, args, timeout=20):
        log.write_text(json.dumps(args), encoding="utf-8")
        if args == ["version"]:
            return subprocess.CompletedProcess(args=[_binary, *args], returncode=0, stdout="higgsfield 1.1.26\n", stderr="")
        if args[:2] == ["model", "get"]:
            return subprocess.CompletedProcess(args=[_binary, *args], returncode=0,
                stdout=json.dumps({"params": [{"name": "aspect_ratio", "enum": ["1:1", "9:16", "3:4", "2:3", "16:9"]}]}), stderr="")
        if args[:2] == ["generate", "cost"]:
            return subprocess.CompletedProcess(args=[_binary, *args], returncode=0, stdout=json.dumps({"credits": 0.12}), stderr="")
        return subprocess.CompletedProcess(
            args=[_binary, *args], returncode=0,
            stdout=json.dumps([{"id": "job_123", "result_url": result.as_uri()}]),
            stderr="",
        )
    adapter._run = run
    return adapter, log


def test_cli_cast_route_builds_documented_command_and_persists_result(tmp_path):
    source = tmp_path / "provider.png"
    source.write_bytes(b"provider-image")
    adapter, log = _fake_cli(tmp_path, source)
    destination = tmp_path / "cast" / "cast_1.png"

    output = __import__("asyncio").run(adapter.generate(CastImageInput(
        cast_id="cast_1", prompt="live_clear person", media_style="live_clear",
        output_dir=tmp_path, output_path=destination,
    )))

    assert output.success is True
    assert output.image_path == destination
    assert destination.read_bytes() == b"provider-image"
    args = json.loads(log.read_text(encoding="utf-8"))
    assert args[:6] == ["generate", "create", "text2image_soul_v2", "--prompt", "live_clear person", "--aspect_ratio"]
    assert output.model_used == "text2image_soul_v2"
    assert args[6:] == ["9:16", "--quality", "2k", "--wait", "--json"]

    edited_dest = tmp_path / "cast" / "state_1.png"
    edit_output = __import__("asyncio").run(adapter.generate(CastImageInput(
        cast_id="cast_1", prompt="live_clear person in oilskin", media_style="live_clear",
        base_image=destination, output_dir=tmp_path, output_path=edited_dest,
    )))
    assert edit_output.success is True
    assert edit_output.model_used == "gpt_image_2_5"
    edit_args = json.loads(log.read_text(encoding="utf-8"))
    assert edit_args[:8] == ["generate", "create", "gpt_image_2_5", "--prompt", "live_clear person in oilskin", "--variant", "flare", "--aspect_ratio"]


def test_cli_location_route_maps_result_to_canonical_location_output(tmp_path):
    source = tmp_path / "provider.png"
    source.write_bytes(b"grid-image")
    adapter, log = _fake_cli(tmp_path, source)

    output = __import__("asyncio").run(adapter.generate(LocationGridInput(
        location_id="loc_1", prompt="a precise location", output_dir=tmp_path,
    )))

    assert output.success is True
    assert output.image_path == tmp_path / "locations" / "loc_1_grid.png"
    assert output.image_path.read_bytes() == b"grid-image"
    assert json.loads(log.read_text(encoding="utf-8"))[0:4] == [
        "generate", "create", "text2image_soul_v2", "--prompt",
    ]


def test_cli_account_and_cost_are_read_only_and_parse_credit_values(tmp_path):
    adapter = HiggsfieldCLIAdapter()
    adapter.locate_binary = lambda: "fake-higgsfield"
    calls = []
    def run(binary, args, timeout=20):
        calls.append(args)
        if args == ["version"]:
            return subprocess.CompletedProcess([binary, *args], 0, "higgsfield 1.1.26\n", "")
        payload = {"credits": 2999.88, "subscription_plan_type": "ultra"} if args[0:2] == ["account", "status"] else {"credits": 0.12}
        return subprocess.CompletedProcess([binary, *args], 0, json.dumps(payload), "")
    adapter._run = run

    assert adapter.account_status() == {"credits": 2999.88, "subscription_plan_type": "ultra"}
    assert adapter.estimate_cost(model="text2image_soul_v2", prompt="reference") == {
        "model": "text2image_soul_v2", "credits": 0.12, "approximate": False,
    }
    assert calls == [
        ["version"],
        ["account", "status", "--json"],
        ["version"],
        ["generate", "cost", "text2image_soul_v2", "--prompt", "reference", "--json"],
    ]


def test_cli_video_route_preserves_dialogue_and_persists_mp4(tmp_path):
    source = tmp_path / "provider.mp4"
    source.write_bytes(b"provider-video")
    frame = tmp_path / "frame.png"
    frame.write_bytes(b"frame")
    adapter, log = _fake_cli(tmp_path, source)
    output = __import__("asyncio").run(adapter.generate(VideoClipInput(
        frame_id="frame_1", dialogue_text='Mara: "Keep this until morning."',
        motion_prompt="A slow push-in, natural performance", frame_image_path=frame,
        output_dir=tmp_path, suggested_duration=5,
    )))
    assert output.success is True
    assert output.video_path == tmp_path / "video" / "clips" / "frame_1.mp4"
    assert output.video_path.read_bytes() == b"provider-video"
    args = json.loads(log.read_text(encoding="utf-8"))
    assert args[:4] == ["generate", "create", "seedance_2_5", "--prompt"]
    assert "Mara" in args[4]
    assert "--resolution" in args and "480p" in args
    assert "--bitrate_mode" in args and "standard" in args
    assert "--mode" in args and "omni_reference" in args


def test_cli_generation_refuses_before_spawn_without_authorization(tmp_path, monkeypatch):
    monkeypatch.delenv("MORPHEUSWIRE_LOCAL_MEDIA_AUTHORIZED", raising=False)
    monkeypatch.delenv("MORPHEUSWIRE_LOCAL_MEDIA_DURATION_LIMIT_SECONDS", raising=False)
    adapter = HiggsfieldCLIAdapter()
    calls = []
    adapter._run = lambda *args, **kwargs: calls.append(args)  # type: ignore[method-assign]
    source = tmp_path / "provider.png"; source.write_bytes(b"provider")
    destination = tmp_path / "cast" / "composites" / "cast.png"
    with __import__("pytest").raises(RuntimeError, match="authorization"):
        __import__("asyncio").run(adapter.generate(CastImageInput(
            cast_id="cast", prompt="person", media_style="live_clear", output_dir=tmp_path,
            output_path=destination,
        )))
    assert calls == []


def test_cli_video_sends_the_frame_then_every_planned_reference(tmp_path):
    source = tmp_path / "provider.mp4"
    source.write_bytes(b"provider-video")
    frame = tmp_path / "frame.png"
    frame.write_bytes(b"frame")
    plates = []
    for name in ("loc_market_grid.png", "loc_market_north_eye.png", "cast_a_ref.png"):
        plates.append(tmp_path / name)
        plates[-1].write_bytes(b"ref")
    adapter, log = _fake_cli(tmp_path, source)
    __import__("asyncio").run(adapter.generate(VideoClipInput(
        frame_id="frame_2", dialogue_text="", motion_prompt="push in", frame_image_path=frame,
        reference_images=[frame, *plates], output_dir=tmp_path, suggested_duration=5,
    )))
    args = json.loads(log.read_text(encoding="utf-8"))
    sent = [args[i + 1] for i, a in enumerate(args) if a == "--image-references"]
    assert sent == [str(frame), *map(str, plates)]


def test_frames_render_at_high_quality_and_references_at_medium():
    from pipeline.media.higgsfield_cli_adapter import quality_args
    assert quality_args("gpt_image_2_5", "frame") == ["--quality", "high"]
    assert quality_args("gpt_image_2_5", "reference") == ["--quality", "medium"]
    assert quality_args("seedance_2_5", "frame") == []


def test_every_real_life_style_leads_with_live_action():
    from pipeline.handlers.models import LIVE_ACTION_STYLES
    from pipeline.media_style import resolve_media_style_prefix
    for style in LIVE_ACTION_STYLES:
        assert resolve_media_style_prefix(None, style).startswith("live action"), style


def test_a_moodboard_can_render_from_the_agreed_brief_before_any_chronology(tmp_path: Path) -> None:
    from pipeline.local_media_state import LocalMediaStateError, style_brief_handoff

    source = tmp_path / "provider.png"
    source.write_bytes(b"style-sample")
    os.environ["MORPHEUSWIRE_LOCAL_MEDIA_AUTHORIZED"] = "1"
    (tmp_path / "project.json").write_text(json.dumps({
        "media_style": "live_clear",
        "meta": {"conversation_context": {
            "premise": "Mara closes the sea gate.",
            "look": "live action, real life, sodium dock lights",
            "agreed_duration_seconds": 30,
        }},
    }), encoding="utf-8")
    adapter = HiggsfieldCLIAdapter()
    adapter.locate_binary = lambda: "fake-higgsfield"

    def run(_binary, args, timeout=20):
        if args == ["version"]:
            return subprocess.CompletedProcess(args, 0, "higgsfield 1.1.26\n", "")
        if args[:2] == ["generate", "cost"]:
            return subprocess.CompletedProcess(args, 0, json.dumps({"credits": 0.12}), "")
        return subprocess.CompletedProcess(args, 0, json.dumps([{"id": "job", "result_url": source.as_uri()}]), "")

    adapter._run = run
    destination = tmp_path / "references" / "style" / "samples" / "sample_01.png"
    adapter.render_image(model="text2image_soul_v2", prompt="live action harbor", destination=destination, job_key="moodboard:1")
    assert destination.read_bytes() == b"style-sample"
    assert LocalMediaLedger(tmp_path).current_handoff() == style_brief_handoff(tmp_path)
    try:
        adapter.render_image(model="text2image_soul_v2", prompt="a plate", destination=tmp_path / "plate.png", job_key="cast:cast_a")
    except LocalMediaStateError as exc:
        assert "CHR-bound" in str(exc)
    else:
        raise AssertionError("A story plate rendered without a chronology handoff.")


def test_every_style_carries_its_power_words():
    from pipeline.media_style import MEDIA_STYLE_PREFIX
    power = {"live_": "live action", "_3d": "unreal video game asset render", "anime": "anime",
             "2d_animation": "2D animation", "claymation": "claymation"}
    for style, prefix in MEDIA_STYLE_PREFIX.items():
        for marker, words in power.items():
            if marker in style:
                assert prefix.startswith(words) or words in prefix, (style, words)


def test_cli_video_edit_route_deterministic_when_video_ingredient_present(tmp_path: Path):
    source = tmp_path / "provider_edited.mp4"
    source.write_bytes(b"edited-video")
    base_clip = tmp_path / "segment.mp4"
    base_clip.write_bytes(b"source-video")
    cast_ref = tmp_path / "cast_replacement.png"
    cast_ref.write_bytes(b"new-actor")

    adapter, log = _fake_cli(tmp_path, source)
    from tests.test_director_boards import _png

    style = tmp_path / "references" / "style" / "moodboard.png"
    _png(style)

    # 1. render_video with a video ingredient in references
    dest = tmp_path / "video" / "clips" / "edited_clip.mp4"
    adapter.render_video(
        prompt="Replace the courier with cast_replacement.png",
        destination=dest,
        job_key="video_edit:clip_01",
        references=[base_clip, cast_ref],
        duration=5,
    )
    args = json.loads(log.read_text(encoding="utf-8"))
    assert args[:4] == ["generate", "create", "seedance_2_5", "--prompt"]
    assert args[args.index("--mode") + 1] == "video_edit"
    assert [args[i + 1] for i, a in enumerate(args) if a == "--video-references"] == [str(base_clip)]
    assert [args[i + 1] for i, a in enumerate(args) if a == "--image-references"] == [str(cast_ref), str(style)]

    # 2. generate(VideoClipInput) with a video ingredient in reference_images
    output = __import__("asyncio").run(adapter.generate(VideoClipInput(
        frame_id="frame_edit_1",
        dialogue_text="",
        motion_prompt="Swap actor in segment",
        reference_images=[base_clip, cast_ref],
        output_dir=tmp_path,
        suggested_duration=5,
    )))
    assert output.success is True
    assert output.provider_receipt["mode"] == "video_edit"
    assert output.provider_receipt["api_path"] == "bytedance/seedance-2.5/video-edit"

