"""Install agent prompts from mmap extract — exact product northstar text."""

from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXTRACT = ROOT / "docs" / "v1.2" / "mmap-prompt-extract"
PROMPTS = ROOT / "agent_prompts"

# extract file -> agent_prompts relative path(s)
MAP = {
    "role_11_SYSTEM_PROMPT_GLOBAL_OUTPUT_AND_AUTHORITY_MANDATE.md": ["output_mandate.md"],
    "role_00_SYSTEM_PROMPT_WORLD_AGENT.md": ["world_prompt.md"],
    "role_01_SYSTEM_PROMPT_STORY_AGENT.md": ["story_agent.md"],
    "role_02_SYSTEM_PROMPT_CAST_ENRICHMENT_AGENT.md": ["cast_agent.md"],
    "role_03_SYSTEM_PROMPT_LOCATION_ENRICHMENT_AGENT.md": ["location_agent.md", "location_prompt.md"],
    "role_04_SYSTEM_PROMPT_PROP_ENRICHMENT_AGENT.md": ["prop_agent.md"],
    "role_05_SYSTEM_PROMPT_SCENE_AGENT.md": ["scene_agent.md"],
    "role_06_SYSTEM_PROMPT_BEAT_AND_EVENT_AGENT.md": ["beat_agent.md"],
    "role_07_SYSTEM_PROMPT_FRAME_DRAFT_AGENT.md": ["frame_agent.md"],
    "role_08_CREATIVE_FREEDOM_PRESET_STRICT.md": ["creative/strict.md"],
    "role_09_CREATIVE_FREEDOM_PRESET_BALANCED.md": ["creative/balanced.md"],
    "role_10_CREATIVE_FREEDOM_PRESET_CREATIVE.md": ["creative/creative.md"],
    "role_12_SYSTEM_PROMPT_SOURCE_EVIDENCE_AGENT.md": ["source_evidence_agent.md"],
    "role_13_SYSTEM_PROMPT_EVENT_STATE_INFERENCE_AGENT.md": ["event_state_inference_agent.md"],
    "role_14_SYSTEM_PROMPT_SCENE_CINEMATOGRAPHY_DIRECTOR.md": ["scene_cinematography_director.md"],
    "role_15_SYSTEM_PROMPT_COVERAGE_PLANNER.md": ["coverage_planner.md"],
    "role_16_SYSTEM_PROMPT_REP_TEXTUAL_SENSITIVITY_AGGREGATOR.md": ["rep_textual_aggregator.md"],
    "role_17_SYSTEM_PROMPT_CONTINUITY_REPAIR_AGENT.md": ["continuity_repair_agent.md"],
    "role_18_SYSTEM_PROMPT_HERMETIC_PROMPT_PROJECTOR.md": ["prompt_projector.md"],
    "role_19_SYSTEM_PROMPT_PROJECT_CONTRACT_RESOLVER.md": ["project_contract_resolver.md"],
    "role_20_SYSTEM_PROMPT_NARRATIVE_SCOPE_PLANNER.md": ["scope_planner.md"],
    "role_21_SYSTEM_PROMPT_SCOPE_RECONCILER.md": ["scope_reconciler.md"],
}


def main() -> None:
    written = []
    for src_name, dests in MAP.items():
        src = EXTRACT / src_name
        if not src.is_file():
            raise SystemExit(f"missing extract {src}")
        text = src.read_text(encoding="utf-8")
        # Normalize Windows newlines; keep content exact otherwise
        if not text.endswith("\n"):
            text += "\n"
        for dest_rel in dests:
            dest = PROMPTS / dest_rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(text, encoding="utf-8", newline="\n")
            written.append(dest_rel)

    # Provenance note (not a runtime prompt)
    note = PROMPTS / "README_PROMPTS.md"
    note.write_text(
        "\n".join(
            [
                "# Agent prompts — product authority",
                "",
                "These role prompts are installed **verbatim** from `Story Atom (3).mmap`",
                "(SYSTEM PROMPT topics extracted under `docs/v1.2/mmap-prompt-extract/`).",
                "",
                "Do not rewrite for implementation convenience. If runtime schemas or wire",
                "shapes diverge from the map, fix the code/adapters or record an explicit",
                "conflict — do not silently edit the northstar prompt text.",
                "",
                "Install script: `scripts/_install_mmap_prompts.py`",
                "",
                "Installed files:",
                *[f"- `{p}`" for p in written],
                "",
            ]
        ),
        encoding="utf-8",
    )
    print("installed", len(written), "prompt files")
    for p in written:
        print(" ", p)


if __name__ == "__main__":
    main()
