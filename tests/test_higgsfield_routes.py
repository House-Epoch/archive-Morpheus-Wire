import pytest

from pipeline.media.higgsfield_routes import route_for_media


def test_initial_image_uses_soul_2_then_z_image():
    route = route_for_media(has_base_image=False, media_kind="image")
    assert route["model"] == "text2image_soul_v2"
    assert route["fallback"] == "z_image"


def test_existing_base_image_uses_flare_variant_then_nano_banana_2_1():
    route = route_for_media(has_base_image=True, media_kind="image")
    assert route["model"] == "gpt_image_2_5"
    assert route["variant"] == "flare"
    assert route["fallback"] == "nano_banana_2_1"
    assert route["params"]["image_references"] == "required"


def test_video_uses_seedance_480p_standard_then_grok_v15():
    route = route_for_media(has_base_image=True, media_kind="video")
    assert route["model"] == "seedance_2_5"
    assert route["fallback"] == "grok_video_v15"
    assert route["params"]["resolution"] == "480p"
    assert route["params"]["bitrate_mode"] == "standard"


def test_unknown_media_kind_fails_closed():
    with pytest.raises(ValueError, match="Unsupported Higgsfield media kind"):
        route_for_media(has_base_image=False, media_kind="audio")


def test_comic_pages_and_voiceover_have_real_routes():
    from pipeline.media.higgsfield_routes import HIGGSFIELD_MEDIA_ROUTES

    assert HIGGSFIELD_MEDIA_ROUTES["comic_page"]["params"]["aspect_ratio"] == "2:3"
    assert HIGGSFIELD_MEDIA_ROUTES["voiceover"]["model"] == "elevenlabs_v4"
    assert HIGGSFIELD_MEDIA_ROUTES["voiceover"]["fallback"] == "elevenlabs_v4_turbo"


def test_adapter_models_come_from_the_route_table():
    from pipeline.media.higgsfield_cli_adapter import HiggsfieldCLIAdapter

    assert HiggsfieldCLIAdapter.cast_model == "text2image_soul_v2"
    assert HiggsfieldCLIAdapter.cast_model_fallback == "z_image"
    assert HiggsfieldCLIAdapter.cast_edit_model == "gpt_image_2_5"
    assert HiggsfieldCLIAdapter.cast_edit_model_fallback == "nano_banana_2_1"
    assert HiggsfieldCLIAdapter.comic_model == "gpt_image_2_5"
    assert HiggsfieldCLIAdapter.video_model_fallback == "grok_video_v15"
    assert HiggsfieldCLIAdapter.video_edit_mode == "video_edit"
    assert HiggsfieldCLIAdapter.video_edit_api_path == "bytedance/seedance-2.5/video-edit"


def test_video_route_deterministically_switches_to_video_edit_when_video_ingredient_present():
    from pathlib import Path
    from pipeline.media.higgsfield_routes import partition_video_ingredients

    # Image-only ingredients -> omni_reference mode & reference-to-video API path
    r2v = route_for_media(media_kind="video", ingredients=[Path("board_01.png"), Path("cast_a.png")])
    assert r2v["model"] == "seedance_2_5"
    assert r2v["mode"] == "omni_reference"
    assert r2v["api_path"] == "bytedance/seedance-2.5/reference-to-video"

    # Video ingredient in ingredients -> video_edit mode & video-edit API path
    v_edit = route_for_media(media_kind="video", ingredients=[Path("cut_segment.mp4"), Path("cast_new.png")])
    assert v_edit["model"] == "seedance_2_5"
    assert v_edit["mode"] == "video_edit"
    assert v_edit["api_path"] == "bytedance/seedance-2.5/video-edit"
    assert v_edit["params"]["video_references"] == "required"

    imgs, vids, auds = partition_video_ingredients([Path("cut_segment.mp4"), Path("cast_new.png"), Path("cue.mp3")])
    assert imgs == [Path("cast_new.png")]
    assert vids == [Path("cut_segment.mp4")]
    assert auds == [Path("cue.mp3")]

