import pytest

from pipeline.media.higgsfield_routes import route_for_media


def test_initial_image_uses_soul_then_z_image():
    route = route_for_media(has_base_image=False, media_kind="image")
    assert route["model"] == "text2image_soul_v2"
    assert route["fallback"] == "z_image"


def test_existing_base_image_uses_flair_variant_then_nano_lite():
    route = route_for_media(has_base_image=True, media_kind="image")
    assert route["model"] == "gpt_image_2_5"
    assert route["variant"] == "flare"
    assert route["fallback"] == "nano_banana_2_lite"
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
