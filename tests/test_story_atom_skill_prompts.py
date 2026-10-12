"""The skills carry the full prompt doctrine, byte-exact against its sources.

The studio's contract: a skill is not a summary of the prompts — it holds them.
`story_atom_intake/prompts/` mirrors `vendors/story_atom/agent_prompts/` for every
wave 0.5–3.5 agent (role, thinking, emit), the shared context packs and the
philosophy document. Comparison folds CRLF to LF, the same rule as
`core/vendor_pins.py`, so the check is invariant to Windows checkouts.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
VENDOR_PROMPTS = REPO_ROOT / "vendors" / "story_atom" / "agent_prompts"
SPEC_PY = REPO_ROOT / "vendors" / "story_atom" / "storyatom" / "waves" / "spec.py"
SKILL_PACK = REPO_ROOT / "skills" / "story_atom_intake" / "prompts"
SKILLS_DIR = REPO_ROOT / "skills"

WORLD_WAVES = frozenset({"0.5", "1", "2", "2.2", "2.5", "2.7", "3", "3.2", "3.4", "3.5"})
PACK_FILES = ("1_role.md", "2_emit.md", "3_thinking.md")


def _fold(path: Path) -> bytes:
    return path.read_bytes().replace(b"\r\n", b"\n")


def _world_agents() -> dict[str, str]:
    """agent name → wave for every wave ≤3.5, parsed from the vendored roster table."""
    spec = SPEC_PY.read_text(encoding="utf-8")
    return {name: wave for name, wave in re.findall(r'_spec\("([^"]+)","([^"]+)"', spec)
            if wave in WORLD_WAVES}


def test_roster_covers_every_world_wave() -> None:
    agents = _world_agents()
    assert agents, "no wave ≤3.5 agents parsed from the vendored spec table"
    assert {wave for wave in agents.values()} == WORLD_WAVES
    # The world stage is the 23-agent reading; guard against a silently truncated parse.
    assert len(agents) >= 20


def test_every_world_agent_pack_present_and_byte_exact() -> None:
    agents = _world_agents()
    for name in agents:
        for pack_file in PACK_FILES:
            source = VENDOR_PROMPTS / "agents" / name / pack_file
            mirror = SKILL_PACK / "agents" / name / pack_file
            assert source.is_file(), f"vendored source missing: {source}"
            assert mirror.is_file(), f"skill pack missing: {mirror}"
            assert _fold(mirror) == _fold(source), f"skill pack drifted from vendor: {name}/{pack_file}"
    # No orphaned packs the vendor no longer authors.
    mirrored = {p.name for p in (SKILL_PACK / "agents").iterdir() if p.is_dir()}
    assert mirrored == set(agents)


def test_shared_context_and_philosophy_mirrored() -> None:
    for source in sorted((VENDOR_PROMPTS / "shared_context").rglob("*.md")):
        mirror = SKILL_PACK / "shared_context" / source.relative_to(VENDOR_PROMPTS / "shared_context")
        assert mirror.is_file(), f"shared context missing: {mirror.name}"
        assert _fold(mirror) == _fold(source), f"shared context drifted: {mirror.name}"
    assert _fold(SKILL_PACK / "PHILOSOPHY.md") == _fold(VENDOR_PROMPTS / "PHILOSOPHY.md")


def test_director_prompt_packs_folded_into_skills() -> None:
    frame_pack = SKILLS_DIR / "generate_storyboard" / "prompts" / "frame_director_agent"
    video_pack = SKILLS_DIR / "direct_video_clip" / "prompts" / "video_director_agent"
    for pack_file in PACK_FILES + ("4_renderer_prompt.md",):
        source = REPO_ROOT / "agent_prompts" / "agents" / "frame_director_agent" / pack_file
        assert _fold(frame_pack / pack_file) == _fold(source), f"frame director pack drifted: {pack_file}"
    for pack_file in PACK_FILES:
        source = REPO_ROOT / "agent_prompts" / "agents" / "video_director_agent" / pack_file
        assert _fold(video_pack / pack_file) == _fold(source), f"video director pack drifted: {pack_file}"


def test_every_skill_is_complete() -> None:
    expected = {"story_atom_intake", "media_style_moodboard", "generate_references",
                "swap_reference_plate", "generate_storyboard", "direct_video_clip"}
    found = {p.name for p in SKILLS_DIR.iterdir() if p.is_dir()}
    assert expected <= found
    for skill in sorted(expected):
        skill_md = (SKILLS_DIR / skill / "SKILL.md").read_text(encoding="utf-8")
        assert skill_md.startswith("---"), f"{skill}: SKILL.md lacks front matter"
        assert f"name: {skill}" in skill_md, f"{skill}: front matter name mismatch"
        assert re.search(r"description: \S", skill_md), f"{skill}: empty description"
        assert (SKILLS_DIR / skill / "emit.md").is_file(), f"{skill}: missing emit.md"


def test_agent_md_points_at_the_full_packs() -> None:
    agent_md = (SKILLS_DIR / "AGENT.md").read_text(encoding="utf-8")
    for pointer in ("prompts/agents/", "director_board_spec.md", "prompt_templates.md",
                    "chatwrite_reference.md", "prompts/video_director_agent/", "prompts/frame_director_agent/"):
        assert pointer in agent_md, f"AGENT.md does not route to {pointer}"


def test_storyboard_skill_holds_the_director_board_spec() -> None:
    spec = (SKILLS_DIR / "generate_storyboard" / "director_board_spec.md").read_text(encoding="utf-8")
    for required in ("Spatial Choreography Map", "Character Continuity Sheet", "Quality and Validation",
                     "Reusable Generation Template", "DIRECTOR BOARD"):
        assert required in spec, f"director_board_spec.md is missing: {required}"
