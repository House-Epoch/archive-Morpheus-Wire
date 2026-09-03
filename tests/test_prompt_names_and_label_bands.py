"""Ids read as names for the renderer, view tokens vanish, and label chips never ship."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from pipeline.handlers import reference_pack
from pipeline.storyatom.packages.prompt_names import humanize_prompt_ids


NAMES = {"cast_riko": "Riko (17, dark wavy hair)", "cast_mina": "Mina (17, straight black hair)", "prop_portfolio_envelope": "portfolio envelope", "loc_river_path": "the river path"}


def test_ids_become_names_and_the_tag_reads_once() -> None:
    prompt = (
        "Faces orb_000 -- path continuing ahead.\n"
        "cast_riko on the left glances at cast_mina; cast_riko's bag shows prop_portfolio_envelope on loc_river_path.\n"
        "- cast_mina: right of center; looking toward cast_riko"
    )
    out = humanize_prompt_ids(prompt, NAMES)
    assert "orb_000" not in out and "Faces" not in out
    assert out.count("Riko (17, dark wavy hair)") == 1
    assert "Riko on the left" in out or "Riko (17, dark wavy hair) on the left" in out
    assert "portfolio envelope on the river path" in out
    assert "cast_" not in out and "prop_" not in out and "loc_" not in out


def test_unknown_ids_are_left_alone() -> None:
    assert humanize_prompt_ids("cast_unknown waits by rad_120", {}) == "cast_unknown waits by "


def test_a_tagged_plate_ships_without_its_label_band(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    plate = project / "locations" / "primary" / "loc_x_orb_300.png"
    plate.parent.mkdir(parents=True)
    Image.new("RGB", (400, 300), (10, 200, 10)).save(plate)
    # the tagger's manifest says this plate carries a chip
    logs = project / "logs"
    logs.mkdir()
    (logs / "tagged_manifest.json").write_text('{"locations/primary/loc_x_orb_300.png": {"label": "orb 300"}}', encoding="utf-8")
    pack_dir = project / "frames" / "ref_packs" / "frame_1"
    assert reference_pack._plate_is_tagged(plate, pack_dir) is True
    out = reference_pack._resize_to_box(plate, pack_dir / "location.jpg", 400, 400, strip_label=True)
    with Image.open(out) as image:
        assert image.size[1] < 300 and image.size[1] >= int(300 * (1 - reference_pack._LABEL_BAND_RATIO)) - 1
    untouched = reference_pack._resize_to_box(plate, pack_dir / "location_raw.jpg", 400, 400)
    with Image.open(untouched) as image:
        assert image.size == (400, 300)
