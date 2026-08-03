"""Evidence, creative-delta, and frozen-canon services shared by every project mode."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from storyatom.v12.contracts import authorize_creative_change, stable_hash


INFERENCE_KINDS = {"explicit", "implied", "invented"}
PROJECT_MODES = {"extraction", "adaptation", "original_authoring"}


def route_project_mode(project_mode: str, *, source_ids: list[str], original_brief: str | None = None) -> dict[str, Any]:
    """Route only the upstream authority path; all modes converge at frozen canon."""
    if project_mode not in PROJECT_MODES:
        raise ValueError("Unknown project mode")
    if project_mode in {"extraction", "adaptation"} and not source_ids:
        raise ValueError(f"{project_mode} mode requires source evidence")
    if project_mode == "original_authoring" and not (original_brief or source_ids):
        raise ValueError("original_authoring requires a brief or outline")
    upstream = {"extraction": "evidence_plus_permitted_inference", "adaptation": "evidence_plus_creative_deltas", "original_authoring": "brief_to_authored_deltas"}[project_mode]
    return {"schema_version": "1.2", "project_mode": project_mode, "upstream_route": upstream, "source_ids": list(source_ids), "brief_present": bool(original_brief), "downstream_boundary": "frozen_canon.v1.2"}


def _fact_map(value: Any, prefix: str, **provenance: Any) -> dict[str, dict[str, Any]]:
    """Attach provenance to every canonical leaf instead of only the root object."""
    if isinstance(value, dict):
        if not value:
            return {prefix: canonical_fact({}, **provenance)}
        out: dict[str, dict[str, Any]] = {}
        for key in sorted(value):
            out.update(_fact_map(value[key], f"{prefix}.{key}", **provenance))
        return out
    if isinstance(value, list):
        if not value:
            return {prefix: canonical_fact([], **provenance)}
        out = {}
        for index, item in enumerate(value):
            identity = item.get("id") if isinstance(item, dict) else None
            out.update(_fact_map(item, f"{prefix}[{identity or index}]", **provenance))
        return out
    return {prefix: canonical_fact(value, **provenance)}


def freeze_pipeline_canon(
    route: dict[str, Any],
    world: dict[str, Any],
    story: dict[str, Any],
    *,
    creative_policy: dict[str, Any] | None = None,
    prior_version: int = 0,
) -> dict[str, Any]:
    """Converge distinct mode inputs into an actual immutable canon artifact."""
    evidence = deepcopy(route.get("evidence") or [make_evidence(source_id, "project_source", {"source_id": source_id}, "Authoritative project source") for source_id in route.get("source_ids", [])])
    mode = route["project_mode"]
    deltas: list[dict[str, Any]] = []
    if mode in {"adaptation", "original_authoring"}:
        if creative_policy is None:
            raise ValueError(f"{mode} canon requires an explicit creative policy")
        permission = "connective_action" if mode == "adaptation" else "original_authoring"
        if mode == "original_authoring":
            proposed = {"id": "delta_original_brief_001", "schema_version": "1.2", "status": "proposed", "permission": permission, "changes": [{"path": "world", "op": "author"}, {"path": "story", "op": "author"}], "affected_ids": _canonical_ids(world, story), "policy_decision": {"allowed": True, "decision": "allowed", "reason": "original_authoring_mode"}, "lineage": []}
        else:
            proposed = propose_delta("delta_adaptation_001", permission, [{"path": "world", "op": "author"}, {"path": "story", "op": "author"}], creative_policy, affected_ids=_canonical_ids(world, story))
        if proposed["policy_decision"].get("allowed"):
            delta = decide_delta(proposed, "accepted", authority_id="project_contract", reason=f"accepted {mode} upstream route")
        else:
            delta = decide_delta(proposed, "rejected", authority_id="project_contract", reason="creative policy requires explicit review; no approval supplied")
        deltas.append(delta)
        evidence_ids = [row["id"] for row in evidence]
        if mode == "original_authoring":
            facts = {**_fact_map(world, "world", inference_kind="invented", confidence=1, creative_delta_id=delta["id"]), **_fact_map(story, "story", inference_kind="invented", confidence=1, creative_delta_id=delta["id"])}
        else:
            # Adaptation observations stay evidence-backed. The separate delta
            # records exactly what the policy authorized as authored change.
            facts = {**_fact_map(world, "world", evidence_ids=evidence_ids, inference_kind="implied", confidence=0.8), **_fact_map(story, "story", evidence_ids=evidence_ids, inference_kind="implied", confidence=0.8)}
            if delta["status"] == "accepted":
                facts[f"creative_delta.{delta['id']}.changes"] = canonical_fact(delta["changes"], evidence_ids=evidence_ids, inference_kind="invented", confidence=1, creative_delta_id=delta["id"])
    else:
        evidence_ids = [row["id"] for row in evidence]
        if not evidence_ids:
            raise ValueError("Source-backed canon requires evidence")
        facts = {
            **_fact_map(world, "world", evidence_ids=evidence_ids, inference_kind="explicit", confidence=1),
            **_fact_map(story, "story", evidence_ids=evidence_ids, inference_kind="explicit", confidence=1),
        }
    canon = freeze_canon(mode, facts, evidence, deltas, prior_version=prior_version, creative_policy=creative_policy)
    canon.update({"world": deepcopy(world), "story": deepcopy(story), "upstream_route": route["upstream_route"], "evidence": evidence, "creative_deltas": deltas})
    canon["canon_hash"] = stable_hash({k: v for k, v in canon.items() if k != "canon_hash"})
    return canon


def _canonical_ids(*documents: dict[str, Any]) -> list[str]:
    found: set[str] = set()
    pending: list[Any] = list(documents)
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            if isinstance(value.get("id"), str):
                found.add(value["id"])
            pending.extend(value.values())
        elif isinstance(value, list):
            pending.extend(value)
    return sorted(found)


def make_evidence(source_id: str, modality: str, coordinates: dict[str, Any], content: str, *, confidence: float = 1.0, ambiguity: str | None = None) -> dict[str, Any]:
    if not source_id or not content or not 0 <= confidence <= 1:
        raise ValueError("Evidence requires source_id, content, and confidence in [0,1]")
    body = {"source_id": source_id, "modality": modality, "coordinates": deepcopy(coordinates), "content": content, "confidence": confidence, "ambiguity": ambiguity}
    body["id"] = "evidence_" + stable_hash(body)[:16]
    return body


def canonical_fact(value: Any, *, evidence_ids: list[str] | None = None, inference_kind: str, confidence: float, assumptions: list[str] | None = None, alternatives: list[Any] | None = None, creative_delta_id: str | None = None) -> dict[str, Any]:
    if inference_kind not in INFERENCE_KINDS or not 0 <= confidence <= 1:
        raise ValueError("Invalid canonical provenance")
    evidence_ids = list(evidence_ids or [])
    if inference_kind == "explicit" and not evidence_ids:
        raise ValueError("Explicit fact requires evidence")
    if inference_kind == "invented" and not creative_delta_id:
        raise ValueError("Invented fact requires accepted creative_delta_id")
    return {"value": deepcopy(value), "provenance": {"evidence_ids": evidence_ids, "inference_kind": inference_kind, "confidence": confidence, "assumptions": list(assumptions or []), "alternatives": deepcopy(alternatives or []), "creative_delta_id": creative_delta_id}}


def propose_delta(delta_id: str, permission: str, changes: list[dict[str, Any]], policy: dict[str, Any], *, affected_ids: list[str]) -> dict[str, Any]:
    decision = authorize_creative_change(policy, permission, affected_ids=affected_ids)
    if decision["decision"] == "forbidden":
        raise ValueError(f"Creative delta forbidden: {decision['reason']}")
    return {"id": delta_id, "schema_version": "1.2", "status": "proposed", "permission": permission, "changes": deepcopy(changes), "affected_ids": list(affected_ids), "policy_decision": decision, "lineage": []}


def decide_delta(delta: dict[str, Any], decision: str, *, authority_id: str, reason: str) -> dict[str, Any]:
    if delta.get("status") != "proposed" or decision not in {"accepted", "rejected"} or not authority_id or not reason:
        raise ValueError("Only proposed deltas can be accepted/rejected with authority and reason")
    out = deepcopy(delta)
    out["status"] = decision
    out["decision"] = {"authority_id": authority_id, "reason": reason}
    return out


def supersede_delta(delta: dict[str, Any], *, replacement_delta_id: str, authority_id: str) -> dict[str, Any]:
    if delta.get("status") != "accepted":
        raise ValueError("Only accepted deltas can be superseded")
    out = deepcopy(delta)
    out["status"] = "superseded"
    out["superseded_by"] = replacement_delta_id
    out["lineage"].append({"authority_id": authority_id, "replacement_delta_id": replacement_delta_id})
    return out


def freeze_canon(project_mode: str, facts: dict[str, dict[str, Any]], evidence: list[dict[str, Any]], deltas: list[dict[str, Any]], *, prior_version: int = 0, creative_policy: dict[str, Any] | None = None) -> dict[str, Any]:
    if project_mode not in PROJECT_MODES:
        raise ValueError("Unknown project mode")
    evidence_ids: set[str] = set()
    for item in evidence:
        if not isinstance(item, dict) or not item.get("id") or not item.get("source_id") or not item.get("content"):
            raise ValueError("Canon evidence records must have stable identity, source, and content")
        if item["id"] in evidence_ids:
            raise ValueError(f"Duplicate evidence id {item['id']}")
        evidence_ids.add(item["id"])
    delta_ids: set[str] = set()
    accepted: dict[str, dict[str, Any]] = {}
    for item in deltas:
        if not isinstance(item, dict) or not item.get("id") or item.get("schema_version") != "1.2":
            raise ValueError("Creative deltas must be complete v1.2 lifecycle records")
        if item["id"] in delta_ids:
            raise ValueError(f"Duplicate creative delta id {item['id']}")
        delta_ids.add(item["id"])
        if item.get("status") == "accepted":
            policy_decision = item.get("policy_decision") or {}
            decision = item.get("decision") or {}
            if policy_decision.get("decision") == "forbidden" or not policy_decision.get("reason"):
                raise ValueError(f"Accepted delta {item['id']} lacks policy authority")
            if not decision.get("authority_id") or not decision.get("reason") or not isinstance(item.get("changes"), list):
                raise ValueError(f"Accepted delta {item['id']} lacks a recorded decision lifecycle")
            if item.get("permission") == "original_authoring":
                if project_mode != "original_authoring" or policy_decision.get("reason") != "original_authoring_mode" or not policy_decision.get("allowed"):
                    raise ValueError(f"Accepted delta {item['id']} lacks original-authoring authority")
            else:
                if creative_policy is None:
                    raise ValueError(f"Accepted delta {item['id']} cannot be re-authorized without creative policy")
                actual = authorize_creative_change(creative_policy, item.get("permission"), affected_ids=item.get("affected_ids") or [])
                if not actual.get("allowed") or actual.get("decision") != policy_decision.get("decision"):
                    raise ValueError(f"Accepted delta {item['id']} is not authorized by the active creative policy")
            accepted[item["id"]] = item
    for path, fact in facts.items():
        if not isinstance(fact, dict) or "value" not in fact or not isinstance(fact.get("provenance"), dict):
            raise ValueError(f"Fact {path} lacks canonical provenance")
        provenance = fact.get("provenance") or {}
        inference_kind = provenance.get("inference_kind")
        confidence = provenance.get("confidence")
        if inference_kind not in INFERENCE_KINDS or not isinstance(confidence, (int, float)) or isinstance(confidence, bool) or not 0 <= confidence <= 1:
            raise ValueError(f"Fact {path} has invalid inference provenance")
        missing = set(provenance.get("evidence_ids") or []) - evidence_ids
        if missing:
            raise ValueError(f"Fact {path} has dangling evidence: {sorted(missing)}")
        if inference_kind == "explicit" and not provenance.get("evidence_ids"):
            raise ValueError(f"Explicit fact {path} requires evidence")
        delta_id = provenance.get("creative_delta_id")
        if inference_kind == "invented" and delta_id not in accepted:
            raise ValueError(f"Fact {path} lacks an accepted creative delta")
        if project_mode == "extraction" and inference_kind == "invented":
            raise ValueError("Extraction mode cannot freeze invented canon")
    body = {"schema_version": "1.2", "project_mode": project_mode, "canon_version": prior_version + 1, "frozen": True, "facts": deepcopy(facts), "evidence_ids": sorted(evidence_ids), "accepted_delta_ids": sorted(accepted)}
    body["canon_hash"] = stable_hash(body)
    return body


def assert_canon_unchanged(frozen_canon: dict[str, Any], candidate: dict[str, Any]) -> None:
    if stable_hash(frozen_canon) != stable_hash(candidate):
        raise ValueError("Downstream cinematic phase attempted to mutate frozen canon")


def verify_frozen_canon(canon: dict[str, Any]) -> None:
    """Verify the persisted freeze seal before every downstream read."""
    if not isinstance(canon, dict) or not canon.get("frozen") or not canon.get("canon_hash"):
        raise ValueError("Canon artifact is not frozen and sealed")
    expected = stable_hash({key: value for key, value in canon.items() if key != "canon_hash"})
    if canon["canon_hash"] != expected:
        raise ValueError("Frozen canon hash mismatch; rebuild descendants from canon")


def install_frozen_canon(project: Any, candidate: dict[str, Any], dependency_index: dict[str, list[str]] | None = None) -> list[str]:
    """Persist a canon revision and invalidate actual dependent artifacts on change."""
    verify_frozen_canon(candidate)
    invalidated: list[str] = []
    if project.exists("graph/canon.json"):
        previous = project.read_json("graph/canon.json")
        verify_frozen_canon(previous)
        previous_semantic = {key: value for key, value in previous.items() if key not in {"canon_hash", "canon_version"}}
        candidate_semantic = {key: value for key, value in candidate.items() if key not in {"canon_hash", "canon_version"}}
        if stable_hash(previous_semantic) == stable_hash(candidate_semantic):
            return []
        previous_deltas = {row["id"]: row for row in previous.get("creative_deltas") or [] if row.get("status") == "accepted"}
        candidate_deltas = {row["id"]: row for row in candidate.get("creative_deltas") or [] if row.get("status") == "accepted"}
        changed_delta_ids = {delta_id for delta_id in set(previous_deltas) | set(candidate_deltas) if stable_hash(previous_deltas.get(delta_id)) != stable_hash(candidate_deltas.get(delta_id))}
        changed = sorted({node_id for delta_id in changed_delta_ids for node_id in (previous_deltas.get(delta_id, {}).get("affected_ids") or []) + (candidate_deltas.get(delta_id, {}).get("affected_ids") or [])})
        if not changed:
            changed = sorted({path.split("[")[1].split("]")[0] for path in set(previous.get("facts") or {}) | set(candidate.get("facts") or {}) if "[" in path and stable_hash((previous.get("facts") or {}).get(path)) != stable_hash((candidate.get("facts") or {}).get(path))}) or ["canon"]
        invalidated = invalidate_descendants(changed, dependency_index or {"canon": ["scenes", "beats", "state", "coverage", "frames", "rep", "prompts", "package"]})
        project.write_json(f"graph/canon_versions/v{previous['canon_version']}.json", previous)
        project.write_json("graph/canon_invalidation.json", {"schema_version": "1.2", "from_hash": previous["canon_hash"], "to_hash": candidate["canon_hash"], "changed_ids": changed, "invalidated_ids": invalidated})
        project.update_status(invalidated_phases=invalidated, package_publication={"allowed": False, "schema_version": "1.2", "reason": "canon_changed"})
    project.write_json("graph/canon.json", candidate)
    return invalidated


def invalidate_descendants(changed_ids: list[str], dependency_index: dict[str, list[str]]) -> list[str]:
    pending = list(changed_ids)
    seen = set(changed_ids)
    while pending:
        current = pending.pop(0)
        for child in dependency_index.get(current, []):
            if child not in seen:
                seen.add(child)
                pending.append(child)
    return sorted(seen - set(changed_ids))
