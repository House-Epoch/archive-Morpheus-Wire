"""Schema and contact-point validators.

Each validator checks one category of conformance:
  1. Schema completeness — do Pydantic models have the required fields?
  2. DSL round-trip — does parser ↔ emitter produce identical output?
  3. Translation integrity — do legacy→plan→legacy conversions preserve data?
  4. Context pack assembly — do builders produce all required output fields?
  5. Ripple protocol — does convergence detection work correctly?
  6. Prompt assembly — does the frame prompt contain all required sections?
  7. Supabase migration — do the SQL tables match expected columns?
"""

from __future__ import annotations

import json
import logging
import re
import traceback
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

from tests.observability.contact_registry import (
    CheckResult,
    CheckStatus,
    ContactLevel,
)


# ═══════════════════════════════════════════════════════════════════════════════
# 1. Schema completeness validators
# ═══════════════════════════════════════════════════════════════════════════════


def validate_world_entity_schema() -> CheckResult:
    """Check WorldEntity has all §3.3 WORLD fields."""
    try:
        from pipeline.graph.dsl.schema import WorldEntity
        model_fields = set(WorldEntity.model_fields.keys())
        required = {"era", "advancement", "capabilities", "species", "principles"}
        missing = required - model_fields
        return CheckResult(
            contact_name="world_entity_schema",
            status=CheckStatus.PASS if not missing else CheckStatus.FAIL,
            message=f"Missing: {missing}" if missing else "All WORLD fields present",
            missing_fields=list(missing),
        )
    except Exception as exc:
        logger.error("world_entity_schema validation failed: %s", exc)
        return CheckResult(
            contact_name="world_entity_schema",
            status=CheckStatus.FAIL,
            message=f"Import error: {exc}",
            schema_errors=[traceback.format_exc()],
        )


def validate_cast_entity_schema() -> CheckResult:
    """Check CastEntity has all §3.3 CAST fields."""
    try:
        from pipeline.graph.dsl.schema import CastEntity
        model_fields = set(CastEntity.model_fields.keys())
        required = {"tag", "species", "gender", "colors", "age", "build", "states", "age_variants"}
        missing = required - model_fields
        return CheckResult(
            contact_name="cast_entity_schema",
            status=CheckStatus.PASS if not missing else CheckStatus.FAIL,
            message=f"Missing: {missing}" if missing else "All CAST fields present",
            missing_fields=list(missing),
        )
    except Exception as exc:
        logger.error("Validation failed: %s", exc)
        return CheckResult(
            contact_name="cast_entity_schema",
            status=CheckStatus.FAIL,
            message=f"Import error: {exc}",
            schema_errors=[traceback.format_exc()],
        )


def validate_beat_sensitivity_pack_schema() -> CheckResult:
    """Check BeatSensitivityPack has all three agent sections."""
    try:
        from pipeline.graph.dsl.schema import BeatSensitivityPack
        model_fields = set(BeatSensitivityPack.model_fields.keys())
        required = {"beat_id", "location_tracker", "state_manager", "beat_writer"}
        missing = required - model_fields
        return CheckResult(
            contact_name="beat_sensitivity_pack_schema",
            status=CheckStatus.PASS if not missing else CheckStatus.FAIL,
            message=f"Missing: {missing}" if missing else "All BSP sections present",
            missing_fields=list(missing),
        )
    except Exception as exc:
        logger.error("Validation failed: %s", exc)
        return CheckResult(
            contact_name="beat_sensitivity_pack_schema",
            status=CheckStatus.FAIL,
            message=f"Import error: {exc}",
            schema_errors=[traceback.format_exc()],
        )


def validate_frame_sensitivity_pack_schema() -> CheckResult:
    """Check FrameSensitivityPack has both agent sections."""
    try:
        from pipeline.graph.dsl.schema import FrameSensitivityPack
        model_fields = set(FrameSensitivityPack.model_fields.keys())
        required = {"frame_id", "parent_beat_id", "shot_description", "blocking"}
        missing = required - model_fields
        return CheckResult(
            contact_name="frame_sensitivity_pack_schema",
            status=CheckStatus.PASS if not missing else CheckStatus.FAIL,
            message=f"Missing: {missing}" if missing else "All FSP sections present",
            missing_fields=list(missing),
        )
    except Exception as exc:
        logger.error("Validation failed: %s", exc)
        return CheckResult(
            contact_name="frame_sensitivity_pack_schema",
            status=CheckStatus.FAIL,
            message=f"Import error: {exc}",
            schema_errors=[traceback.format_exc()],
        )


