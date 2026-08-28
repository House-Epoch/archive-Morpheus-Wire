"""Animation media styles use the explicit Seedance 2.5 transport route."""

from pipeline.handlers.base import adapt_input_for_model, video_model_provider
from pipeline.handlers.models import SEEDANCE_VIDEO_MODEL, video_model_for_media_style
from pipeline.handlers.video_clip import VideoClipHandler


def test_only_animation_styles_route_to_seedance() -> None:
    for style in (
        "new_digital_anime",
        "chiaroscuro_anime",
        "black_ink_anime",
        "2d_animation",
        "claymation",
        "chiaroscuro_3d",
    ):
        assert video_model_for_media_style(style) == SEEDANCE_VIDEO_MODEL

    for style in ("live_clear", "live_soft_light", "western_comic", "unknown"):
        assert video_model_for_media_style(style) == "grok-imagine-video-1.5"


def test_seedance_payload_is_replicate_image_to_video_at_480p() -> None:
    payload = VideoClipHandler.seedance_video_payload(
        prompt="The animated character turns toward the light.",
        image_uri="data:image/jpeg;base64,abc",
        duration=5,
    )

    assert video_model_provider(SEEDANCE_VIDEO_MODEL) == "replicate"
    assert payload == {
        "prompt": "The animated character turns toward the light.",
        "image": "data:image/jpeg;base64,abc",
        "duration": 5,
        "resolution": "480p",
        "aspect_ratio": "adaptive",
        "generate_audio": True,
        "watermark": False,
        "output_format": "mp4",
    }
    assert adapt_input_for_model(SEEDANCE_VIDEO_MODEL, {**payload, "extra": "drop"}) == payload
