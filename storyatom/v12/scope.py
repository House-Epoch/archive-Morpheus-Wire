"""Deterministic v1.2 scope compilation and reconciliation primitives."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from storyatom.v12.findings import ContractError, Finding


DELIVERABLES: dict[str, dict[str, Any]] = {
    "trailer": {
        "medium": "cinematic_storyboard", "unit": "seconds", "target": 90,
        "hard_min": 75, "hard_max": 105, "selected_moments": [8, 16], "frames": [18, 32],
        "dialogue_fragments": [3, 8],
        "structure": ["hook", "world_character_promise", "escalation", "climax_montage", "final_button_title"],
        "withhold_resolution": True,
    },
    "cinematic_sequence": {
        "medium": "cinematic_storyboard", "unit": "seconds", "target": None,
        "hard_min": 1, "hard_max": None,
        "structure": ["selected_contiguous_or_thematic_sequence"], "requires_explicit_target": True,
    },
    "short_film": {
        "medium": "cinematic_storyboard", "unit": "minutes", "target": 12,
        "hard_min": 5, "hard_max": 20, "scenes": [4, 12],
        "structure": ["setup", "escalation", "climax", "resolution"], "complete_central_arc": True,
    },
    "episode": {
        "medium": "cinematic_storyboard", "unit": "minutes", "target": 30,
        "allowed_targets": [22, 30, 45, 60], "hard_min": 22, "hard_max": 60,
        "structure": ["teaser_or_cold_open", "acts_or_sequences", "climax", "resolution", "optional_tag"],
    },
    "feature_film": {
        "medium": "cinematic_storyboard", "unit": "minutes", "target": 100,
        "hard_min": 80, "hard_max": 130,
        "structure": ["primary_arc", "declared_secondary_arcs", "act_sequence_allocation", "long_range_setup_payoff"],
    },
    "comic_issue": {
        "medium": "comic", "unit": "pages", "target": 24,
        "hard_min": 20, "hard_max": 28, "panels_per_standard_page": [3, 7],
        "structure": ["opening_image", "progression", "page_turn_reveals", "issue_climax", "closing_hook"],
        "exact_balloon_metadata": True, "art_prompt_excludes_text": True,
    },
    "short_story": {
        "medium": "prose", "unit": "words", "target": 5000,
        "hard_min": 1500, "hard_max": 10000,
        "structure": ["viewpoint", "tense", "section_progression", "complete_central_arc"],
        "primary_measure": "words", "cinematic_projection_optional": True,
    },
}

PHASE_WEIGHTS = {
    "trailer": {"evidence": 8, "canon": 12, "scene": 10, "state": 10, "coverage": 16, "frame": 22, "rep": 8, "prompt": 10, "package": 4},
    "comic_issue": {"evidence": 8, "canon": 13, "scene": 12, "state": 9, "coverage": 20, "frame": 15, "rep": 5, "prompt": 14, "package": 4},
    "short_story": {"evidence": 12, "canon": 20, "scene": 18, "state": 12, "coverage": 5, "frame": 3, "rep": 2, "prompt": 22, "package": 6},
    "default": {"evidence": 10, "canon": 16, "scene": 14, "state": 12, "coverage": 14, "frame": 16, "rep": 6, "prompt": 8, "package": 4},
}

LEGACY_DELIVERABLES = {
    "full-feature": "feature_film", "feature-length": "feature_film",
    "short-film": "short_film", "comic": "comic_issue",
}


def canonical_deliverable(value: str) -> str:
    key = (value or "").strip().lower().replace(" ", "_")
    key = LEGACY_DELIVERABLES.get(key, key.replace("-", "_"))
    if key not in DELIVERABLES:
        raise ValueError(f"Unsupported deliverable {value!r}; expected one of {sorted(DELIVERABLES)}")
    return key


def compile_scope(config: dict[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Compile orthogonal user scope into a contract, selection plan, and budget."""
    raw = deepcopy(config or {})
    deliverable = canonical_deliverable(str(raw.get("deliverable") or raw.get("scope") or "feature_film"))
    preset = deepcopy(DELIVERABLES[deliverable])
    target = deepcopy(raw.get("target_length"))
    if target is None:
        if preset.get("requires_explicit_target"):
            raise ValueError("cinematic_sequence requires target_length with value and unit")
        target = {"value": preset["target"], "unit": preset["unit"]}
    if not isinstance(target, dict) or not isinstance(target.get("value"), (int, float)) or not target.get("unit"):
        raise ValueError("target_length must be {value: number, unit: string}")
    if target["unit"] != preset["unit"]:
        raise ValueError(f"{deliverable} target_length unit must be {preset['unit']!r}, not {target['unit']!r}")
    if target["value"] <= 0:
        raise ValueError("target_length.value must be positive")
    if deliverable == "episode" and target["value"] not in preset["allowed_targets"]:
        raise ValueError(f"episode target must be one of {preset['allowed_targets']} minutes")

    contract = {
        "schema_version": "1.2",
        "narrative_span": raw.get("narrative_span", "complete_source"),
        "deliverable": deliverable,
        "medium": raw.get("medium", preset["medium"]),
        "target_length": target,
        "story_density": raw.get("story_density", raw.get("density", "standard")),
        "event_granularity": raw.get("event_granularity", "standard"),
        "coverage_density": raw.get("coverage_density", "standard"),
        "dialogue_coverage": raw.get("dialogue_coverage", "speaker_and_reaction"),
        # Structural planning budget only (graph/frame units). Money is never
        # estimated here — Story Atom prices only measured LLM usage.
        "generation_budget": deepcopy(raw.get("generation_budget") or {"nodes": 1000}),
        "review_mode": raw.get("review_mode", "automatic"),
        "grammar": preset,
    }
    allowed = {
        "narrative_span": {"excerpt", "selected_arc", "complete_source", "original_plan"},
        "story_density": {"sparse", "standard", "dense", "custom"},
        "event_granularity": {"anchor_only", "standard", "detailed"},
        "coverage_density": {"keyframes", "standard", "dense", "custom"},
        "dialogue_coverage": {"minimal", "speaker_only", "speaker_and_reaction", "exhaustive"},
        "review_mode": {"automatic", "phase_checkpoints", "user_selection"},
    }
    for field, values in allowed.items():
        if contract[field] not in values:
            raise ValueError(f"Invalid {field}={contract[field]!r}; expected one of {sorted(values)}")
    if contract["medium"] not in {"cinematic_storyboard", "animation_board", "live_action_board", "comic", "video", "prose"}:
        raise ValueError("Invalid medium")
    budget_in = contract["generation_budget"]
    if not isinstance(budget_in, dict) or not isinstance(budget_in.get("nodes"), (int, float)) or budget_in["nodes"] < 0:
        raise ValueError("generation_budget requires non-negative nodes (structural planning only)")
    # Strip non-LLM cost/render estimates if a caller still supplies them.
    contract["generation_budget"] = {"nodes": int(budget_in["nodes"])}

    selection = {
        "schema_version": "1.2", "deliverable": deliverable,
        "narrative_span": contract["narrative_span"], "selected_anchor_ids": [],
        "selected_moment_ids": [], "omitted_content": [],
        "structural_sections": list(preset["structure"]),
        "withhold_resolution": bool(preset.get("withhold_resolution", False)),
        "planning_targets": {
            "selected_moments": preset.get("selected_moments"),
            "frames": preset.get("frames"),
            "scenes": preset.get("scenes"),
            "pages": preset.get("target") if preset.get("unit") == "pages" else None,
            "words": preset.get("target") if preset.get("unit") == "words" else None,
            "dialogue_fragments": preset.get("dialogue_fragments"),
        },
    }
    nodes = int(contract["generation_budget"].get("nodes", 1000))
    weights = PHASE_WEIGHTS.get(deliverable, PHASE_WEIGHTS["default"])
    allocations: dict[str, dict[str, Any]] = {}
    assigned = 0
    names = list(weights)
    for index, name in enumerate(names):
        amount = nodes - assigned if index == len(names) - 1 else nodes * weights[name] // 100
        assigned += amount
        allocations[name] = {"allocated": amount, "consumed": 0, "unit": "nodes"}
    budget = {
        "schema_version": "1.2", "total": nodes, "unit": "nodes", "allocations": allocations,
        "remaining": nodes, "transfers": [], "expansion_requests": [],
    }
    return contract, selection, budget