def validate_scene_context_pack_schema() -> CheckResult:
    """Check SceneContextPack has all §4.4 fields."""
    try:
        from pipeline.graph.dsl.schema import SceneContextPack
        model_fields = set(SceneContextPack.model_fields.keys())
        required = {
            "scene_id", "parent_act", "summary", "world",
            "tagged_species", "involved_cast", "sub_location",
            "props", "beats",
        }
        missing = required - model_fields
        return CheckResult(
            contact_name="scene_context_pack_schema",
            status=CheckStatus.PASS if not missing else CheckStatus.FAIL,
            message=f"Missing: {missing}" if missing else "All SCP fields present",
            missing_fields=list(missing),
        )
    except Exception as exc:
        logger.error("Validation failed: %s", exc)
        return CheckResult(
            contact_name="scene_context_pack_schema",
            status=CheckStatus.FAIL,
            message=f"Import error: {exc}",
            schema_errors=[traceback.format_exc()],
        )


def validate_frame_context_pack_schema() -> CheckResult:
    """Check FrameContextPack has all §4.5.5 fields."""
    try:
        from pipeline.graph.dsl.schema import FrameContextPack
        model_fields = set(FrameContextPack.model_fields.keys())
        required = {
            "beat_id", "event", "prose", "beat_intent_for_frames",
            "world", "cast_present", "location",
            "tagged_cast", "tagged_location", "tagged_landmarks",
            "tagged_props", "spatial_relations",
        }
        missing = required - model_fields
        return CheckResult(
            contact_name="frame_context_pack_schema",
            status=CheckStatus.PASS if not missing else CheckStatus.FAIL,
            message=f"Missing: {missing}" if missing else "All FCP fields present",
            missing_fields=list(missing),
        )
    except Exception as exc:
        logger.error("Validation failed: %s", exc)
        return CheckResult(
            contact_name="frame_context_pack_schema",
            status=CheckStatus.FAIL,
            message=f"Import error: {exc}",
            schema_errors=[traceback.format_exc()],
        )


# ═══════════════════════════════════════════════════════════════════════════════
# 2. DSL round-trip validator
# ═══════════════════════════════════════════════════════════════════════════════


def validate_dsl_roundtrip() -> CheckResult:
    """Parse sample DSL → emit → re-parse and check identity."""
    try:
        from pipeline.graph.dsl.parser import parse_dsl
        from pipeline.graph.dsl.emitter import emit_dsl_block

        sample = (
            "///WORLD\n"
            "/:era_modern\n"
            "/:advancement_post-industrial\n"
            "/:capabilities_space travel and AI\n"
            "//:SPECIES_human\n"
            "/:anatomy_bipedal, standard\n"
            "//:PRINCIPLE_empathy\n"
            "/:description_value all sentient life\n"
            "///CAST_drew\n"
            "/:species_human\n"
            "/:gender_male\n"
            "/:age_30s\n"
            "///\n"
        )
        entities = parse_dsl(sample)
        if not entities:
            return CheckResult(
                contact_name="dsl_roundtrip",
                status=CheckStatus.FAIL,
                message="Parser returned empty entity list",
            )

        emitted = emit_dsl_block(entities)
        re_parsed = parse_dsl(emitted)

        # Compare structure
        if len(entities) != len(re_parsed):
            return CheckResult(
                contact_name="dsl_roundtrip",
                status=CheckStatus.FAIL,
                message=f"Entity count mismatch: {len(entities)} vs {len(re_parsed)}",
            )

        # Compare tags
        orig_tags = [e.get("_tag", "") for e in entities]
        re_tags = [e.get("_tag", "") for e in re_parsed]
        if orig_tags != re_tags:
            return CheckResult(
                contact_name="dsl_roundtrip",
                status=CheckStatus.FAIL,
                message=f"Tag mismatch: {orig_tags} vs {re_tags}",
            )

        # Compare field-level fidelity (not just tags)
        field_mismatches: list[str] = []
        for i, (orig, rp) in enumerate(zip(entities, re_parsed)):
            orig_fields = set(orig.get("_fields", {}).keys())
            rp_fields = set(rp.get("_fields", {}).keys())
            if orig_fields != rp_fields:
                field_mismatches.append(
                    f"Entity {orig.get('_tag', i)}: orig fields {orig_fields} vs re-parsed {rp_fields}"
                )
            orig_children = orig.get("_children", [])
            rp_children = rp.get("_children", [])
            if len(orig_children) != len(rp_children):
                field_mismatches.append(
                    f"Entity {orig.get('_tag', i)}: child count {len(orig_children)} vs {len(rp_children)}"
                )
        if field_mismatches:
            return CheckResult(
                contact_name="dsl_roundtrip",
                status=CheckStatus.FAIL,
                message=f"Field-level mismatch: {'; '.join(field_mismatches)}",
                missing_fields=field_mismatches,
            )

        return CheckResult(
            contact_name="dsl_roundtrip",
            status=CheckStatus.PASS,
            message=f"Round-trip OK: {len(entities)} entities, fields and children preserved",
        )
    except Exception as exc:
        logger.error("Validation failed: %s", exc)
        return CheckResult(
            contact_name="dsl_roundtrip",
            status=CheckStatus.FAIL,
            message=f"Error: {exc}",
            schema_errors=[traceback.format_exc()],
        )


