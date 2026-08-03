"""Deterministic, fail-closed v1.2 package compiler."""

from __future__ import annotations

from typing import Any

from storyatom.graph.normalize import (
    apply_cast_enrichment,
    apply_location_geography,
    normalize_beats_for_scene,
    normalize_world_doc,
    remap_frame_parents,
    remark_location_optionals,
    scan_placeholder_strings,
)
from storyatom.sandbox import paths as P
from storyatom.sandbox.project import SandboxProject
from storyatom.v12.contracts import compile_project_contract, stable_hash
from storyatom.v12.findings import ContractError, Finding, PackageRejected
from storyatom.v12.integrity import build_owner_index, require_package_acceptance, validate_graph_integrity
from storyatom.v12.artifacts import migrate_legacy_persisted_artifact, validate_persisted_artifact
from storyatom.v12.publication import accept_publication, reject_publication
from storyatom.v12.package_validation import validate_v12_package
from storyatom.v12.schema_registry import SchemaRegistry


LEGAL_SECTORS = {0, 60, 120, 180, 240, 300, "0", "60", "120", "180", "240", "300", "north", "northeast", "southeast", "south", "southwest", "northwest"}


def _load(project: SandboxProject, rel: str) -> Any:
    return project.read_json(rel) if project.exists(rel) else None


def _phase_payload(project: SandboxProject, rel: str, kind: str) -> Any:
    value = _load(project, rel)
    if isinstance(value, dict) and ("schema_version" in value or "producer_version" in value):
        return validate_persisted_artifact(value, kind=kind)
    if isinstance(value, dict):
        migrated, report = migrate_legacy_persisted_artifact(value, kind=kind)
        project.write_json(f"graph/migrations/{kind}.json", report)
        return migrated
    raise ContractError("schema", [Finding(severity="error", code="ARTIFACT_TOP_LEVEL_TYPE", phase_owner=kind, path="$", evidence={"actual_type": type(value).__name__}, repair_route=kind, message="Persisted phase artifact must be a JSON object")])


def _match(frame: dict[str, Any], scene_id: str, beat_id: str, event_id: str) -> bool:
    return frame.get("parent_scene_id") == scene_id and frame.get("parent_beat_id") == beat_id and frame.get("event_id") == event_id


def _finding_from_remark(remark: dict[str, Any]) -> Finding:
    from storyatom.v12.findings import make_finding

    code = str(remark.get("code") or "PACKAGE_INTEGRITY_ERROR").upper()
    if code == "ORPHAN_FRAME" or remark.get("code") == "orphan_frame":
        code = "ORPHAN_FRAME"
    return make_finding(
        code=code,
        phase_owner="package",
        path=str(remark.get("path") or "$"),
        message=str(remark.get("message") or "Package integrity error"),
        evidence=dict(remark),
        affected_ids=tuple(str(v) for k, v in remark.items() if k.endswith("_id") and v),
    )


def _reject(project: SandboxProject, findings: list[Finding]) -> None:
    rows = [item.to_dict() for item in findings]
    project.write_json("graph/package_rejection.json", {
        "schema_version": "1.2", "producer_version": "storyatom-v1.2", "package_allowed": False,
        "hard_error_count": sum(item.is_hard for item in findings), "findings": rows,
    })
    reject_publication(project, rows)


