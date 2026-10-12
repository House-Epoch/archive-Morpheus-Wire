"""The skills carry their full prompt doctrine, byte-exact against its sources.

A skill holds its prompts, not a summary of them. The frame and video director packs are
compared against the archive with CRLF folded to LF, so the check holds on Windows checkouts.
Story Atom's own agent prompts live inside its engine in the story_atom skill.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILLS_DIR = REPO_ROOT / "skills"

PACK_FILES = ("1_role.md", "2_emit.md", "3_thinking.md")


def _fold(path: Path) -> bytes:
    return path.read_bytes().replace(b"\r\n", b"\n")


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
    expected = {"story_atom", "media_style_moodboard", "generate_references",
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
    for pointer in ("story_atom/engine/agent_prompts/", "director_board_spec.md", "prompt_templates.md",
                    "chatwrite_reference.md", "prompts/video_director_agent/", "prompts/frame_director_agent/"):
        assert pointer in agent_md, f"AGENT.md does not route to {pointer}"


def test_storyboard_skill_holds_the_director_board_spec() -> None:
    spec = (SKILLS_DIR / "generate_storyboard" / "director_board_spec.md").read_text(encoding="utf-8")
    for required in ("Spatial Choreography Map", "Character Continuity Sheet", "Quality and Validation",
                     "Reusable Generation Template", "DIRECTOR BOARD"):
        assert required in spec, f"director_board_spec.md is missing: {required}"
