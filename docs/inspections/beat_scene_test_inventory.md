# Beat ≈ scene test inventory (G-C4)

**Generated:** 2026-07-09 UTC via `scripts/inventory_beat_scene_tests.py`
**Files matched:** 40  (high=12, medium=1, low=27)

Live ontology **v1** treats `BeatNode` as a scene block and often uses
`parent_beat_id` as the scene id. Dual-read helpers
(`pipeline/graph/ontology.py`) keep v1 working while v2 introduces
true Scene → Beat → Frame.

## How to use

1. Prefer dual-read helpers over raw `graph.beats` when you mean *scene*:
   `iter_scenes` / `iter_beats` / `iter_frames` / `resolve_scene_id` /
   `resolve_parent_beat_id` in `pipeline/graph/ontology.py`.
2. Prefer golden fixtures + builders:
   - `tests/fixtures/graph_v1/minimal_snapshot.json`
   - `tests/fixtures/graph_v2/minimal_snapshot.json`
   - pytest fixtures `graph_v1_minimal` / `graph_v2_minimal`
   - `make_minimal_v1_graph()` / `make_minimal_v2_graph()` in
     `tests/helpers/ontology_fixtures.py`
3. Mark tests that **require** v1 shape with `@pytest.mark.ontology_v1`.
4. Quarantine (xfail) only after a dual-read fix attempt fails.

Dual-read suite: `tests/test_graph_fixtures_dual_read.py` +
`tests/test_graph_ontology_v1_v2.py`.

## High severity

| File | Signals |
|---|---|
| `tests/test_directional_engine.py` | explicit beat-as-scene language; manifest beat/frame markers |
| `tests/test_directional_frame_wiring_e2e.py` | builds beats registry dict; explicit beat-as-scene language |
| `tests/test_directional_location_reference_wiring.py` | builds beats registry dict; explicit beat-as-scene language |
| `tests/test_frame_intent_sidecar_roundtrip.py` | builds beats registry dict; explicit beat-as-scene language |
| `tests/test_frame_owned_dialogue.py` | beat_order / scene_order; builds beats registry dict; explicit beat-as-scene language |
| `tests/test_graph_audit_fixes.py` | beat_order / scene_order; builds beats registry dict; constructs BeatNode with frame_ids (v1 scene shape); constructs BeatNode with primary_location (scene field); explicit beat-as-scene language |
| `tests/test_grid_blocking_consumption.py` | builds beats registry dict; explicit beat-as-scene language |
| `tests/test_grid_blocking_e2e.py` | builds beats registry dict; explicit beat-as-scene language |
| `tests/test_phase_comparison_report.py` | constructs BeatNode with frame_ids (v1 scene shape); constructs BeatNode with primary_location (scene field) |
| `tests/test_pipeline_smoke_e2e.py` | beat_order / scene_order; constructs BeatNode with frame_ids (v1 scene shape); constructs BeatNode with primary_location (scene field); explicit beat-as-scene language |
| `tests/test_reference_collector_cardinal_pointer.py` | builds beats registry dict; explicit beat-as-scene language |
| `tests/test_schema_roundtrip.py` | beat_order / scene_order; builds beats registry dict; constructs BeatNode with primary_location (scene field); explicit beat-as-scene language; sets frame.beat_id (mirrors scene under v1) |

## Medium severity

| File | Signals |
|---|---|
| `tests/test_validators_unit.py` | beat_order / scene_order; builds beats registry dict; constructs BeatNode with primary_location (scene field) |

## Low severity (vocabulary / markers)

These mention beats/scenes/manifest markers but may already be dual-read safe.

