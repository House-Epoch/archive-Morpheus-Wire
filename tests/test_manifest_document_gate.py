"""Regression: the Phase 1 manifest document gate must require a ///Props block.

Cast, locations, and props are mandatory plan-level records. Props were only
enforced by the worker's post-success contract, so a prop-less manifest passed
Phase 1's in-loop gate and then hard-failed the worker
("manifest.md missing ///Prop(s) block") with no chance to self-repair. The
in-loop gate now flags missing props too, so the Phase 1 retry/correction loop
repairs it before the worker contract runs.
"""

from __future__ import annotations

from pathlib import Path

from pipeline.manifest_language import _manifest_document_issues

# A complete, well-formed manifest exercising every required record. The world
# description is padded so the document clears the >1000-char size gate.
_WORLD_PAD = "High-contrast noir city, rain-slicked streets, analog era. " * 30

_COMPLETE_MANIFEST = f"""///Project
/:id=test_proj
/:title=Gate Test
/:frame_budget=auto
///World
/:era=mid-20th century noir
/:description={_WORLD_PAD}
///VisualDirection
/:media_style=live_clear
///Cast
/:id=cast_mara
/:name=Mara
/:summary=A weary detective in a worn trench coat.
///Locations
/:id=loc_office
/:name=Office
/:summary=A cramped dim office with a flickering lamp.
///Props
/:id=prop_lamp
/:name=Desk lamp
/:summary=A flickering brass desk lamp.
///Beats
/:id=beat_01
/:title=Midnight call
//:Frames
/:id=frame_001
"""


def _write_manifest(project_dir: Path, text: str) -> None:
    out = project_dir / "creative_output"
    out.mkdir(parents=True, exist_ok=True)
    (out / "manifest.md").write_text(text, encoding="utf-8")


def test_complete_manifest_not_flagged_for_props(tmp_path: Path) -> None:
    # A manifest that declares a ///Props block must never trip the props check.
    _write_manifest(tmp_path, _COMPLETE_MANIFEST)
    issues = _manifest_document_issues(tmp_path)
    assert not any("missing ///Props" in issue for issue in issues), issues


def test_gate_flags_missing_props(tmp_path: Path) -> None:
    # Drop the entire ///Props block — a prop-less plan.
    propless = _COMPLETE_MANIFEST.replace(
        "///Props\n/:id=prop_lamp\n/:name=Desk lamp\n"
        "/:summary=A flickering brass desk lamp.\n",
        "",
    )
    assert "///Props" not in propless
    _write_manifest(tmp_path, propless)
    issues = _manifest_document_issues(tmp_path)
    assert any("missing ///Props" in issue for issue in issues), issues
    # Cast/Location were present, so those must NOT be flagged.
    assert not any("missing ///Cast" in issue for issue in issues), issues
    assert not any("missing ///Location" in issue for issue in issues), issues
