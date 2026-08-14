"""Phase-scoped prompt assembly for the named-agent ensemble."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from pipeline.ensemble.contracts import schema_for


PROMPT_ROOT = Path(__file__).resolve().parents[2] / "agent_prompts"

ROLE_CONTRACTS: dict[str, tuple[str, str, str]] = {
    # role module, per-call directive, response contract
    "world": ("roles/world.md", "phase1/world.md", "world_schema"),
    "story": ("roles/story.md", "phase1/story.md", "story_schema"),
    "scene": ("roles/scene.md", "phase1/scene.md", "scene_schema"),
    "cast": ("roles/cast.md", "phase1/cast.md", "cast_schema"),
    "prop": ("roles/prop.md", "phase2/prop.md", "prop_schema"),
    "spatial": ("roles/spatial.md", "phase2/spatial_build.md", "spatial_3d_location_schema"),
    "beat": ("roles/beat.md", "phase3/beat.md", "beat_schema"),
    "spatial_act": ("roles/spatial_act.md", "phase3/act_operation.md", "spatial_act_schema"),
    "frame_validator": ("roles/frame_validator.md", "phase4/frame_validator.md", "frame_validator_schema"),
    "trailer_cut": ("roles/trailer_cut.md", "phase5/trailer_cut.md", "trailer_cut_schema"),
    "page_batch": ("roles/page_batch.md", "phase5/page_batch.md", "page_batch_schema"),
}

ROLE_SEMANTICS: dict[str, str] = {
    "world": "shared/D_schema_semantics/world.md",
    "story": "shared/D_schema_semantics/story.md",
    "scene": "shared/D_schema_semantics/scene.md",
    "cast": "shared/D_schema_semantics/cast.md",
    "prop": "shared/D_schema_semantics/prop.md",
    "spatial": "shared/D_schema_semantics/spatial.md",
    "beat": "shared/D_schema_semantics/beat.md",
    "spatial_act": "shared/D_schema_semantics/spatial_act.md",
    "frame_validator": "shared/D_schema_semantics/frame_validator.md",
    "trailer_cut": "shared/D_schema_semantics/trailer_cut.md",
    "page_batch": "shared/D_schema_semantics/page_batch.md",
}


@dataclass(frozen=True, slots=True)
class PromptStack:
    role: str
    contract_name: str
    role_path: str
    directive_path: str
    system_prompt: str
    context_preamble: str
    directive: str
    schema: dict[str, Any]
    stack_hash: str
    source_paths: tuple[str, ...]
    source_hashes: dict[str, str]


@lru_cache(maxsize=128)
def _read(relative: str) -> str:
    return (PROMPT_ROOT / relative).read_text(encoding="utf-8").strip()


def _hash(parts: list[str]) -> str:
    digest = hashlib.sha256()
    for part in parts:
        digest.update(part.encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()


def read_prompt_module(relative: str) -> str:
    """Read one editable v0.2.1 prompt module from the central prompt root."""
    return _read(relative)


def prompt_module_hash(relative: str) -> str:
    """Return the runtime SHA-256 for one central prompt module."""
    return _hash([_read(relative)])


def assemble_prompt_stack(
    role: str,
    *,
    scope: str,
    creativity: str,
    media_style: str,
    media_style_prefix: str,
) -> PromptStack:
    if role not in ROLE_CONTRACTS:
        raise KeyError(f"unknown ensemble role: {role}")
    role_path, directive_path, contract_name = ROLE_CONTRACTS[role]
    semantic_path = ROLE_SEMANTICS[role]
    # Story Atom owns the short-form density contract. The downstream ensemble
    # uses the film directives for both video forms.
    scope_key = "film" if scope in {"short_story", "music_video"} else scope
    if scope_key not in {"film", "comic", "trailer"}:
        scope_key = "film"
    if creativity not in {"strict", "balanced", "creative"}:
        creativity = "balanced"

    schema = schema_for(contract_name)
    schema_block = (
        "MODULE D — RESPONSE CONTRACT (JSON Schema):\n"
        + json.dumps(schema, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    )
    style = _read("shared/E_style.md").format(
        media_style=media_style,
        media_style_prefix=media_style_prefix,
    )
    general_paths = [
        f"shared/A_scope/{scope_key}.md",
        f"shared/B_fidelity/{creativity}.md",
        "shared/C_rationality.md",
    ]
    role_quality_path = "shared/H_role_quality.md"
    core = [
        _read(general_paths[0]),
        _read(role_path),
        *(_read(path) for path in general_paths[1:]),
        "MODULE D1 — FIELD SEMANTICS:\n" + _read(semantic_path),
        _read(role_quality_path),
        schema_block,
        style,
    ]
    source_paths = [
        general_paths[0],
        role_path,
        *general_paths[1:],
        semantic_path,
        role_quality_path,
        "shared/E_style.md",
        "shared/F_context.md",
        directive_path,
    ]
    if role == "spatial":
        # The compact role directive gives the agent its production mandate.
        # Append the vendored executable BUILD artifact last so the model sees
        # the actual grammar/catalog reception at the end of the system stack;
        # the role directive and response schema still constrain the JSON
        # envelope and the BUILD-only subset.
        build_agent_prompt = "spatial3d/BUILD_AGENT.prompt.txt"
        build_syntax_reference = "spatial3d/BUILD.prompt.txt"
        parts = [*core, _read(build_agent_prompt), _read(build_syntax_reference)]
        source_paths.extend([build_agent_prompt, build_syntax_reference])
    elif role in {"beat", "spatial_act"}:
        override_path = "phase3/act_override.md"
        parts = [
            *core,
            _read("spatial3d/ACTS.prompt.txt"),
            _read(override_path),
        ]
        source_paths = [*source_paths, "spatial3d/ACTS.prompt.txt", override_path]
    else:
        parts = core
    system_prompt = "\n\n".join(parts)
    context_preamble = _read("shared/F_context.md")
    directive = _read(directive_path)
    stack_hash = _hash(
        [
            system_prompt,
            context_preamble,
            directive,
            json.dumps(schema, sort_keys=True, separators=(",", ":")),
        ]
    )
    return PromptStack(
        role=role,
        contract_name=contract_name,
        role_path=role_path,
        directive_path=directive_path,
        system_prompt=system_prompt,
        context_preamble=context_preamble,
        directive=directive,
        schema=schema,
        stack_hash=stack_hash,
        source_paths=tuple(source_paths),
        source_hashes={path: _hash([_read(path)]) for path in source_paths},
    )


__all__ = [
    "PROMPT_ROOT",
    "PromptStack",
    "ROLE_CONTRACTS",
    "ROLE_SEMANTICS",
    "assemble_prompt_stack",
    "prompt_module_hash",
    "read_prompt_module",
]
