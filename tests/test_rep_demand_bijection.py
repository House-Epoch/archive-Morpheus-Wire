"""Truth-pass: REP demand blocks <-> chunk routing table stay in bijection.

docs/rep_stage1_design_lock.md §1.3 makes the demand blocks the prompt-side
source of truth and pipeline/graph/rep_chunks.py the code-side source of
truth for which FCW fields each prose chunk absorbs. This test keeps them
locked together (the b10413ab prompt/schema-sync pattern):

- every `<!-- absorbs: <field> -->` marker in agent_prompts/shared/demands_*.md
  maps to exactly one entry in rep_chunks.ABSORBED_FIELDS, under the same chunk
- every ABSORBED_FIELDS entry has exactly one marker
- retired fields appear in no demand block and no routing entry
- demands_story.md carries no markers (dialogue is structured pass-through)
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from pipeline.graph.rep_chunks import ABSORBED_FIELDS, RETIRED_FIELDS

REPO_ROOT = Path(__file__).resolve().parents[1]
DEMANDS_DIR = REPO_ROOT / "agent_prompts" / "shared"

CHUNK_BLOCKS = {
    "story": DEMANDS_DIR / "demands_story.md",
    "blocking": DEMANDS_DIR / "demands_blocking.md",
    "image_start": DEMANDS_DIR / "demands_image_start.md",
    "video_resolve": DEMANDS_DIR / "demands_video_resolve.md",
}

ABSORBS_MARKER_RE = re.compile(r"<!--\s*absorbs:\s*([A-Za-z_.]+)\s*-->")


def _markers(path: Path) -> list[str]:
    return ABSORBS_MARKER_RE.findall(path.read_text(encoding="utf-8"))


def test_demand_blocks_exist() -> None:
    for chunk, path in CHUNK_BLOCKS.items():
        assert path.is_file(), f"missing demand block for {chunk}: {path}"


def test_story_block_has_no_absorb_markers() -> None:
    assert _markers(CHUNK_BLOCKS["story"]) == []


def test_markers_are_unique_per_block_and_globally() -> None:
    all_markers: list[str] = []
    for chunk, path in CHUNK_BLOCKS.items():
        markers = _markers(path)
        dupes = [f for f, n in Counter(markers).items() if n > 1]
        assert not dupes, f"duplicate absorb markers in {path.name}: {dupes}"
        all_markers.extend(markers)
    global_dupes = [f for f, n in Counter(all_markers).items() if n > 1]
    assert not global_dupes, f"field absorbed by more than one chunk: {global_dupes}"


def test_bijection_markers_to_routing() -> None:
    marker_map = {
        field: chunk
        for chunk, path in CHUNK_BLOCKS.items()
        for field in _markers(path)
    }
    routed = dict(ABSORBED_FIELDS)

    only_in_prompts = sorted(set(marker_map) - set(routed))
    only_in_code = sorted(set(routed) - set(marker_map))
    assert not only_in_prompts, (
        "demand blocks absorb fields the routing table does not know: "
        f"{only_in_prompts}"
    )
    assert not only_in_code, (
        "routing table absorbs fields with no demand line: "
        f"{only_in_code}"
    )
    mismatched = {
        field: (marker_map[field], routed[field])
        for field in marker_map
        if marker_map[field] != routed[field]
    }
    assert not mismatched, f"field routed to a different chunk than its demand block: {mismatched}"


def test_retired_fields_absent_everywhere() -> None:
    assert not set(RETIRED_FIELDS) & set(dict(ABSORBED_FIELDS)), (
        "retired field present in routing table"
    )
    for chunk, path in CHUNK_BLOCKS.items():
        text = path.read_text(encoding="utf-8")
        for marker in ABSORBS_MARKER_RE.findall(text):
            assert marker not in RETIRED_FIELDS, (
                f"retired field {marker} has a demand line in {path.name}"
            )