def compile_narrative_selection(scope_contract: dict[str, Any], candidates: list[dict[str, Any]], *, mandatory_anchor_ids: list[str] | None = None) -> dict[str, Any]:
    """Select source moments deterministically and record every omission reason."""
    anchors = set(mandatory_anchor_ids or [])
    ordered = sorted(candidates, key=lambda row: (-int(row.get("priority", 0)), int(row.get("order", 0)), str(row.get("id"))))
    candidate_ids = {row["id"] for row in ordered}
    missing_anchors = anchors - candidate_ids
    if missing_anchors:
        raise ValueError(f"Mandatory anchors do not resolve in narrative candidates: {sorted(missing_anchors)}")
    grammar = scope_contract["grammar"]
    range_target = grammar.get("selected_moments")
    if range_target:
        limit = range_target[1]
    elif scope_contract["deliverable"] == "comic_issue":
        limit = min(len(ordered), int(scope_contract["target_length"]["value"]) * 2)
    elif scope_contract["story_density"] == "sparse":
        limit = max(len(anchors), max(1, len(ordered) // 2))
    else:
        limit = len(ordered)
    if len(anchors) > limit:
        raise ValueError("Mandatory anchors exceed the selection allocation; approved budget expansion is required")
    eligible = ordered
    resolution_ids = {row["id"] for row in ordered if row.get("is_resolution") or row.get("structural_role") == "resolution"}
    if grammar.get("withhold_resolution"):
        eligible = [row for row in ordered if row["id"] not in resolution_ids or row["id"] in anchors]
    selected_ids = {row["id"] for row in eligible[:limit]} | anchors
    if grammar.get("complete_central_arc") and resolution_ids and not selected_ids.intersection(resolution_ids):
        chosen_resolution = next(row["id"] for row in ordered if row["id"] in resolution_ids)
        replaceable = next((row["id"] for row in reversed(ordered) if row["id"] in selected_ids and row["id"] not in anchors), None)
        if replaceable and len(selected_ids) >= limit:
            selected_ids.remove(replaceable)
        selected_ids.add(chosen_resolution)
    selected = [row["id"] for row in ordered if row["id"] in selected_ids]
    omitted = [{"id": row["id"], "reason": "trailer_withholds_resolution" if grammar.get("withhold_resolution") and row["id"] in resolution_ids else "deliverable_selection_limit", "priority": row.get("priority", 0)} for row in ordered if row["id"] not in selected_ids]
    return {"schema_version": "1.2", "deliverable": scope_contract["deliverable"], "narrative_span": scope_contract["narrative_span"], "selected_anchor_ids": sorted(anchors), "selected_moment_ids": selected, "omitted_content": omitted, "structural_sections": list(grammar["structure"]), "withhold_resolution": bool(grammar.get("withhold_resolution", False)), "planning_targets": deepcopy((compile_scope({"deliverable": scope_contract["deliverable"], "target_length": scope_contract["target_length"]})[1])["planning_targets"])}


def require_selected_entity_fidelity(selected: list[dict[str, Any]], entity_bible: dict[str, Any]) -> None:
    required = {entity_id for row in selected for entity_id in row.get("entity_ids", [])}
    available = set(entity_bible)
    missing = required - available
    if missing:
        raise ValueError(f"Selected content lacks full entity-bible entries: {sorted(missing)}")


def estimate_scope(contract: dict[str, Any], *, counts: dict[str, int]) -> dict[str, Any]:
    """Return deterministic medium-specific estimates from accepted node counts."""
    unit = contract["target_length"]["unit"]
    if unit in {"seconds", "minutes"}:
        seconds = counts.get("dialogue_words", 0) / 2.5 + counts.get("action_units", 0) * 3 + counts.get("holds", 0) * 1.5 + counts.get("transitions", 0) * 2 + counts.get("titles", 0) * 2
        value = seconds if unit == "seconds" else seconds / 60
    elif unit == "pages":
        value = max(counts.get("pages", 0), (counts.get("panels", 0) + 4) // 5)
    else:
        value = counts.get("words", 0)
    return {"unit": unit, "estimated": value, "target": contract["target_length"]["value"]}


def validate_scope_estimate(contract: dict[str, Any], estimate: dict[str, Any]) -> list[Finding]:
    grammar = contract["grammar"]
    value = estimate["estimated"]
    findings: list[Finding] = []
    for bound, code in (("hard_min", "SCOPE_UNDER_MINIMUM"), ("hard_max", "SCOPE_OVER_MAXIMUM")):
        limit = grammar.get(bound)
        violated = limit is not None and (value < limit if bound == "hard_min" else value > limit)
        if violated:
            findings.append(Finding(severity="error", code=code, phase_owner="scope", path="$.scope_estimate", affected_ids=(), evidence={"estimate": estimate, "limit": limit}, repair_route="scope", message=f"Estimated {value} violates {bound} {limit}"))
    return findings


def reconcile_scope(contract: dict[str, Any], estimate: dict[str, Any], *, removable: dict[str, list[str]], restorable: dict[str, list[str]]) -> dict[str, Any]:
    """Produce ordered, purposeful reconciliation actions; never truncate/fill blindly."""
    target = contract["target_length"]["value"]
    value = estimate["estimated"]
    actions: list[dict[str, Any]] = []
    if value > target:
        order = (("redundant_frames", "remove_redundant_frame"), ("compatible_slots", "combine_compatible_slots"), ("nonessential_reactions", "compress_nonessential_reaction"), ("minor_events", "combine_minor_events"), ("low_priority_beats", "remove_low_priority_beat"), ("low_priority_scenes", "remove_low_priority_scene"))
        for key, action in order:
            for node_id in removable.get(key, []):
                actions.append({"action": action, "target_id": node_id, "reason": "ordered_over_budget_reconciliation"})
    elif value < target:
        order = (("required_moments", "restore_required_moment"), ("causes_reactions_consequences", "restore_causal_context"), ("geography_transitions", "strengthen_geography_transition"), ("dialogue_coverage", "expand_important_dialogue_coverage"), ("purposeful_atmosphere", "add_purposeful_atmosphere"))
        for key, action in order:
            for node_id in restorable.get(key, []):
                actions.append({"action": action, "target_id": node_id, "reason": "ordered_under_budget_reconciliation"})
    return {"schema_version": "1.2", "estimate": deepcopy(estimate), "target": target, "actions": actions, "filler_allowed": False}
