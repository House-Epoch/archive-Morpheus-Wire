"""World-wave prompts are read from the skill pack, not by editing Story Atom."""
from pathlib import Path

from pipeline.storyatom.skill_prompts import SKILL_PROMPTS, preferred_prompt


def test_a_world_agent_prompt_resolves_to_the_skill_pack() -> None:
    vendor = SKILL_PROMPTS.parents[2] / "vendors" / "story_atom" / "agent_prompts"
    chosen = preferred_prompt(vendor / "agents" / "chrono_agent" / "1_role.md", vendor)
    assert chosen == SKILL_PROMPTS / "agents" / "chrono_agent" / "1_role.md"
    assert chosen.is_file()


def test_a_later_wave_prompt_stays_with_the_vendor(tmp_path: Path) -> None:
    vendor = tmp_path / "agent_prompts"
    target = vendor / "agents" / "scene_agent" / "1_role.md"
    target.parent.mkdir(parents=True)
    target.write_text("vendor scene role", encoding="utf-8")
    assert preferred_prompt(target, vendor) == target


def test_story_atom_vendor_files_are_not_the_skill_copies() -> None:
    skill = SKILL_PROMPTS / "agents" / "synopsis_agent" / "2_emit.md"
    vendor = Path("vendors/story_atom/agent_prompts/agents/synopsis_agent/2_emit.md")
    assert skill.is_file() and vendor.is_file()
    assert skill.resolve() != vendor.resolve()
