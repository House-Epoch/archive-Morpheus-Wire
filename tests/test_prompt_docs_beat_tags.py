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
    # Point-in-time generated codebase dumps (git-ignored); they legitimately
    # contain pre-migration ///SCENE code and are not live documentation.
    Path("docs/snapshot"),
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

    assert "Cast are not limited to humans" in text
    assert "Do not demote a named dog, horse, dragon, bird, creature, robot, or\nspirit to a prop" in text
    assert "Cast identity describes permanent physiology, species anatomy, and persona only" in text
    assert "Mandatory minimum: every cast must declare at least one non-base state" in text
    assert "`base` is still a CastStateVariant" in text
    assert "do not treat the\nbase/identity image as a frame-render reference" in text
    assert "## Cast State Planning Mandate" in text
    assert "frame workers cannot invent\nmissing cast states later" in text
    assert "commonly needs\nfour to eight states" in text
    assert "`bridal_red_ceremony`" in text
    assert "Every root location must declare at\nleast one concrete sublocation" in text
    assert "Mandatory minimum: every root location must declare at least one sublocation" in text
    assert "Do not use\nbare root locations for beat or frame placement" in text
    assert "Top-level cast identity contains no clothing" in text
    # O1b beat-only: default density is one camera shell per beat
    assert '"frame_count_hint": 1' in text
    assert "## Frame Budget Planning And Atomization" in text
    assert "If `frameBudget=auto`, you DO decide each beat's initial frame density" in text
    assert "one frame = one subject + one visible action/change\n+ one context" in text
    assert "subject/action/reaction/choice chain" in text
    assert "Do not rely on `src_lines`, `DLG`, or text-coordinate handoff" in text
    assert "legacy\nmanifest marker tokens such as `///`, `//:`, or `/:`" in text
    assert "## Full Skeleton Construction Shape" in text
    assert '"states": [' in text
    assert '"ages": [' in text
    assert '"summary": ""' in text
    assert '"sub_locations": [' in text
    assert '"landmarks": [' in text
    assert '"props": [' in text and '"states": [' in text
    assert "IDs are not labels; they are continuity owners." in text
    assert "Use the cast -> age -> state hierarchy consistently" in text
    assert "States never live directly under the cast object" in text
    assert "Do not fork cast ids to express age or state changes." in text
    assert "include a required `summary` field" in text
    assert "The summary is simply: \"The summary of what this entity or state has value to in\nrelation to the story.\"" in text
    assert "Create `sub_locations[]` for camera-addressable zones inside that root" in text
    assert "Beat `primary_location` should use the most specific declared sublocation" in text
    assert "aesthetic and temporal grounding only" in text
    assert "`technology_level` names the temporal and material technology envelope" in text
    assert "`architecture_style` names the architectural aesthetic and construction\nlanguage" in text
    assert "It does not authorize adding gadgets, robots, vehicles, interfaces,\nor weapons" in text


def test_manifest_frame_prompt_allows_generated_dialogue_only_for_creative_tiers() -> None:
    text = (ROOT / "agent_prompts" / "manifest_hermetic_frame.md").read_text(encoding="utf-8")

    assert "For `strict` and `balanced`, use exact supplied dialogue only" in text
    assert "For `creative` and `unbounded`, you may create dialogue directly" in text
    assert "you may convert that\nsummary into concrete spoken dialogue only at these tiers" in text
    assert "Do not emit or wait for\nlegacy dialogue tags, source-line handoff, or text-coordinate handoff" in text
    assert "If the source summarizes speech\nwithout giving a direct quote, omit `dialogue[]`" in text
    assert "Creative and unbounded invented dialogue appears only when the tier allows it" in text
    assert "No legacy marker/DSL tokens appear anywhere in the response" in text
    assert '"active_age": "default_or_declared_age_id"' in text
    assert '"lighting"' not in text
    assert '"emotion": "visible emotional read"' in text
    assert "driving visual prompt" in text
    assert "where the camera is\nin relation to cast and action" in text
    assert "Each `cast_visible[]` entry is the frame-owned equivalent of legacy" in text
    assert "`eye_direction` and `looking_at` are the eyeline" in text
    assert "age ids from the matching cast's `ages[].id`" in text
    assert "cast state ids from the selected age owner's `ages[].states[].id`" in text
    assert "Never shorten ids. All ids are the mandatory canonical format" in text
    assert "`{\"cast_id\": \"cast_bruce_wayne\", \"active_age\": \"default\", \"state\": \"batman\"}`" in text
    assert "If `active_age` is a non-default age id, `state` must\nexist in that exact age object's `states[]`" in text
    assert "State selection is a render-control decision, not a caption" in text
    assert "Do not default a\nvisible cast to `base`" in text
    assert "`jacket_removed_sweat_damp`" in text
    assert "## Frame Atomization And Selection" in text
    assert "One frame = one subject + one visible action/change + one context" in text
    assert "action -> reaction -> choice" in text
    assert "select exactly the target number of atoms" in text
    assert "subject/action/reaction/choice chain" in text


def test_stage2_prose_prompt_authors_creative_dialogue_directly() -> None:
    text = (ROOT / "agent_prompts" / "stage2" / "phase2" / "prose_writer.md").read_text(encoding="utf-8")

    assert "At `strict` and `balanced`, they must be exact supplied/source" in text
    assert "At `creative` and `unbounded`, you may generate dialogue" in text
    assert "Do not wait for `src_lines`, `///DLG`, or" in text
    assert "short `dialogue` intent label, treat that label as intent only" in text


def test_manifest_skeleton_dsl_prompt_carries_auto_atomization_contract() -> None:
    text = (ROOT / "agent_prompts" / "manifest_hermetic_skeleton_dsl.md").read_text(encoding="utf-8")

    assert "/:frame_count_hint=1" in text
    assert "## Frame Budget Planning And Atomization" in text
    assert "If `frameBudget=auto`, you DO decide each beat's initial frame density" in text
    assert "one frame = one subject + one visible action/change + one context" in text
    assert "subject/action/reaction/choice chain" in text
