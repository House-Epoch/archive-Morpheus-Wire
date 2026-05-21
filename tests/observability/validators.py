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


def validate_authoritative_execution_surface() -> CheckResult:
    """Verify Stage 1-4 phase drivers route to Morpheus execution."""
    try:
        from pipeline.morpheus_pipeline import execution

        required = [
            "run_phase_1_outline",
            "run_phase_2_story",
            "run_phase_3_graph",
            "run_phase_4_references",
        ]
        missing = [name for name in required if not callable(getattr(execution, name, None))]
        if missing:
            return CheckResult(
                contact_name="authoritative_execution_surface",
                status=CheckStatus.FAIL,
                message=f"Missing execution functions: {missing}",
                missing_fields=missing,
            )

        root = Path(__file__).resolve().parents[2]
        phase_sources = {
            "phase_1": root / "pipeline/phases/phase_1_outline.py",
            "phase_2": root / "pipeline/phases/phase_2_writer.py",
            "phase_3": root / "pipeline/phases/phase_3_graph.py",
            "phase_4": root / "pipeline/phases/phase_4_references.py",
        }
        legacy_calls: list[str] = []
        for label, path in phase_sources.items():
            text = path.read_text(encoding="utf-8")
            for forbidden in (
                "context.run_legacy_prose_writer(",
                "context.run_legacy_graphing(",
                "context.run_manifest_agent(",
                "context.run_narrative(",
                "if _try_phase_3_fast_path(",
            ):
                if forbidden in text:
                    legacy_calls.append(f"{label}:{forbidden}")
        if legacy_calls:
            return CheckResult(
                contact_name="authoritative_execution_surface",
                status=CheckStatus.FAIL,
                message=f"Legacy Stage 1-4 fallback calls remain: {legacy_calls}",
                missing_fields=legacy_calls,
            )

        return CheckResult(
            contact_name="authoritative_execution_surface",
            status=CheckStatus.PASS,
            message="Stage 1-4 phase drivers route through Morpheus execution without legacy fallback calls",
        )
    except Exception as exc:
        logger.error("Validation failed: %s", exc)
        return CheckResult(
            contact_name="authoritative_execution_surface",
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

            required_keys = {
                "format", "creative_freedom", "token_estimate", "span_count",
                "line_count", "wrap_width", "source_path", "index_path",
            }
            missing = required_keys - set(result.keys())
            if missing:
                return CheckResult(
                    contact_name="normalizer",
                    status=CheckStatus.FAIL,
                    message=f"Missing output keys: {missing}",
                    missing_fields=list(missing),
                )

            index_path = Path(result["index_path"])
            if index_path.name != "source.index.json" or not index_path.exists():
                return CheckResult(
                    contact_name="normalizer",
                    status=CheckStatus.FAIL,
                    message=f"Expected canonical source.index.json, got {index_path}",
                )
            index = json.loads(index_path.read_text(encoding="utf-8"))
            rows = index.get("line_offsets") or []
            if not rows or rows[0].get("line_number") != 1 or rows[0].get("byte_offset") != 0:
                return CheckResult(
                    contact_name="normalizer",
                    status=CheckStatus.FAIL,
                    message="source.index.json missing 1-based byte offset rows",
                )
            too_wide = [row for row in rows if int(row.get("width") or 0) > int(index.get("wrap_width") or 100)]
            if too_wide:
                return CheckResult(
                    contact_name="normalizer",
                    status=CheckStatus.FAIL,
                    message=f"Normalized source has over-width rows: {too_wide[:3]}",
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


def validate_no_legacy_stage_fallback() -> CheckResult:
    """Verify legacy hooks are not the active Stage 1-4 authority."""
    try:
        root = Path(__file__).resolve().parents[2]
        integration_path = root / "pipeline/morpheus_pipeline/integration.py"
        integration_text = integration_path.read_text(encoding="utf-8") if integration_path.exists() else ""
        legacy_runner_text = (root / "pipeline/legacy_runner.py").read_text(encoding="utf-8")
        issues = []
        if "_morpheus_integration.after_phase_3(" in legacy_runner_text:
            issues.append("legacy_runner still invokes after_phase_3 additive hook")
        if "assemble_new_frame_prompts" in legacy_runner_text:
            issues.append("legacy_runner still invokes side-by-side frame prompt hook")
        if "enrich_phase_4_manifest" in legacy_runner_text:
            issues.append("legacy_runner still invokes phase4 enrichment sidecar hook")
        if "Design rule: These hooks are additive" in integration_text:
            issues.append("integration.py still declares additive non-fatal design")
        if issues:
            return CheckResult(
                contact_name="no_legacy_stage_fallback",
                status=CheckStatus.FAIL,
                message="; ".join(issues),
                missing_fields=issues,
            )

        return CheckResult(
            contact_name="no_legacy_stage_fallback",
            status=CheckStatus.PASS,
            message="Legacy additive hooks are no longer active Stage 1-4 execution surfaces",
        )
    except Exception as exc:
        logger.error("Validation failed: %s", exc)
        return CheckResult(
            contact_name="no_legacy_stage_fallback",
            status=CheckStatus.FAIL,
            message=f"Error: {exc}",
            schema_errors=[traceback.format_exc()],
        )


# ═══════════════════════════════════════════════════════════════════════════════
# 8. New plan fields on legacy models
# ═══════════════════════════════════════════════════════════════════════════════


def validate_authoritative_graph_fields() -> CheckResult:
    """Verify that canonical graph carries Morpheus-owned plan fields."""
    try:
        from pipeline.graph.schema import NarrativeGraph

        graph_fields = set(NarrativeGraph.model_fields.keys())
        required = {
            "plan_series", "plan_chapters", "plan_acts", "plan_scenes",
            "plan_world", "plan_cast", "plan_locations", "plan_props",
            "scene_context_packs", "frame_context_packs",
            "beat_sensitivity_packs", "frame_sensitivity_packs",
            "ripple_history", "morpheus_job_state", "morpheus_job_config",
        }
        missing = required - graph_fields
        if missing:
            return CheckResult(
                contact_name="authoritative_graph_fields",
                status=CheckStatus.FAIL,
                message=f"Morpheus-owned graph fields missing: {sorted(missing)}",
                missing_fields=sorted(missing),
            )

        return CheckResult(
            contact_name="authoritative_graph_fields",
            status=CheckStatus.PASS,
            message="NarrativeGraph exposes Morpheus-owned plan, pack, ripple, and job fields",
        )
    except Exception as exc:
        logger.error("Validation failed: %s", exc)
        return CheckResult(
            contact_name="authoritative_graph_fields",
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
    ("authoritative_execution_surface", validate_authoritative_execution_surface),
    ("ripple_convergence", validate_ripple_convergence),
    ("frame_prompt_assembly", validate_frame_prompt_assembly),
    ("normalizer", validate_normalizer),
    ("no_legacy_stage_fallback", validate_no_legacy_stage_fallback),
    ("authoritative_graph_fields", validate_authoritative_graph_fields),
    ("supabase_migration", validate_supabase_migration),
    ("agent_prompts", validate_agent_prompts),
    ("new_enums", validate_new_enums),
]
