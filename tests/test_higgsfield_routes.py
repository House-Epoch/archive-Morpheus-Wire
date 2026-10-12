import pytest

from pipeline.media.higgsfield_routes import route_for_media


def test_initial_image_uses_soul_cinematic_then_z_image():
    route = route_for_media(has_base_image=False, media_kind="image")
    assert route["model"] == "soul_cinematic"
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

    assert HiggsfieldCLIAdapter.cast_model_fallback == "nano_banana_2_1"
    assert HiggsfieldCLIAdapter.comic_model == "gpt_image_2_5"
    assert HiggsfieldCLIAdapter.video_model_fallback == "grok_video_v15"