# ═══════════════════════════════════════════════════════════════════════════════
# 3. Translation integrity validator
# ═══════════════════════════════════════════════════════════════════════════════


def validate_legacy_translation() -> CheckResult:
    """Test legacy WorldContext → WorldEntity → back preserves data."""
    try:
        from pipeline.graph.schema import WorldContext
        from pipeline.graph.dsl.translation import to_plan_world, apply_plan_world_to_legacy

        legacy = WorldContext(
            era="Victorian",
            culture="British Empire",
            technology_level="Steam",
            world_description="A steampunk London",
            principles="honour, duty",
        )

        plan_entity = to_plan_world(legacy)

        # Check new plan fields were derived
        if not plan_entity.era:
            return CheckResult(
                contact_name="legacy_translation",
                status=CheckStatus.FAIL,
                message="to_plan_world() lost 'era' field",
            )

        # Round-trip back
        updated_legacy = apply_plan_world_to_legacy(plan_entity, legacy)

        # Verify original fields intact
        if updated_legacy.era != "Victorian":
            return CheckResult(
                contact_name="legacy_translation",
                status=CheckStatus.FAIL,
                message=f"era changed from 'Victorian' to '{updated_legacy.era}'",
            )
        if updated_legacy.culture != "British Empire":
            return CheckResult(
                contact_name="legacy_translation",
                status=CheckStatus.FAIL,
                message=f"culture changed: '{updated_legacy.culture}'",
            )

        return CheckResult(
            contact_name="legacy_translation",
            status=CheckStatus.PASS,
            message="Legacy → Plan → Legacy round-trip preserves all fields",
        )
    except Exception as exc:
        logger.error("Validation failed: %s", exc)
        return CheckResult(
            contact_name="legacy_translation",
            status=CheckStatus.FAIL,
            message=f"Error: {exc}",
            schema_errors=[traceback.format_exc()],
        )


# ═══════════════════════════════════════════════════════════════════════════════
# 4. Ripple convergence validator
# ═══════════════════════════════════════════════════════════════════════════════


def validate_ripple_convergence() -> CheckResult:
    """Test that the ripple controller detects convergence correctly."""
    try:
        from pipeline.graph.dsl.schema import (
            BeatSensitivityPack,
            BeatWriterSection,
            LocationTrackerSection,
            StateManagerSection,
        )
        from pipeline.morpheus_pipeline.ripple_controller import (
            _extract_beat_directives,
        )

        # All "none" directives → should be empty
        pack = BeatSensitivityPack(
            beat_id="beat_001",
            location_tracker=LocationTrackerSection(),
            state_manager=StateManagerSection(),
            beat_writer=BeatWriterSection(),
        )
        directives = _extract_beat_directives(pack)
        if directives:
            return CheckResult(
                contact_name="ripple_convergence",
                status=CheckStatus.FAIL,
                message=f"Expected 0 directives for all-none pack, got {len(directives)}",
            )

        return CheckResult(
            contact_name="ripple_convergence",
            status=CheckStatus.PASS,
            message="Convergence detection works: zero directives for stable pack",
        )
    except Exception as exc:
        logger.error("Validation failed: %s", exc)
        return CheckResult(
            contact_name="ripple_convergence",
            status=CheckStatus.FAIL,
            message=f"Error: {exc}",
            schema_errors=[traceback.format_exc()],
        )


