from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

SCAN_ROOTS = (
    Path("agent_prompts"),
    Path("docs"),
)

SCAN_FILES = (
    Path("README.md"),
    Path("MORPHEUS_REDESIGN_CHECKLIST.md"),
)

SKIP_DIRS = {
    Path("docs/Architecture"),
}

OBSOLETE_TAGS = ("///SCENE", "///SCENE_STAGING")


def _is_skipped(path: Path) -> bool:
    rel = path.relative_to(ROOT)
    return any(rel == skip or skip in rel.parents for skip in SKIP_DIRS)


def _iter_text_files() -> list[Path]:
    files: list[Path] = []
    for rel_root in SCAN_ROOTS:
        root = ROOT / rel_root
        for path in root.rglob("*"):
            if not path.is_file() or _is_skipped(path):
                continue
            if path.suffix.lower() in {".md", ".txt"}:
                files.append(path)
    for rel_file in SCAN_FILES:
        path = ROOT / rel_file
        if path.exists():
            files.append(path)
    return sorted(set(files))


def test_prompt_and_live_docs_use_beat_tags() -> None:
    violations: list[str] = []
    for path in _iter_text_files():
        rel = path.relative_to(ROOT)
        text = path.read_text(encoding="utf-8", errors="ignore")
        for line_number, line in enumerate(text.splitlines(), start=1):
            if any(tag in line for tag in OBSOLETE_TAGS):
                violations.append(f"{rel}:{line_number}: {line.strip()}")

    assert not violations, (
        "Prompt and live documentation surfaces must use ///BEAT tags; "
        "do not reintroduce obsolete ///SCENE tags.\n"
        + "\n".join(violations)
    )


def test_manifest_skeleton_prompt_separates_cast_identity_from_state_variants() -> None:
    text = (ROOT / "agent_prompts" / "manifest_hermetic_skeleton.md").read_text(encoding="utf-8")

    assert "Cast identity describes permanent physiology and persona only" in text
    assert "Every cast must have at least one `//:State`" in text
    assert "`base` is still a CastStateVariant" in text
    assert "do not treat it as the frame-render reference image" in text
    assert "No top-level `///Cast` field contains clothing" in text
    assert "Do not rely on `src_lines`, `///DLG`, or text-coordinate handoff" in text


def test_manifest_frame_prompt_allows_generated_dialogue_only_for_creative_tiers() -> None:
    text = (ROOT / "agent_prompts" / "manifest_hermetic_frame.md").read_text(encoding="utf-8")

    assert "For strict or balanced projects, use exact supplied dialogue only" in text
    assert "For creative or unbounded projects, you may create dialogue directly" in text
    assert "convert that summary into concrete spoken dialogue only at these tiers" in text
    assert "Do not emit or wait for `///DLG`, `src_lines`, or text-coordinate handoff" in text
    assert "For strict or balanced projects, if the source SUMMARISES speech" in text
    assert "For creative or unbounded projects, the onboarding tier may authorize invented dialogue" in text


def test_stage2_prose_prompt_authors_creative_dialogue_directly() -> None:
    text = (ROOT / "agent_prompts" / "stage2" / "phase2" / "prose_writer.md").read_text(encoding="utf-8")

    assert "At `strict` and `balanced`, they must be exact supplied/source" in text
    assert "At `creative` and `unbounded`, you may generate dialogue" in text
    assert "Do not wait for `src_lines`, `///DLG`, or" in text
    assert "short `dialogue` intent label, treat that label as intent only" in text