def coalesce(project: SandboxProject) -> dict[str, Any]:
    """Compile phase artifacts to one versioned graph or publish nothing current."""
    # A package attempt is not current until every load, transform, integrity,
    # schema, and write boundary succeeds.
    reject_publication(project, [])
    required = ((P.GRAPH_WORLD, "world"), (P.GRAPH_STORY, "story"), (P.GRAPH_ENTITIES, "enrich"), (P.GRAPH_SCENES, "scenes"), (P.GRAPH_BEATS, "beats"), (P.GRAPH_FRAMES, "frames"))
    missing = [Finding(severity="error", code="PACKAGE_REQUIRED_ARTIFACT_MISSING", phase_owner=phase, path=f"$.artifacts.{path}", evidence={"artifact": path}, repair_route=phase, message="Required phase artifact does not exist") for path, phase in required if not project.exists(path)]
    if missing:
        _reject(project, missing)
        raise PackageRejected(missing)
    status = _load(project, P.STATUS) or {}
    manifest = _load(project, P.INTAKE_MANIFEST) or {}
    world_raw = _phase_payload(project, P.GRAPH_WORLD, "world") or {}
    story = _phase_payload(project, P.GRAPH_STORY, "story") or {}
    entities = _phase_payload(project, P.GRAPH_ENTITIES, "entities") or {}
    scenes_raw = _phase_payload(project, P.GRAPH_SCENES, "scenes") or {}
    beats_raw = _phase_payload(project, P.GRAPH_BEATS, "beats") or {}
    frames_raw = _phase_payload(project, P.GRAPH_FRAMES, "frames") or {}
    scene_list = scenes_raw.get("scenes") if isinstance(scenes_raw, dict) else scenes_raw
    scene_list = scene_list if isinstance(scene_list, list) else []
    beat_by_scene = beats_raw.get("by_scene") if isinstance(beats_raw, dict) else {}
    beat_by_scene = beat_by_scene if isinstance(beat_by_scene, dict) else {}
    raw_frames = frames_raw.get("frames") if isinstance(frames_raw, dict) else frames_raw
    raw_frames = raw_frames if isinstance(raw_frames, list) else []
    coverage_slots = frames_raw.get("coverage_slots") if isinstance(frames_raw, dict) else []
    coverage_slots = coverage_slots if isinstance(coverage_slots, list) else []

    # Resolve source-coordinate tokens mechanically at package time; this is not
    # model normalization and never invents missing evidence.
    if project.exists(P.SOURCE_GRID_JSON):
        from storyatom.ingest.excerpts import ExcerptRegistry, harvest_and_expand
        from storyatom.ingest.multi import load_grid

        grid = load_grid(project)
        excerpt_registry = ExcerptRegistry.from_dict(_load(project, P.SOURCE_EXCERPTS) or {})
        world_raw, excerpt_registry = harvest_and_expand(world_raw, grid, excerpt_registry)
        story, excerpt_registry = harvest_and_expand(story, grid, excerpt_registry)
        scenes_raw, excerpt_registry = harvest_and_expand(scenes_raw, grid, excerpt_registry)
        beats_raw, excerpt_registry = harvest_and_expand(beats_raw, grid, excerpt_registry)
        frames_raw, excerpt_registry = harvest_and_expand(frames_raw, grid, excerpt_registry)
        excerpt_registry.fill_texts(grid)
        project.write_json(P.SOURCE_EXCERPTS, excerpt_registry.to_dict())
        scene_list = scenes_raw.get("scenes") if isinstance(scenes_raw, dict) else scenes_raw
        scene_list = scene_list if isinstance(scene_list, list) else []
        beat_by_scene = beats_raw.get("by_scene") if isinstance(beats_raw, dict) else {}
        beat_by_scene = beat_by_scene if isinstance(beat_by_scene, dict) else {}
        raw_frames = frames_raw.get("frames") if isinstance(frames_raw, dict) else frames_raw
        raw_frames = raw_frames if isinstance(raw_frames, list) else []
        coverage_slots = frames_raw.get("coverage_slots") if isinstance(frames_raw, dict) else []
        coverage_slots = coverage_slots if isinstance(coverage_slots, list) else []

    # This happens before every legacy normalizer: duplicate ids and authored bad references
    # must not be rewritten into apparent validity.
    early_graph: dict[str, Any] = {
        "world": world_raw,
        "story": story,
        "scenes": scene_list,
        "beats": beats_raw,
        "coverage_slots": coverage_slots,
    }
    if project.exists("graph/state_checkpoints.json"):
        early_graph["state_checkpoints"] = (_load(project, "graph/state_checkpoints.json") or {}).get("checkpoints") or []
    if project.exists("graph/coverage.json"):
        coverage_live = _load(project, "graph/coverage.json") or {}
        early_graph["coverage_slots"] = coverage_live.get("coverage_slots") or coverage_slots
        early_graph["obligations"] = coverage_live.get("obligations") or []
        early_graph["coverage_waivers"] = coverage_live.get("waivers") or []
    if project.exists("graph/canon.json"):
        early_graph["evidence"] = (_load(project, "graph/canon.json") or {}).get("evidence") or []
        early_graph["creative_deltas"] = (_load(project, "graph/canon.json") or {}).get("creative_deltas") or []
    findings = validate_graph_integrity(early_graph, phase_owner="package")
    findings.extend(build_owner_index({"entities": entities})[1])
    findings.extend(build_owner_index({"frames": raw_frames})[1])
    remarks: list[dict[str, Any]] = []
    id_map: dict[str, str] = {}
    world = normalize_world_doc(world_raw if isinstance(world_raw, dict) else {})
    cast = [dict(x) for x in (world.get("cast") or [])]
    locations = [dict(x) for x in (world.get("locations") or [])]
    props = [dict(x) for x in (world.get("props") or [])]
    factions = [dict(x) if isinstance(x, dict) else x for x in (world.get("factions") or [])]
    enrich_cast = entities.get("cast") or {} if isinstance(entities, dict) else {}
    enrich_locations = entities.get("locations") or {} if isinstance(entities, dict) else {}
    for index, item in enumerate(cast):
        cast[index] = apply_cast_enrichment(item, enrich_cast.get(item.get("id"), item.get("enrichment")), remarks=remarks)
        cast[index].pop("enrichment", None)
    for index, item in enumerate(locations):
        enrichment = enrich_locations.get(item.get("id"), item.get("enrichment"))
        locations[index] = apply_location_geography(item, enrichment) if enrichment is not None else dict(item)
        locations[index].pop("enrichment", None)
    enrich_props = entities.get("props") or {} if isinstance(entities, dict) else {}
    for prop in props:
        enriched = enrich_props.get(prop.get("id")) if isinstance(enrich_props, dict) else None
        original = ((prop.get("appearance") or {}).get("states") or []) + (prop.get("states") or [])
        added = ((enriched or {}).get("states") or []) + (((enriched or {}).get("appearance") or {}).get("states") or [])
        state_by_id: dict[str, dict[str, Any]] = {}
        for state in original + added:
            if isinstance(state, dict) and state.get("id"):
                state_by_id[state["id"]] = {**state_by_id.get(state["id"], {}), **dict(state)}
        states = list(state_by_id.values())
        if states:
            prop["allowed_states"] = states
        prop.pop("states", None)
        if isinstance(prop.get("appearance"), dict):
            prop["appearance"].pop("states", None)
    remarks.extend(remark_location_optionals(locations))

    normalized_beats: dict[str, dict[str, Any]] = {}
    for scene in scene_list:
        sid = str(scene.get("id") or "")
        source = beat_by_scene.get(sid) or {"beats": []}
        normalized_beats[sid] = normalize_beats_for_scene(sid, source if isinstance(source, dict) else {"beats": []}, remarks, id_map)
    frames = [remap_frame_parents(dict(frame), id_map=id_map, scene_id=frame.get("parent_scene_id")) for frame in raw_frames if isinstance(frame, dict)]

    nested_scenes: list[dict[str, Any]] = []
    claimed: set[int] = set()
    total_beats = total_events = 0
    for scene in scene_list:
        sid = str(scene.get("id") or "")
        scene_out = dict(scene)
        nested_beats: list[dict[str, Any]] = []
        for beat in normalized_beats.get(sid, {}).get("beats") or []:
            beat_out = dict(beat)
            bid = str(beat_out.get("id") or "")
            total_beats += 1
            events = [dict(event) for event in (beat_out.get("events") or [])]
            total_events += len(events)
            selected: list[dict[str, Any]] = []
            for event in events:
                eid = str(event.get("id") or "")
                for index, frame in enumerate(frames):
                    if index not in claimed and _match(frame, sid, bid, eid):
                        selected.append(dict(frame))
                        claimed.add(index)
            beat_out["events"] = events
            beat_out["frames"] = selected
            nested_beats.append(beat_out)
        scene_out["beats"] = nested_beats
        nested_scenes.append(scene_out)

    for index, frame in enumerate(frames):
        if index not in claimed:
            remarks.append({"code": "orphan_frame", "severity": "error", "path": f"$.frames[{index}]", "message": "Frame must resolve its exact scene, beat, and event owners", "parent_scene_id": frame.get("parent_scene_id"), "parent_beat_id": frame.get("parent_beat_id"), "event_id": frame.get("event_id")})

    world_out = {
        "era": (world.get("world") or {}).get("era"), "advancements": (world.get("world") or {}).get("advancements"),
        "principles": (world.get("world") or {}).get("principles") or [], "species": (world.get("world") or {}).get("species") or {},
        "locations": locations, "factions": factions, "cast": cast, "props": props, "assumptions": world.get("assumptions") or [],
    }
    story_out = {"logline": story.get("logline"), "time_span": story.get("time_span"), "narratives": story.get("narratives") or [], "dialogue_turns": story.get("dialogue_turns") or [], "dialogue": story.get("dialogue") or [], "key_events": story.get("key_events") or [], "assumptions": story.get("assumptions") or []}
    remarks.extend(scan_placeholder_strings({"world": world_out, "story": story_out, "scenes": nested_scenes}))
    findings.extend(_finding_from_remark(r) for r in remarks if r.get("severity") == "error" and r.get("code") not in {"prop_in_cast_age_state", "prop_in_cast_slot"})

    flat_validation_frames = [frame for scene in nested_scenes for beat in (scene.get("beats") or []) for frame in (beat.get("frames") or [])]
    for fi, frame in enumerate(flat_validation_frames):
        base = f"$.cinematic_graph.frames[{fi}]"
        visible = frame.get("visible") if isinstance(frame.get("visible"), dict) else {}
        for pi, pointer in enumerate(visible.get("cast_age_state") or []):
            missing = [k for k in ("cast_id", "age_id", "wardrobe_state_id") if not pointer.get(k)]
            if missing:
                findings.append(Finding(severity="error", code="FRAME_CAST_STATE_UNRESOLVED", phase_owner="state", path=f"{base}.visible.cast_age_state[{pi}]", affected_ids=tuple([str(pointer.get("cast_id"))] if pointer.get("cast_id") else []), evidence={"missing": missing, "pointer": pointer}, repair_route="state", message="Visible cast must resolve identity, age, and active state"))
        for pi, pointer in enumerate(visible.get("prop_state") or []):
            missing = [k for k in ("prop_id", "condition_state_id") if not pointer.get(k)]
            if missing:
                findings.append(Finding(severity="error", code="FRAME_PROP_STATE_UNRESOLVED", phase_owner="state", path=f"{base}.visible.prop_state[{pi}]", affected_ids=tuple([str(pointer.get("prop_id"))] if pointer.get("prop_id") else []), evidence={"missing": missing, "pointer": pointer}, repair_route="state", message="Visible prop must resolve identity and active state"))
        camera = frame.get("camera") or {}
        direction = (frame.get("camera_facing_direction") or {}).get("direction")
        if direction is None:
            direction = camera.get("view_sector") if "view_sector" in camera else camera.get("facing_direction")
        if direction not in LEGAL_SECTORS:
            findings.append(Finding(severity="error", code="FRAME_CAMERA_SECTOR_UNRESOLVED", phase_owner="frame", path=f"{base}.camera.view_sector", affected_ids=tuple([str(frame.get("id"))] if frame.get("id") else []), evidence={"camera": frame.get("camera"), "camera_facing_direction": frame.get("camera_facing_direction")}, repair_route="frame", message="Frame must name one legal six-sector camera view"))

    contract = _load(project, "graph/project_contract.json")
    if not isinstance(contract, dict):
        contract = compile_project_contract(project.project_id, project_mode=status.get("project_mode") or "extraction", creative_freedom=status.get("creative_freedom") or "balanced", scope={"deliverable": status.get("scope") or "full-feature"})
    current_scope_plan = _load(project, "graph/scope_plan.json") or contract["scope_plan"]
    current_budget = _load(project, "graph/budget_ledger.json") or contract["budget_ledger"]
    stats = {"cast": len(cast), "locations": len(locations), "props": len(props), "factions": len(factions), "scenes": len(nested_scenes), "beats": total_beats, "events": total_events, "frames": len(claimed), "frames_flat": len(frames), "orphan_frames": len(frames) - len(claimed)}
    compatibility = {"format": "storyatom.compatibility_projection/v1", "meta": {"project_id": project.project_id, "name": status.get("name"), "creative_freedom": status.get("creative_freedom"), "scope": status.get("scope")}, "world": world_out, "story": story_out, "scenes": nested_scenes, "stats": stats, "remarks": remarks}
    flat_frames = [frame for scene in nested_scenes for beat in (scene.get("beats") or []) for frame in (beat.get("frames") or [])]
    canon_scenes = []
    for scene in nested_scenes:
        canonical_scene = {key: value for key, value in scene.items() if key != "beats"}
        canonical_scene["beats"] = [{key: value for key, value in beat.items() if key != "frames"} for beat in (scene.get("beats") or [])]
        canon_scenes.append(canonical_scene)
    frozen_canon = _load(project, "graph/canon.json")
    if frozen_canon is not None:
        from storyatom.v12.canon import verify_frozen_canon

        verify_frozen_canon(frozen_canon)
        stale = []
        required_descendants = (
            (P.GRAPH_ENTITIES, "enrich"),
            (P.GRAPH_SCENES, "scenes"),
            (P.GRAPH_BEATS, "beats"),
            ("graph/state_timeline.json", "state"),
            ("graph/state_checkpoints.json", "state"),
            ("graph/scene_shot_plans.json", "coverage"),
            ("graph/coverage.json", "coverage"),
            (P.GRAPH_FRAMES, "frames"),
            ("graph/rep_state.json", "rep"),
            ("graph/prompt_projections.json", "prompt"),
        )
        optional_descendants = (("graph/validation_repairs.json", "frame"),)
        for path, phase in required_descendants + optional_descendants:
            if path in {row[0] for row in optional_descendants} and not project.exists(path):
                continue
            artifact = _load(project, path) or {}
            if artifact.get("canon_hash") != frozen_canon["canon_hash"]:
                stale.append(Finding(severity="error", code="STALE_CANON_DESCENDANT", phase_owner=phase, path=f"$.artifacts.{path}.canon_hash", evidence={"expected": frozen_canon["canon_hash"], "actual": artifact.get("canon_hash")}, repair_route=phase, message="Descendant was not rebuilt from the current frozen canon"))
        if stale:
            _reject(project, stale)
            raise PackageRejected(stale)
        canon_world = frozen_canon["world"]
        canon_story = frozen_canon["story"]
        evidence = frozen_canon.get("evidence") or []
        creative_deltas = frozen_canon.get("creative_deltas") or []
        canon_metadata = {
            key: frozen_canon[key]
            for key in ("canon_version", "frozen", "canon_hash", "facts", "evidence_ids", "accepted_delta_ids", "project_mode", "upstream_route")
            if key in frozen_canon
        }
        coverage_doc = _load(project, "graph/coverage.json")
        checkpoint_doc = _load(project, "graph/state_checkpoints.json")
        if not isinstance(coverage_doc, dict) or not coverage_doc.get("sealed") or not isinstance(checkpoint_doc, dict):
            missing_v12 = [Finding(severity="error", code="V12_CINEMATIC_ARTIFACT_MISSING", phase_owner="package", path="$.cinematic_graph", evidence={"coverage": isinstance(coverage_doc, dict), "checkpoints": isinstance(checkpoint_doc, dict)}, repair_route="coverage", message="Frozen v1.2 canon requires sealed coverage and state checkpoints before packaging")]
            _reject(project, missing_v12)
            raise PackageRejected(missing_v12)
        coverage_slots = coverage_doc.get("coverage_slots") or []
        state_checkpoints = checkpoint_doc.get("checkpoints") or []
        coverage_waivers = coverage_doc.get("waivers") or []
        coverage_obligations = coverage_doc.get("obligations") or []
    else:
        # Explicit compatibility migration for pre-v1.2 projects. It is recorded,
        # never mistaken for a native frozen-canon run.
        from storyatom.v12.canon import canonical_fact, freeze_canon, make_evidence

        evidence_row = make_evidence("legacy_phase_artifacts", "artifact", {"paths": [path for path, _ in required]}, "Legacy phase artifacts migrated at package boundary")
        facts = {
            "world": canonical_fact(world_out, evidence_ids=[evidence_row["id"]], inference_kind="explicit", confidence=1),
            "story": canonical_fact(story_out, evidence_ids=[evidence_row["id"]], inference_kind="explicit", confidence=1),
        }
        frozen_canon = freeze_canon("extraction", facts, [evidence_row], [])
        canon_world, canon_story, evidence, creative_deltas = world_out, story_out, [evidence_row], []
        canon_metadata = {key: frozen_canon[key] for key in ("canon_version", "frozen", "canon_hash", "facts", "evidence_ids", "accepted_delta_ids", "project_mode")}
        state_checkpoints, coverage_waivers, coverage_obligations = [], [], []
        project.write_json("graph/migrations/canon.json", {"schema_version": "1.2", "producer_version": "storyatom-v1.2", "source_version": "legacy-unversioned", "target_version": "1.2", "artifact_kind": "canon", "status": "migrated", "actions": ["constructed provenance-sealed compatibility canon from validated legacy phase artifacts"], "ambiguities": []})

    graph: dict[str, Any] = {
        "format": "storyatom.project_graph/v1.2", "schema_version": "1.2", "producer_version": "storyatom-v1.2", "project_id": project.project_id,
        "source_manifest": manifest, "project_contract": contract, "creative_policy": contract["creative_policy"], "scope_contract": contract["scope_contract"], "scope_plan": current_scope_plan, "budget_ledger": current_budget,
        "evidence_graph": {"schema_version": "1.2", "sources": manifest.get("files") or [], "evidence": evidence},
        "canon_graph": {"schema_version": "1.2", **canon_metadata, "world": canon_world, "story": canon_story, "scenes": canon_scenes, "creative_deltas": creative_deltas},
        "cinematic_graph": {"schema_version": "1.2", "scene_shot_plans": frames_raw.get("scene_shot_plans") or [], "coverage_slots": coverage_slots, "coverage_obligations": coverage_obligations, "coverage_waivers": coverage_waivers, "state_checkpoints": state_checkpoints, "frames": flat_frames, "rep_states": frames_raw.get("rep_states") or [], "prompt_projections": frames_raw.get("prompt_projections") or []},
        "validation_findings": [], "package_acceptance": {},
        "build_manifest": {"schema_version": "1.2", "contract_hash": contract["contract_hash"], "artifact_hashes": {}, "counts": stats},
        "compatibility_projection": compatibility,
    }
    # Provenance facts intentionally mirror canonical values; they are assertions,
    # not a second ownership declaration.
    integrity_canon = {key: value for key, value in graph["canon_graph"].items() if key != "facts"}
    findings.extend(validate_graph_integrity({"evidence_graph": graph["evidence_graph"], "canon_graph": integrity_canon, "cinematic_graph": graph["cinematic_graph"]}, phase_owner="package"))
    if _load(project, "graph/canon.json") is not None:
        findings.extend(validate_v12_package(graph))
    graph["validation_findings"] = [item.to_dict() for item in findings]
    try:
        acceptance = require_package_acceptance(findings)
    except PackageRejected:
        _reject(project, findings)
        raise
    graph["package_acceptance"] = acceptance
    graph["build_manifest"]["content_sha256"] = stable_hash({k: v for k, v in graph.items() if k != "build_manifest"})
    from storyatom.v12.manifest import finalize_run_manifest, record_phase_trace

    record_phase_trace(
        project,
        "package",
        output_hash=graph["build_manifest"]["content_sha256"],
        findings=graph["validation_findings"],
        counts=stats,
    )
    finalize_run_manifest(
        project,
        validation_summary={
            "package_allowed": True,
            "hard_error_count": 0,
            "soft_finding_count": acceptance.get("soft_finding_count", 0),
            "finding_ids": acceptance.get("finding_ids") or [],
        },
        content_sha256=graph["build_manifest"]["content_sha256"],
    )
    # Final graph schema is guidance; only blocking technical findings reject.
    registry = SchemaRegistry()
    try:
        schema_findings = registry.validate(
            acceptance, "package-acceptance.schema.json", phase_owner="package", domain="semantic", blocking=False
        )
        schema_findings.extend(
            registry.validate(graph, "project-graph.schema.json", phase_owner="package", domain="semantic", blocking=False)
        )
        if schema_findings:
            graph.setdefault("validation_findings", []).extend([f.to_dict() for f in schema_findings])
            acceptance.setdefault("ai_review", {}).setdefault("findings", []).extend(
                [f.to_dict() for f in schema_findings if f.domain == "semantic"]
            )
        project.write_json(P.PROJECT_GRAPH, graph)
        project.write_json(P.STORY_ATOM, graph)
        project.write_json("graph/remarks.json", {"remarks": remarks})
        project.write_json("graph/package_acceptance.json", acceptance)
        accept_publication(
            project,
            graph["build_manifest"]["content_sha256"],
            ai_review=acceptance.get("ai_review"),
        )
    except OSError as exc:
        reject_publication(
            project,
            [
                {
                    "severity": "error",
                    "code": "PERSISTENCE_FAILURE",
                    "domain": "technical",
                    "blocking": True,
                    "message": str(exc),
                }
            ],
        )
        raise
    return graph