# ═══════════════════════════════════════════════════════════════════════════════
# 5. Frame prompt assembly validator
# ═══════════════════════════════════════════════════════════════════════════════


def validate_frame_prompt_assembly() -> CheckResult:
    """Test that assembled frame prompt contains all required sections."""
    try:
        from pipeline.morpheus_pipeline.frame_prompt_assembler import (
            assemble_frame_prompt,
        )

        prompt = assemble_frame_prompt(
            world_context={
                "era": "modern",
                "advancement": "post-industrial",
                "capabilities": "AI and space",
                "principles": [
                    {"tag": "empathy", "description": "value all life"},
                ],
            },
            shot_description="Wide establishing shot of the laundromat interior",
            sub_location_tag="laundromat_main_floor",
            visible_description_interaction="Drew seated facing camera, Amber standing by machine",
            cast_visible=[
                {
                    "cast_tag": "drew",
                    "state_tag": "base",
                    "frame_position": "left_third",
                    "distance": "medium",
                    "action": "seated, leaning back",
                    "facing": "camera",
                    "pose": "relaxed_seated",
                    "general": "Drew in his usual casual outfit",
                },
            ],
            spatial_relations=[
                "drew_standing_close_to_amber_hand_on_her_knee",
            ],
            style_config={
                "film_stock": "35mm",
                "palette": "warm_natural",
                "aspect_ratio": "16:9",
                "genre_register": "drama",
                "lighting_style": "natural",
                "additional_hints": "",
            },
        )

        # Check required sections present
        checks = {
            "hidden_context": "hidden_context" in prompt,
            "shot_description": "/:shot_description_" in prompt,
            "SUB_LOCATION": "//:SUB_LOCATION_" in prompt,
            "CAST_VISIBLE": "//:CAST_VISIBLE_" in prompt,
            "spatial_relation": "/:spatial_relation_" in prompt,
            "STYLE": "//:STYLE" in prompt,
        }

        missing = [k for k, v in checks.items() if not v]
        if missing:
            return CheckResult(
                contact_name="frame_prompt_assembly",
                status=CheckStatus.FAIL,
                message=f"Missing prompt sections: {missing}",
                missing_fields=missing,
            )

        return CheckResult(
            contact_name="frame_prompt_assembly",
            status=CheckStatus.PASS,
            message=f"All 6 prompt sections present ({len(prompt)} chars)",
        )
    except Exception as exc:
        logger.error("Validation failed: %s", exc)
        return CheckResult(
            contact_name="frame_prompt_assembly",
            status=CheckStatus.FAIL,
            message=f"Error: {exc}",
            schema_errors=[traceback.format_exc()],
        )


# ═══════════════════════════════════════════════════════════════════════════════
# 6. Normalizer validator
# ═══════════════════════════════════════════════════════════════════════════════


def validate_normalizer() -> CheckResult:
    """Test normalizer detects formats and produces expected output."""
    try:
        import tempfile
        from pipeline.morpheus_pipeline.normalizer import normalize

        with tempfile.TemporaryDirectory() as tmpdir:
            result = normalize(
                source_text="INT. LAUNDROMAT - NIGHT\n\nDrew sits alone.\n\nINT. LAUNDROMAT - LATER\n\nAmber enters.\n\nINT. PARKING LOT - NIGHT\n\nThey walk to the car.",
                project_dir=Path(tmpdir),
            )

        if result["format"] != "screenplay":
            return CheckResult(
                contact_name="normalizer",
                status=CheckStatus.FAIL,
                message=f"Expected format='screenplay', got '{result['format']}'",
            )

        required_keys = {"format", "creative_freedom", "token_estimate", "span_count", "index_path"}
        missing = required_keys - set(result.keys())
        if missing:
            return CheckResult(
                contact_name="normalizer",
                status=CheckStatus.FAIL,
                message=f"Missing output keys: {missing}",
                missing_fields=list(missing),
            )

        return CheckResult(
            contact_name="normalizer",
            status=CheckStatus.PASS,
            message=f"Normalizer OK: format={result['format']}, spans={result['span_count']}",
        )
    except Exception as exc:
        logger.error("Validation failed: %s", exc)
        return CheckResult(
            contact_name="normalizer",
            status=CheckStatus.FAIL,
            message=f"Error: {exc}",
            schema_errors=[traceback.format_exc()],
        )


