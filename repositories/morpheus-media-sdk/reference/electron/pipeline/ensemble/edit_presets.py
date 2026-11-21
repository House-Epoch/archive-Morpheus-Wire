"""Canonical edit/replace prompt presets for the Morpheus edit tree.

Prompt text lives as editable modules under
``agent_prompts/shared/R_templates`` and is loaded through the same
``read_prompt_module``/``prompt_module_hash`` machinery as every other
prompt, so preset text is evidence-hashable. ``render_preset`` performs
strict placeholder validation — a preset either renders exactly or fails
loudly; callers never ship half-substituted prompts to a paid provider.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from pipeline.ensemble.prompt_stack import prompt_module_hash, read_prompt_module


_PLACEHOLDER_PATTERN = re.compile(r"\{([a-z_][a-z0-9_]*)\}")


@dataclass(frozen=True, slots=True)
class EditPreset:
    preset_id: str
    mode: Literal["edit", "replace"]
    scope: Literal["entity_base", "entity_state", "frame"]
    template_path: str
    placeholders: tuple[str, ...]
    requires_reference: bool


EDIT_PRESETS: dict[str, EditPreset] = {
    preset.preset_id: preset
    for preset in (
        EditPreset(
            preset_id="replace_entity",
            mode="replace",
            scope="frame",
            template_path="shared/R_templates/edit_replace_entity.md",
            placeholders=("prior_description", "entity_name"),
            requires_reference=True,
        ),
        EditPreset(
            preset_id="edit_textual_difference",
            mode="edit",
            scope="frame",
            template_path="shared/R_templates/edit_textual_difference.md",
            placeholders=("textual_difference",),
            requires_reference=False,
        ),
        EditPreset(
            preset_id="reframe_outpaint",
            mode="edit",
            scope="frame",
            template_path="shared/R_templates/reframe_outpaint.md",
            placeholders=(),
            requires_reference=False,
        ),
        EditPreset(
            preset_id="age_change",
            mode="edit",
            scope="entity_base",
            template_path="shared/R_templates/edit_age_change.md",
            placeholders=("age_of_life",),
            requires_reference=True,
        ),
        EditPreset(
            preset_id="outfit_change",
            mode="edit",
            scope="entity_state",
            template_path="shared/R_templates/edit_outfit_change.md",
            placeholders=(),
            requires_reference=True,
        ),
    )
}


def preset_catalogue() -> tuple[EditPreset, ...]:
    return tuple(EDIT_PRESETS.values())


def preset_template(preset_id: str) -> str:
    return read_prompt_module(_preset(preset_id).template_path)


def preset_hash(preset_id: str) -> str:
    return prompt_module_hash(_preset(preset_id).template_path)


def _preset(preset_id: str) -> EditPreset:
    preset = EDIT_PRESETS.get(str(preset_id))
    if preset is None:
        raise KeyError(f"unknown edit preset: {preset_id!r}")
    return preset


def render_preset(preset_id: str, **values: str) -> str:
    """Render one preset with strict placeholder validation.

    Every declared placeholder must be supplied non-empty; undeclared values
    are rejected; the template must not declare placeholders outside the
    preset contract (guards against template edits drifting from the code).
    """
    preset = _preset(preset_id)
    declared = set(preset.placeholders)
    supplied = {key: str(value) for key, value in values.items()}
    missing = sorted(
        name for name in declared if not str(supplied.get(name, "")).strip()
    )
    if missing:
        raise ValueError(
            f"preset {preset.preset_id} is missing placeholder values: {', '.join(missing)}"
        )
    extra = sorted(set(supplied) - declared)
    if extra:
        raise ValueError(
            f"preset {preset.preset_id} received undeclared placeholders: {', '.join(extra)}"
        )
    template = read_prompt_module(preset.template_path)
    in_template = set(_PLACEHOLDER_PATTERN.findall(template))
    if in_template != declared:
        raise ValueError(
            f"preset {preset.preset_id} template placeholders {sorted(in_template)} "
            f"drifted from the declared contract {sorted(declared)}"
        )
    rendered = template
    for name in preset.placeholders:
        rendered = rendered.replace("{" + name + "}", supplied[name])
    return rendered.strip()


def humanize_age_of_life(value: str) -> str:
    """Turn an age cid or label into the life-stage slot the preset needs.

    ``age_aqiao_child`` must not ship as the slot — that is an id, and the
    age-change preset then asks for a different person named after the node.
    """
    raw = str(value or "").strip()
    if not raw or raw.lower() in {"default", "base"}:
        return ""
    token = raw[4:] if raw.lower().startswith("age_") else raw
    parts = [part for part in token.replace("-", "_").split("_") if part]
    if not parts:
        return raw.replace("_", " ")
    last = parts[-1]
    if last.lower() in {
        "child",
        "adult",
        "teen",
        "infant",
        "elder",
        "senior",
        "youth",
        "baby",
    }:
        return last.lower()
    if last[:1].isdigit() or raw != token:
        return last.replace("_", " ")
    return " ".join(parts)


def age_of_life_label(age: object | None) -> str:
    """Human slot for the age-change preset: ``College (19)``."""
    if age is None:
        return "this age of life"
    if isinstance(age, dict):
        label = str(
            age.get("label")
            or age.get("stage")
            or age.get("name")
            or age.get("band")
            or ""
        ).strip()
        years = str(age.get("years") or "").strip()
        cid = str(age.get("source_age_id") or age.get("age_id") or age.get("cid") or "").strip()
    else:
        label = str(
            getattr(age, "label", "")
            or getattr(age, "stage", "")
            or getattr(age, "name", "")
            or getattr(age, "band", "")
            or ""
        ).strip()
        years = str(getattr(age, "years", "") or "").strip()
        cid = str(
            getattr(age, "source_age_id", "")
            or getattr(age, "age_id", "")
            or getattr(age, "cid", "")
            or ""
        ).strip()
    slot = humanize_age_of_life(label) or humanize_age_of_life(cid)
    if slot and years:
        return f"{slot} ({years})"
    return slot or years or "this age of life"


def age_change_prompt(age_of_life: str) -> str:
    """The identity-lock age-change preset, with the life-stage filled in."""
    slot = str(age_of_life or "").strip() or "this age of life"
    return render_preset("age_change", age_of_life=slot)


def outfit_change_prompt() -> str:
    """The identity-lock outfit-change preset for a state plate."""
    return render_preset("outfit_change")


__all__ = [
    "EDIT_PRESETS",
    "EditPreset",
    "age_change_prompt",
    "age_of_life_label",
    "humanize_age_of_life",
    "outfit_change_prompt",
    "preset_catalogue",
    "preset_hash",
    "preset_template",
    "render_preset",
]
