from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from pipeline.frame_director import FrameDirection
from pipeline.frame_qc import FrameQCReport
from pipeline.phases.phase_5_frames import (
    _write_frame_prompt_audit,
    _write_frame_qc_audit,
)


@dataclass
class _Cfg:
    project_dir: Path


def test_prompt_audit_records_full_prompt_refs_and_director(tmp_path: Path) -> None:
    cfg = _Cfg(project_dir=tmp_path)
    direction = FrameDirection(
        camera="low-angle medium shot",
        changes=["change Lin to kneel"],
        keep=["dusk light"],
    )
    _write_frame_prompt_audit(
        cfg,
        "f_005",
        {
            "prompt": "PREFIX...\nEDIT (apply to this frame):\n- change camera angle to: low-angle",
            "reference_images": ["frames/ref_packs/f_005/cast.jpg", "frames/composed/f_004_gen.png"],
            "continuity_ladder_references": [{"frame_id": "f_004", "path": "frames/composed/f_004_gen.png"}],
        },
        direction=direction,
        location_changed=True,
        camera_text="low-angle medium shot",
        prior_frames=[("f_004", "frames/composed/f_004_gen.png")],
    )
    audit = json.loads((tmp_path / "frames" / "prompts" / "f_005_prompt.json").read_text())
    assert "EDIT (apply to this frame)" in audit["prompt"]
    assert audit["reference_images"][-1] == "frames/composed/f_004_gen.png"
    assert audit["director_used"] is True
    assert audit["director"]["camera"] == "low-angle medium shot"
    assert audit["location_changed"] is True
    assert audit["prior_frames"] == [["f_004", "frames/composed/f_004_gen.png"]]


def test_prompt_audit_without_director(tmp_path: Path) -> None:
    cfg = _Cfg(project_dir=tmp_path)
    _write_frame_prompt_audit(cfg, "f_001", {"prompt": "p", "reference_images": []})
    audit = json.loads((tmp_path / "frames" / "prompts" / "f_001_prompt.json").read_text())
    assert audit["director_used"] is False
    assert audit["director"] is None


def test_qc_audit_records_reference_existence(tmp_path: Path) -> None:
    cfg = _Cfg(project_dir=tmp_path)
    real = tmp_path / "cast.jpg"
    Image.new("RGB", (32, 32), (10, 10, 10)).save(real)
    report = FrameQCReport(status="pass", evaluated_at="2026-06-11T00:00:00Z")
    _write_frame_qc_audit(
        cfg,
        "f_008",
        expected_summary="cast: cast_mei",
        references=[
            ("cast: cast_mei", str(real)),
            ("location: loc", str(tmp_path / "missing.jpg")),
        ],
        report=report,
    )
    audit = json.loads((tmp_path / "frames" / "qc" / "f_008_audit.json").read_text())
    assert audit["references_attached"] == 1
    by_label = {r["label"]: r for r in audit["references"]}
    assert by_label["cast: cast_mei"]["exists"] is True
    assert by_label["location: loc"]["exists"] is False
    assert audit["report"]["status"] == "pass"
