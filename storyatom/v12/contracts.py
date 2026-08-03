"""Immutable v1.2 project-contract compiler."""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from typing import Any

from storyatom.v12.scope import compile_scope


PERMISSION_KEYS = (
    "descriptive_inference", "environmental_expansion", "character_depth_expansion",
    "dialogue_polish", "dialogue_invention", "connective_action", "new_scenes",
    "new_characters", "new_locations", "event_reordering", "theme_amplification",
    "plot_outcome_changes", "visual_stylization",
)

CREATIVE_BUNDLES: dict[str, dict[str, str]] = {
    "strict": dict(zip(PERMISSION_KEYS, ("limited", "limited", "limited", "forbidden", "forbidden", "limited", "forbidden", "forbidden", "forbidden", "forbidden", "limited", "forbidden", "source_faithful"), strict=True)),
    "balanced": dict(zip(PERMISSION_KEYS, ("allowed", "allowed", "allowed", "allowed", "limited", "allowed", "limited", "forbidden", "limited", "limited", "allowed", "forbidden", "interpretive"), strict=True)),
    "creative": dict(zip(PERMISSION_KEYS, ("allowed", "allowed", "allowed", "allowed", "allowed", "allowed", "allowed", "allowed", "allowed", "allowed", "allowed", "allowed", "transformative"), strict=True)),
}


def stable_hash(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def compile_creative_policy(preset: str, *, overrides: dict[str, str] | None = None, mandatory_anchor_ids: list[str] | None = None, locks: dict[str, Any] | None = None) -> dict[str, Any]:
    preset = preset.strip().lower()
    if preset not in CREATIVE_BUNDLES:
        raise ValueError("creative_freedom must be strict, balanced, or creative")
    permissions = deepcopy(CREATIVE_BUNDLES[preset])
    custom = False
    allowed = {"forbidden", "limited", "allowed", "review_required"}
    for key, value in (overrides or {}).items():
        if key not in permissions:
            raise ValueError(f"Unknown creative permission {key!r}")
        if key == "visual_stylization":
            if value not in {"source_faithful", "interpretive", "transformative"}:
                raise ValueError("Invalid visual_stylization override")
        elif value not in allowed:
            raise ValueError(f"Invalid creative permission value {value!r}")
        if permissions[key] != value:
            permissions[key] = value
            custom = True
    return {"schema_version": "1.2", "preset": preset, "customized": custom, "permissions": permissions, "mandatory_anchor_ids": sorted(set(mandatory_anchor_ids or [])), "locks": deepcopy(locks or {})}


def compile_project_contract(project_id: str, *, project_mode: str = "extraction", creative_freedom: str = "balanced", creative_overrides: dict[str, str] | None = None, mandatory_anchor_ids: list[str] | None = None, locks: dict[str, Any] | None = None, scope: dict[str, Any] | None = None) -> dict[str, Any]:
    if project_mode not in {"extraction", "adaptation", "original_authoring"}:
        raise ValueError("project_mode must be extraction, adaptation, or original_authoring")
    creative = compile_creative_policy(creative_freedom, overrides=creative_overrides, mandatory_anchor_ids=mandatory_anchor_ids, locks=locks)
    scope_contract, scope_plan, budget = compile_scope(scope)
    scope_plan["selected_anchor_ids"] = list(creative["mandatory_anchor_ids"])
    body = {"schema_version": "1.2", "producer_version": "storyatom-v1.2", "contract_revision": 1, "project_id": project_id, "project_mode": project_mode, "creative_freedom": creative_freedom, "creative_policy": creative, "scope_contract": scope_contract, "scope_plan": scope_plan, "budget_ledger": budget, "mandatory_anchor_ids": creative["mandatory_anchor_ids"], "locks": creative["locks"]}
    body["contract_hash"] = stable_hash(body)
    return body


def authorize_creative_change(policy: dict[str, Any], permission: str, *, affected_ids: list[str] | None = None, lock_paths: list[str] | None = None) -> dict[str, Any]:
    """Resolve preset, explicit locks, and mandatory-anchor supremacy."""
    if permission not in policy.get("permissions", {}):
        raise ValueError(f"Unknown creative permission {permission!r}")
    affected = set(affected_ids or [])
    protected = affected.intersection(policy.get("mandatory_anchor_ids") or [])
    if protected:
        return {"allowed": False, "decision": "forbidden", "reason": "mandatory_anchor", "protected_ids": sorted(protected)}
    locks = policy.get("locks") or {}
    touched_locks = [path for path in (lock_paths or []) if path in locks]
    if touched_locks:
        return {"allowed": False, "decision": "forbidden", "reason": "explicit_lock", "lock_paths": sorted(touched_locks)}
    decision = policy["permissions"][permission]
    return {"allowed": decision == "allowed", "decision": decision, "reason": "creative_policy"}


def invalidation_for_change(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    if old.get("contract_hash") == new.get("contract_hash"):
        return []
    affected: set[str] = {"package", "manifest"}
    if old.get("creative_policy") != new.get("creative_policy") or old.get("project_mode") != new.get("project_mode"):
        affected.update({"evidence", "canon", "scene", "state", "coverage", "frame", "rep", "prompt"})
    if old.get("scope_contract") != new.get("scope_contract"):
        affected.update({"scope", "scene", "coverage", "frame", "rep", "prompt"})
    return [name for name in ("evidence", "canon", "scope", "scene", "state", "coverage", "frame", "rep", "prompt", "package", "manifest") if name in affected]


def revise_project_contract(project: Any, candidate: dict[str, Any]) -> list[str]:
    """Install a new immutable revision and mark only dependent artifacts stale."""
    old = project.read_json("graph/project_contract.json")
    semantic_old = {key: value for key, value in old.items() if key not in {"contract_hash", "contract_revision"}}
    semantic_candidate = {key: value for key, value in candidate.items() if key not in {"contract_hash", "contract_revision"}}
    if semantic_old == semantic_candidate:
        return []
    new = deepcopy(candidate)
    new["contract_revision"] = int(old.get("contract_revision", 1)) + 1
    new.pop("contract_hash", None)
    new["contract_hash"] = stable_hash(new)
    affected = invalidation_for_change(old, new)
    if not affected:
        return []
    project.write_json(f"graph/contracts/{old['contract_hash']}.json", old)
    project.write_json("graph/project_contract.json", new)
    project.write_json("graph/invalidation.json", {"schema_version": "1.2", "from_contract_hash": old["contract_hash"], "to_contract_hash": new["contract_hash"], "invalidated_phases": affected})
    project.update_status(project_contract_hash=new["contract_hash"], invalidated_phases=affected, package_publication={"allowed": False, "schema_version": "1.2", "reason": "project_contract_changed"})
    return affected
