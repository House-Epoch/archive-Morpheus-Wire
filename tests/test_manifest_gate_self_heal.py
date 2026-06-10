from __future__ import annotations

from pathlib import Path

from pipeline.manifest_language import (
    _manifest_heal_document,
    _manifest_issue_is_advisory,
)


def _write_manifest(tmp_path: Path, text: str) -> Path:
    out = tmp_path / "creative_output"
    out.mkdir(parents=True, exist_ok=True)
    (out / "manifest.md").write_text(text, encoding="utf-8")
    return tmp_path


def test_heal_injects_minimal_props_section_when_missing() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        base = _write_manifest(
            Path(d),
            "///World\n/:id=w1\n///Cast\n/:id=cast_a\n///Locations\n/:id=loc_a\n"
            "///Beats\n/:id=scene_01\n//:Frames\n/:id=f1\n",
        )
        text, actions = _manifest_heal_document(base)
        assert actions and "Props" in actions[0]
        # ///Props injected before ///Beats, header-only (no phantom prop id).
        assert "///Props" in text
        assert text.index("///Props") < text.index("///Beats")
        # Idempotent: a second pass heals nothing.
        _text2, actions2 = _manifest_heal_document(base)
        assert actions2 == []


def test_heal_leaves_manifest_with_props_untouched() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        base = _write_manifest(
            Path(d),
            "///World\n/:id=w1\n///Props\n/:id=prop_a\n/:name=Cup\n///Beats\n/:id=s1\n",
        )
        _text, actions = _manifest_heal_document(base)
        assert actions == []


def test_root_location_reference_is_advisory_not_fatal() -> None:
    advisory = (
        "line 505: /:location references root location 'loc_lu_xian_pavilion'; "
        "use a declared sublocation for frame/beat placement"
    )
    assert _manifest_issue_is_advisory(advisory) is True


def test_structural_issues_stay_fatal() -> None:
    for fatal in (
        "creative_output/manifest.md missing /: field syntax",
        "line 12: /:location references undeclared location 'loc_ghost'",
        "creative_output/manifest.md frame count 8 does not match frameBudget 10",
        "creative_output/manifest.md missing ///Cast nodes",
    ):
        assert _manifest_issue_is_advisory(fatal) is False
