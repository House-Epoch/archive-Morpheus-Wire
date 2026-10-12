"""Point Story Atom's prompt loader at the Morpheus-owned skill packs.

The vendored Story Atom package is not edited. Before its CLI starts, the local
entry point swaps in a prompt set that prefers the corresponding files under
``skills/story_atom_intake/prompts``. All 36 source graph-agent folders now have
complete Morpheus copies of their role, thinking and emit documents; a future
source agent without a matching skill folder still falls back to the vendor.
The vendor continues to seat those documents and run the graph engine. This
module only chooses which prompt copy the runtime reads.
"""
from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SKILL_PROMPTS = REPO_ROOT / "skills" / "story_atom_intake" / "prompts"


def preferred_prompt(path: Path, vendor_root: Path, skill_root: Path = SKILL_PROMPTS) -> Path:
    """Return the skill copy of a vendor prompt path when that copy exists."""
    try:
        relative = path.resolve().relative_to(vendor_root.resolve())
    except ValueError:
        return path
    candidate = skill_root / relative
    if candidate.is_file() or (candidate.is_dir() and (candidate / "1_role.md").is_file()):
        return candidate
    return path


def install_skill_prompt_source() -> None:
    """Make Story Atom's ``PromptSet`` prefer the skill packs. Safe to call once."""
    import storyatom.agents.roles as roles

    if getattr(roles, "_morpheus_skill_prompts", False):
        return
    if not SKILL_PROMPTS.is_dir():
        return
    vendor_root = roles.WORKSPACE_ROOT / "agent_prompts"
    original = roles.PromptSet

    class SkillFirstPromptSet(original):
        def agent_dir(self, agent: str) -> Path:
            return preferred_prompt(super().agent_dir(agent), vendor_root)

        def overlay_path(self, agent: str, policy) -> Path:  # noqa: ANN001 - vendor policy type
            return preferred_prompt(super().overlay_path(agent, policy), vendor_root)

        def freedom_path(self, policy) -> Path:  # noqa: ANN001
            return preferred_prompt(super().freedom_path(policy), vendor_root)

    roles.PromptSet = SkillFirstPromptSet
    roles._morpheus_skill_prompts = True