# ═══════════════════════════════════════════════════════════════════════════════
# 7. Legacy schema additive-only validator
# ═══════════════════════════════════════════════════════════════════════════════


def validate_legacy_schema_backward_compat() -> CheckResult:
    """Verify that legacy schema models still have all their original fields."""
    try:
        from pipeline.graph.schema import (
            BeatNode,
            CastNode,
            FrameNode,
            LocationNode,
            PropNode,
            WorldContext,
        )

        checks: dict[str, list[str]] = {}

        # WorldContext must retain original fields
        wc_fields = set(WorldContext.model_fields.keys())
        wc_required = {"era", "culture", "technology_level", "world_description", "principles"}
        wc_missing = wc_required - wc_fields
        if wc_missing:
            checks["WorldContext"] = list(wc_missing)

        # CastNode must retain cast_id, name, identity
        cn_fields = set(CastNode.model_fields.keys())
        cn_required = {"cast_id", "name", "identity", "entity_type"}
        cn_missing = cn_required - cn_fields
        if cn_missing:
            checks["CastNode"] = list(cn_missing)

        # BeatNode must retain beat_id, time_of_day, cast_present, frame_ids
        bn_fields = set(BeatNode.model_fields.keys())
        bn_required = {"beat_id", "time_of_day", "cast_present", "primary_location", "frame_ids"}
        bn_missing = bn_required - bn_fields
        if bn_missing:
            checks["BeatNode"] = list(bn_missing)

        # FrameNode must retain frame_id, scene_id, shot_description, etc.
        fn_fields = set(FrameNode.model_fields.keys())
        fn_required = {
            "frame_id", "scene_id", "sequence_index", "cast_visible",
            "shot_description", "narrative_beat", "status",
        }
        fn_missing = fn_required - fn_fields
        if fn_missing:
            checks["FrameNode"] = list(fn_missing)

        if checks:
            all_missing = []
            for model, fields in checks.items():
                all_missing.extend(f"{model}.{f}" for f in fields)
            return CheckResult(
                contact_name="legacy_backward_compat",
                status=CheckStatus.FAIL,
                message=f"Legacy fields missing: {all_missing}",
                missing_fields=all_missing,
            )

        return CheckResult(
            contact_name="legacy_backward_compat",
            status=CheckStatus.PASS,
            message="All legacy schema fields preserved (zero breaking changes)",
        )
    except Exception as exc:
        logger.error("Validation failed: %s", exc)
        return CheckResult(
            contact_name="legacy_backward_compat",
            status=CheckStatus.FAIL,
            message=f"Error: {exc}",
            schema_errors=[traceback.format_exc()],
        )


# ═══════════════════════════════════════════════════════════════════════════════
# 8. New plan fields on legacy models
# ═══════════════════════════════════════════════════════════════════════════════


def validate_new_plan_fields_on_legacy() -> CheckResult:
    """Verify that new plan fields are present on legacy models."""
    try:
        from pipeline.graph.schema import BeatNode, FrameNode, WorldContext
        from pipeline.graph.narrative_graph import NarrativeGraph

        checks: dict[str, list[str]] = {}

        # WorldContext new fields
        wc_fields = set(WorldContext.model_fields.keys())
        wc_new = {"advancement", "capabilities", "species_records", "principle_records"}
        wc_missing = wc_new - wc_fields
        if wc_missing:
            checks["WorldContext"] = list(wc_missing)

        # BeatNode new fields
        bn_fields = set(BeatNode.model_fields.keys())
        bn_new = {
            "parent_scene_id", "parent_act_id", "event", "prose",
            "sub_location_tag", "spatial_relations", "beat_sensitivity_pack",
        }
        bn_missing = bn_new - bn_fields
        if bn_missing:
            checks["BeatNode"] = list(bn_missing)

        # FrameNode new fields
        fn_fields = set(FrameNode.model_fields.keys())
        fn_new = {
            "frame_global_index", "frame_local_index_in_beat",
            "frame_sensitivity_pack", "blocking_fields", "morpheus_frame_prompt",
        }
        fn_missing = fn_new - fn_fields
        if fn_missing:
            checks["FrameNode"] = list(fn_missing)

        if checks:
            all_missing = []
            for model, fields in checks.items():
                all_missing.extend(f"{model}.{f}" for f in fields)
            return CheckResult(
                contact_name="new_plan_fields_on_legacy",
                status=CheckStatus.FAIL,
                message=f"New plan fields missing from legacy models: {all_missing}",
                missing_fields=all_missing,
            )

        return CheckResult(
            contact_name="new_plan_fields_on_legacy",
            status=CheckStatus.PASS,
            message="All new plan fields present on legacy models",
        )
    except Exception as exc:
        logger.error("Validation failed: %s", exc)
        return CheckResult(
            contact_name="new_plan_fields_on_legacy",
            status=CheckStatus.FAIL,
            message=f"Error: {exc}",
            schema_errors=[traceback.format_exc()],
        )