| File | Signals |
|---|---|
| `tests/test_environment_continuity.py` | builds beats registry dict |
| `tests/test_graph_fixtures_dual_read.py` | already uses dual-read / ontology helpers; dual-read aware (inventory demoted); reads beat.frame_ids (scene-shaped list); uses graph.scenes (v1 alias to beats) |
| `tests/test_graph_ontology_v1_v2.py` | already uses dual-read / ontology helpers; dual-read aware (inventory demoted); reads beat.frame_ids (scene-shaped list); uses graph.scenes (v1 alias to beats) |
| `tests/test_manifest_beat_drift.py` | manifest beat/frame markers |
| `tests/test_manifest_document_gate.py` | manifest beat/frame markers |
| `tests/test_manifest_frame_ledger.py` | manifest beat/frame markers |
| `tests/test_manifest_gate_self_heal.py` | manifest beat/frame markers |
| `tests/test_manifest_language_assembly.py` | manifest beat/frame markers |
| `tests/test_manifest_language_parser.py` | manifest beat/frame markers |
| `tests/test_manifest_shim_units.py` | manifest beat/frame markers |
| `tests/test_manifest_v3_validation.py` | manifest beat/frame markers |
| `tests/test_morpheus_agent_tools.py` | manifest beat/frame markers |
| `tests/test_outline_sections.py` | beat_order / scene_order; builds beats registry dict |
| `tests/test_parser_tags.py` | manifest beat/frame markers |
| `tests/test_phase1_frame_blueprint_normalization.py` | manifest beat/frame markers |
| `tests/test_phase1_room_intent_sidecar.py` | beat_order / scene_order |
| `tests/test_phase2_context_scope.py` | manifest beat/frame markers |
| `tests/test_phase2_node_rep.py` | manifest beat/frame markers |
| `tests/test_phase3_graph_fingerprint.py` | manifest beat/frame markers |
| `tests/test_phase_2_writer.py` | manifest beat/frame markers |
| `tests/test_phase_3_simplified_contract_gate.py` | builds beats registry dict; manifest beat/frame markers |
| `tests/test_phase_resume_reuse.py` | manifest beat/frame markers |
| `tests/test_prompt_docs_beat_tags.py` | manifest beat/frame markers |
| `tests/test_scene_beat_compatibility_allowlist.py` | beat_order / scene_order |
| `tests/test_slash_outline_parser.py` | manifest beat/frame markers |
| `tests/test_stage1_beat_only.py` | dual-read aware (inventory demoted); manifest beat/frame markers |
| `tests/test_workspace_outline.py` | manifest beat/frame markers |

## High-severity line samples

### `tests/test_directional_engine.py`

```
L7: # G-C4: uses BeatNode as scene container (v1 beat-as-scene).
```

### `tests/test_directional_frame_wiring_e2e.py`

```
L33: # G-C4: BeatNode registry as frame parent (v1 beat-as-scene).
```

### `tests/test_directional_location_reference_wiring.py`

```
L29: # G-C4: BeatNode registry as frame parent (v1 beat-as-scene).
```

### `tests/test_frame_intent_sidecar_roundtrip.py`

```
L19: # G-C4: builds BeatNode registry as frame parent (v1 beat-as-scene).
```

### `tests/test_frame_owned_dialogue.py`

```
L7: # G-C4: BeatNode used as scene parent for frames (v1 beat-as-scene).
```

### `tests/test_graph_audit_fixes.py`

```
L5: G-C4: builds v1 beat-as-scene graphs (BeatNode.frame_ids / primary_location).
```

### `tests/test_grid_blocking_consumption.py`

```
L24: # G-C4: BeatNode registry as frame parent (v1 beat-as-scene).
```

### `tests/test_grid_blocking_e2e.py`

```
L34: # G-C4: BeatNode registry as frame parent (v1 beat-as-scene).
```

### `tests/test_phase_comparison_report.py`

_no single-line samples (multi-line patterns)_

### `tests/test_pipeline_smoke_e2e.py`

```
L17: G-C4: seeds BeatNode with frame_ids / primary_location (v1 beat-as-scene).
```

### `tests/test_reference_collector_cardinal_pointer.py`

```
L26: # G-C4: BeatNode registry as frame parent (v1 beat-as-scene).
```

### `tests/test_schema_roundtrip.py`

```
L14: # Module includes v1 beat-as-scene constructions; dual-read fixtures preferred for ontology tests.
L259: assert frame.beat_id == "beat_1"
L262: frame.beat_id = "beat_2"
```

---

Regenerate: `py -3 scripts/inventory_beat_scene_tests.py --write docs/inspections/beat_scene_test_inventory.md`
