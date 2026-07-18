from __future__ import annotations

import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = ROOT / "docs" / "morpheus_wire_v0.2.1.md"
TEMPLATE_ROOT = ROOT / "agent_prompts" / "shared" / "R_templates"

SPEC_TEMPLATE_FILES = {
    "R-ANNOTATE": "annotate.md",
    "R-REF-CAST": "ref_cast.md",
    "R-REF-PROP": "ref_prop.md",
    "R-REF-LOC": "ref_loc.md",
    "R-GRID-FRAME": "grid_frame.md",
    "R-REPLACE-EDIT": "replace_edit.md",
    "R-COMIC-PAGE": "comic_page.md",
    "R-VIDEO-BEAT": "video_beat.md",
}


def _spec_template(spec: str, heading: str) -> str:
    match = re.search(
        rf"#### {re.escape(heading)}[^\n]*\n+\n+##### FULL TEMPLATE:\n"
        rf"(.*?)(?=\n+#### |\n+### )",
        spec,
        re.DOTALL,
    )
    assert match is not None, heading
    return match.group(1).strip()


def test_canonical_render_templates_match_v021_spec_verbatim() -> None:
    spec = SPEC_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")

    for heading, filename in SPEC_TEMPLATE_FILES.items():
        actual = (TEMPLATE_ROOT / filename).read_text(encoding="utf-8").strip()
        assert actual == _spec_template(spec, heading), filename


def test_v021_spec_records_beat_act_and_mechanical_frame_ownership() -> None:
    spec = SPEC_PATH.read_text(encoding="utf-8")

    assert "Beats ARE acts — Beat Agent authors A lines" in spec
    assert "Frame Agent retired → mechanical stage + optional validator" in spec