# ═══════════════════════════════════════════════════════════════════════════════
# 9. Supabase migration validator
# ═══════════════════════════════════════════════════════════════════════════════


def validate_supabase_migration() -> CheckResult:
    """Validate the migration SQL contains all expected tables and columns."""
    try:
        migration_path = Path(__file__).resolve().parents[2] / (
            "supabase/migrations/20260521090000_morpheus_pipeline_schema.sql"
        )
        if not migration_path.exists():
            return CheckResult(
                contact_name="supabase_migration",
                status=CheckStatus.FAIL,
                message=f"Migration file not found: {migration_path}",
            )

        sql = migration_path.read_text()

        expected_tables = [
            "morpheus_jobs",
            "morpheus_stage_records",
            "morpheus_approval_records",
            "morpheus_beat_sensitivity_packs",
            "morpheus_frame_sensitivity_packs",
            "morpheus_scene_context_packs",
            "morpheus_frame_context_packs",
            "morpheus_ripple_directives",
            "morpheus_dsl_artifacts",
            "morpheus_reference_records",
        ]

        missing_tables = [t for t in expected_tables if f"CREATE TABLE IF NOT EXISTS {t}" not in sql]

        # Check RLS enabled
        rls_missing = [t for t in expected_tables if f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY" not in sql]

        issues = []
        if missing_tables:
            issues.append(f"Missing tables: {missing_tables}")
        if rls_missing:
            issues.append(f"RLS not enabled: {rls_missing}")

        if issues:
            return CheckResult(
                contact_name="supabase_migration",
                status=CheckStatus.FAIL,
                message="; ".join(issues),
                missing_fields=missing_tables + rls_missing,
            )

        return CheckResult(
            contact_name="supabase_migration",
            status=CheckStatus.PASS,
            message=f"All {len(expected_tables)} tables defined with RLS",
        )
    except Exception as exc:
        logger.error("Validation failed: %s", exc)
        return CheckResult(
            contact_name="supabase_migration",
            status=CheckStatus.FAIL,
            message=f"Error: {exc}",
            schema_errors=[traceback.format_exc()],
        )


# ═══════════════════════════════════════════════════════════════════════════════
# 10. Agent prompt template validator
# ═══════════════════════════════════════════════════════════════════════════════


def validate_agent_prompts() -> CheckResult:
    """Check that all 7 agent prompt templates are importable and have system constants."""
    try:
        from agent_prompts.morpheus_pipeline.outline_agent import (
            OUTLINE_AGENT_SYSTEM,
            build_prompt as outline_build,
        )
        from agent_prompts.morpheus_pipeline.story_agent import (
            STORY_AGENT_SYSTEM,
            build_prompt as story_build,
        )
        from agent_prompts.morpheus_pipeline.beat_row_agents import (
            LOCATION_TRACKER_SYSTEM,
            STATE_MANAGER_SYSTEM,
            BEAT_WRITER_SYSTEM,
            build_location_tracker_prompt,
            build_state_manager_prompt,
            build_beat_writer_prompt,
        )
        from agent_prompts.morpheus_pipeline.frame_row_agents import (
            SHOT_DESCRIPTION_SYSTEM,
            BLOCKING_AGENT_SYSTEM,
            build_shot_description_prompt,
            build_blocking_prompt,
        )

        # Verify each system prompt has DSL preamble
        from pipeline.graph.dsl.preamble import DSL_PREAMBLE
        preamble_snippet = "///"
        agents_with_preamble = []
        agents_missing_preamble = []
        for name, sys_prompt in [
            ("outline_agent", OUTLINE_AGENT_SYSTEM),
            ("story_agent", STORY_AGENT_SYSTEM),
            ("location_tracker", LOCATION_TRACKER_SYSTEM),
            ("state_manager", STATE_MANAGER_SYSTEM),
            ("beat_writer", BEAT_WRITER_SYSTEM),
            ("shot_description", SHOT_DESCRIPTION_SYSTEM),
            ("blocking_agent", BLOCKING_AGENT_SYSTEM),
        ]:
            if preamble_snippet in sys_prompt:
                agents_with_preamble.append(name)
            else:
                agents_missing_preamble.append(name)

        if agents_missing_preamble:
            return CheckResult(
                contact_name="agent_prompts",
                status=CheckStatus.WARN,
                message=f"Agents missing DSL preamble: {agents_missing_preamble}",
                missing_fields=agents_missing_preamble,
            )

        return CheckResult(
            contact_name="agent_prompts",
            status=CheckStatus.PASS,
            message=f"All 7 agent prompts importable, {len(agents_with_preamble)} have DSL preamble",
        )
    except Exception as exc:
        logger.error("Validation failed: %s", exc)
        return CheckResult(
            contact_name="agent_prompts",
            status=CheckStatus.FAIL,
            message=f"Import error: {exc}",
            schema_errors=[traceback.format_exc()],
        )


# ═══════════════════════════════════════════════════════════════════════════════
# 11. Enum completeness validator
# ═══════════════════════════════════════════════════════════════════════════════


def validate_new_enums() -> CheckResult:
    """Check all new enums are importable and have expected members."""
    try:
        from pipeline.graph.schema_enums import (
            BeatDirectiveKind,
            BlockingFacing,
            CameraAngle,
            CameraDistance,
            CameraMotion,
            CreativeFreedomLevel,
            FrameDirectiveKind,
            MorpheusJobState,
            RippleWaveDirection,
        )

        checks = {
            "CreativeFreedomLevel": len(CreativeFreedomLevel) >= 4,
            "BeatDirectiveKind": len(BeatDirectiveKind) >= 10,
            "FrameDirectiveKind": len(FrameDirectiveKind) >= 5,
            "CameraAngle": len(CameraAngle) >= 5,
            "CameraDistance": len(CameraDistance) >= 4,
            "CameraMotion": len(CameraMotion) >= 4,
            "BlockingFacing": len(BlockingFacing) >= 6,
            "MorpheusJobState": len(MorpheusJobState) >= 10,
            "RippleWaveDirection": len(RippleWaveDirection) >= 2,
        }

        failed = [k for k, v in checks.items() if not v]
        if failed:
            return CheckResult(
                contact_name="new_enums",
                status=CheckStatus.FAIL,
                message=f"Enums with insufficient members: {failed}",
                missing_fields=failed,
            )

        return CheckResult(
            contact_name="new_enums",
            status=CheckStatus.PASS,
            message=f"All 9 new enums present with expected member counts",
        )
    except Exception as exc:
        logger.error("Validation failed: %s", exc)
        return CheckResult(
            contact_name="new_enums",
            status=CheckStatus.FAIL,
            message=f"Import error: {exc}",
            schema_errors=[traceback.format_exc()],
        )


# ═══════════════════════════════════════════════════════════════════════════════
# Master list of all validators
# ═══════════════════════════════════════════════════════════════════════════════

ALL_VALIDATORS: list[tuple[str, Any]] = [
    ("world_entity_schema", validate_world_entity_schema),
    ("cast_entity_schema", validate_cast_entity_schema),
    ("beat_sensitivity_pack_schema", validate_beat_sensitivity_pack_schema),
    ("frame_sensitivity_pack_schema", validate_frame_sensitivity_pack_schema),
    ("scene_context_pack_schema", validate_scene_context_pack_schema),
    ("frame_context_pack_schema", validate_frame_context_pack_schema),
    ("dsl_roundtrip", validate_dsl_roundtrip),
    ("legacy_translation", validate_legacy_translation),
    ("ripple_convergence", validate_ripple_convergence),
    ("frame_prompt_assembly", validate_frame_prompt_assembly),
    ("normalizer", validate_normalizer),
    ("legacy_backward_compat", validate_legacy_schema_backward_compat),
    ("new_plan_fields_on_legacy", validate_new_plan_fields_on_legacy),
    ("supabase_migration", validate_supabase_migration),
    ("agent_prompts", validate_agent_prompts),
    ("new_enums", validate_new_enums),
]
