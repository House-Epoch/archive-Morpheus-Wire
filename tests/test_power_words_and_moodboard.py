"""Unit tests for pipeline.media.power_words and pipeline.media.moodboard."""

from __future__ import annotations

from pathlib import Path
import pytest
from PIL import Image

from pipeline.media.power_words import (
    classify_media_style,
    enforce_power_words,
    validate_prompt_power_words,
    POWER_WORD_TAXONOMY,
)
from pipeline.media.moodboard import (
    stamp_style_reference_watermark,
    stitch_moodboard_grid,
    generate_and_save_moodboard,
)


def test_classify_media_style() -> None:
    assert classify_media_style("live_action") == "live_action"
    assert classify_media_style("photographic") == "live_action"
    assert classify_media_style("unreal_3d") == "unreal_3d"
    assert classify_media_style("3D video game") == "unreal_3d"
    assert classify_media_style("anime") == "anime"
    assert classify_media_style("ghibli style") == "anime"
    assert classify_media_style("2d cartoon") == "animation_2d"
    assert classify_media_style("claymation") == "claymation"
    assert classify_media_style("stop_motion") == "claymation"


def test_enforce_power_words() -> None:
    # Live action
    p_live = enforce_power_words("A detective inspects a rainy alleyway", "live_action")
    assert "live action" in p_live
    assert "real life" in p_live

    # 3D
    p_3d = enforce_power_words("Futuristic hovercar racing through neon skyscrapers", "unreal_3d")
    assert "unreal video game asset render" in p_3d

    # Anime
    p_anime = enforce_power_words("High school student looking out train window", "anime")
    assert "anime" in p_anime

    # 2D Animation
    p_2d = enforce_power_words("Whimsical fox wandering magical forest", "animation_2d")
    assert "2D animation" in p_2d

    # Claymation
    p_clay = enforce_power_words("Penguin sitting on ice shelf", "claymation")
    assert "claymation" in p_clay

    # Idempotence: if terms already present, don't duplicate
    valid, missing = validate_prompt_power_words(p_live, "live_action")
    assert valid is True
    assert len(missing) == 0


def test_moodboard_watermark_and_grid(tmp_path: Path) -> None:
    # Create 9 distinct colored dummy sample images
    samples = []
    colors = [
        (255, 0, 0), (0, 255, 0), (0, 0, 255),
        (255, 255, 0), (255, 0, 255), (0, 255, 255),
        (128, 0, 0), (0, 128, 0), (0, 0, 128),
    ]
    for c in colors:
        samples.append(Image.new("RGB", (320, 180), color=c))

    grid = stitch_moodboard_grid(samples, columns=3, watermark=True)
    assert grid.width == 480 * 3
    assert grid.height == 270 * 3

    # Check saving into project directory
    proj_dir = tmp_path / "moodboard_project"
    proj_dir.mkdir()
    saved_path = generate_and_save_moodboard(proj_dir, samples)
    assert saved_path.is_file()
    assert saved_path.name == "moodboard_grid.png"
    assert saved_path.stat().st_size > 10000

    # Verify Pillow can load and read the saved image
    with Image.open(saved_path) as loaded:
        loaded.verify()
