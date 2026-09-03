"""File-level round-trip tests for the revision stack + manifest splice.

Pure I/O against a temp directory — no network, no LLM, no Replicate.
Confirms the on-disk contracts: 3-deep cap, rotation semantics for
restore_revision_at_index, swap semantics for pop_revision_to_head,
and the add_frame manifest splice's sequence bump.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

import pytest

from persistence.media_revisions import (
    MAX_REVISIONS,
    archive_head,
    pop_revision_to_head,
    promote_artifact_to_head,
    restore_revision_at_index,
    revision_paths,
)


@pytest.fixture()
def project_dir():
    with tempfile.TemporaryDirectory() as td:
        pdir = Path(td)
        (pdir / "frames" / "composed").mkdir(parents=True)
        yield pdir


def _head(project_dir: Path) -> Path:
    return project_dir / "frames" / "composed" / "f_001_gen.png"


def _make_artifact(project_dir: Path, rel_path: str, content: bytes) -> str:
    p = project_dir / rel_path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(content)
    return rel_path


# ---- revision stack ----

def test_archive_caps_at_max_and_keeps_newest_first(project_dir):
    head = _head(project_dir)
    head.write_bytes(b"V0")
    # Push V1..V5 onto the stack via repeated archive+promote
    for i, body in enumerate([b"V1", b"V2", b"V3", b"V4", b"V5"], 1):
        new = _make_artifact(project_dir, f"frames/composed/f_001_gen_edit_{i}.png", body)
        archive_head(project_dir, "frames/composed/f_001_gen.png")
        promote_artifact_to_head(project_dir, new, "frames/composed/f_001_gen.png")
    revs = revision_paths(project_dir, "frames/composed/f_001_gen.png")
    assert len(revs) == MAX_REVISIONS  # capped
    contents = [p.read_bytes() for p in revs]
    # rev_0 should be the most-recently displaced, i.e. V4
    assert contents[0] == b"V4"
    assert contents[1] == b"V3"
    assert contents[2] == b"V2"
    assert head.read_bytes() == b"V5"


def test_pop_revision_swaps_head_only_no_other_disturbance(project_dir):
    head = _head(project_dir)
    head.write_bytes(b"X")
    for body in (b"A", b"B", b"C"):
        new = _make_artifact(project_dir, f"frames/composed/f_001_gen_edit_{body.decode()}.png", body)
        archive_head(project_dir, "frames/composed/f_001_gen.png")
        promote_artifact_to_head(project_dir, new, "frames/composed/f_001_gen.png")
    # Stack now: rev_0=B, rev_1=A, rev_2=X (head=C)
    assert head.read_bytes() == b"C"
    pop_revision_to_head(project_dir, "frames/composed/f_001_gen.png")
    # After pop: head=B; rev_0=C (the displaced); rev_1/rev_2 unchanged
    assert head.read_bytes() == b"B"
    revs = revision_paths(project_dir, "frames/composed/f_001_gen.png")
    assert [p.read_bytes() for p in revs] == [b"C", b"A", b"X"]
    # A second pop returns to the original
    pop_revision_to_head(project_dir, "frames/composed/f_001_gen.png")
    assert head.read_bytes() == b"C"
    revs = revision_paths(project_dir, "frames/composed/f_001_gen.png")
    assert [p.read_bytes() for p in revs] == [b"B", b"A", b"X"]


def test_restore_revision_at_index_rotates_correctly(project_dir):
    head = _head(project_dir)
    head.write_bytes(b"X")
    for body in (b"A", b"B", b"C"):
        new = _make_artifact(project_dir, f"frames/composed/f_001_gen_edit_{body.decode()}.png", body)
        archive_head(project_dir, "frames/composed/f_001_gen.png")
        promote_artifact_to_head(project_dir, new, "frames/composed/f_001_gen.png")
    # Stack: head=C; rev_0=B; rev_1=A; rev_2=X
    restore_revision_at_index(project_dir, "frames/composed/f_001_gen.png", 1)
    # After restore index=1: head=A; rev_0=C; rev_1=B; rev_2=X
    assert head.read_bytes() == b"A"
    revs = revision_paths(project_dir, "frames/composed/f_001_gen.png")
    assert [p.read_bytes() for p in revs] == [b"C", b"B", b"X"]


def test_restore_returns_none_for_empty_slot(project_dir):
    head = _head(project_dir)
    head.write_bytes(b"X")
    # No revisions exist yet
    assert restore_revision_at_index(project_dir, "frames/composed/f_001_gen.png", 0) is None


# ---- add_frame manifest splice ----

# Sample manifest borrowed from the demo project's project_manifest.json
# shape. The fields the splice cares about: frames[*].frameId,
# frames[*].sequenceIndex, plus the inherit-from-neighbor keys.
SAMPLE_MANIFEST = {
    "projectId": "test_proj",
    "frames": [
        {
            "frameId": "f_001", "sequenceIndex": 0, "beatId": "b1",
            "sceneId": "scene_a", "castIds": ["c1"], "locationId": "loc_a",
            "propIds": [],
            "narrativeBeat": "intro",
        },
        {
            "frameId": "f_002", "sequenceIndex": 1, "beatId": "b1",
            "sceneId": "scene_a", "castIds": ["c1"], "locationId": "loc_a",
            "propIds": [],
            "narrativeBeat": "middle",
        },
        {
            "frameId": "f_003", "sequenceIndex": 2, "beatId": "b2",
            "sceneId": "scene_b", "castIds": ["c2"], "locationId": "loc_b",
            "propIds": [],
            "narrativeBeat": "end",
        },
    ],
}


def _seed_manifest(project_dir: Path) -> None:
    (project_dir / "project_manifest.json").write_text(
        json.dumps(SAMPLE_MANIFEST, indent=2) + "\n", encoding="utf-8",
    )


def test_splice_inserts_at_anchor_and_bumps_sequence(project_dir):
    _seed_manifest(project_dir)
    from pipeline.agent.skills.media_tools.add_frame import _splice_into_manifest

    seq = _splice_into_manifest(
        project_dir,
        new_frame_id="f_900",
        user_prompt="bridge beat",
        after_frame_id="f_002",
        before_frame_id="f_003",
    )
    manifest = json.loads((project_dir / "project_manifest.json").read_text())
    ids = [f["frameId"] for f in manifest["frames"]]
    seqs = [f["sequenceIndex"] for f in manifest["frames"]]
    assert ids == ["f_001", "f_002", "f_900", "f_003"]
    assert seqs == [0, 1, 2, 3]
    # New frame inherits from the LEFT neighbor (after_frame_id wins)
    spliced = manifest["frames"][2]
    assert spliced["sceneId"] == "scene_a"
    assert spliced["castIds"] == ["c1"]
    assert spliced["narrativeBeat"] == "bridge beat"
    assert spliced.get("addedVia") == "media-tools.add_frame"
    assert seq == 2


def test_splice_handles_append(project_dir):
    _seed_manifest(project_dir)
    from pipeline.agent.skills.media_tools.add_frame import _splice_into_manifest

    _splice_into_manifest(
        project_dir,
        new_frame_id="f_900",
        user_prompt="tail",
        after_frame_id="f_003",
        before_frame_id=None,
    )
    manifest = json.loads((project_dir / "project_manifest.json").read_text())
    ids = [f["frameId"] for f in manifest["frames"]]
    seqs = [f["sequenceIndex"] for f in manifest["frames"]]
    assert ids == ["f_001", "f_002", "f_003", "f_900"]
    assert seqs == [0, 1, 2, 3]


def test_next_frame_id_picks_max_plus_one():
    from pipeline.agent.skills.media_tools.add_frame import _next_frame_id

    assert _next_frame_id([]) == "f_001"
    assert _next_frame_id(["f_001", "f_010"]) == "f_011"
    assert _next_frame_id(["f_005", "bogus", "f_009"]) == "f_010"
    # Padding preserved at 3 digits, even past 99
    assert _next_frame_id(["f_099"]) == "f_100"


class _FakeFreshGenResp:
    def __init__(self, path: str) -> None:
        self._path = path

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return {"path": self._path, "prediction_id": "pred_test", "model": "nano"}


class _FakeFreshGenClient:
    async def post(self, _url, json=None, headers=None):
        out = Path(json["output_path"])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"fake-image")
        return _FakeFreshGenResp(json["output_path"])


