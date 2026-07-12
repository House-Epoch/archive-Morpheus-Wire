"""UI-facing workspace snapshot helpers for Morpheus runtime projects."""

from __future__ import annotations

import json
import logging
import re
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

from media.paths import (
    cast_composite_path,
    cast_composites_dir,
    frame_composed_dir,
    frame_video_path,
    location_primary_dir,
    location_primary_path,
    prop_generated_dir,
    prop_image_path,
    video_clips_dir,
)
from web.workspace_state import (
    _WORKSPACE_SNAPSHOT_CACHE,
    _WORKSPACE_SNAPSHOT_CACHE_MAX_SIZE,
    _WORKSPACE_SNAPSHOT_TTL_SECONDS,
    _normalize_pipeline_invalidations,
    _workspace_snapshot_cache_key,
    _workspace_snapshot_signature,
    append_ui_event,
    clear_pipeline_invalidations,
    dirty_pipeline_phases,
    invalidate_workspace_snapshot_cache,
    load_json,
    load_pipeline_invalidations,
    load_timeline_overrides,
    load_ui_events,
    load_workspace_state,
    mark_pipeline_invalidation,
    mark_project_file_change,
    read_text,
    rewind_manifest_phases,
    save_timeline_overrides,
    save_workspace_state,
    timeline_overrides_path,
    ui_event_log_path,
    ui_phase_report_path,
    workspace_state_path,
)
from web.workspace_sources import (
    _build_source_documents,
    _read_source_document_text,
)
from web.workspace_utils import (
    _graph_registry,
    _safe_float,
    _safe_int,
    _sentence_limited_summary,
)
from web.workspace_dialogue import (
    _build_dialogue_blocks,
    _frame_dialogue_records_from_graph,
    _graph_dialogue_lines,
)
from web.workspace_chat import _build_chat_history
from web.workspace_schema import detect_schema_staleness, refresh_schema
from web.workspace_cover import (
    _PROJECT_COVER_IMAGE_REL,
    _PROJECT_COVER_META_REL,
    _PROJECT_COVER_SUMMARY_REL,
    _load_project_cover_meta,
    _manifest_phase_complete,
    _manifest_project_cover,
    _project_cover_known,
    _project_cover_rel,
)
from web.workspace_context_review import (
    _context_review_entity_image,
    _context_review_field,
    write_context_review_from_graph,
)
from web.workspace_entities import (
    _build_cast_state_variants,
    _build_cast_variant_entities,
    _build_entities,
    _build_prop_state_variants,
    _completed_reference_entity_count,
    _entity_story_summary,
    _expected_reference_entity_count,
    _graph_entity_records,
)
from web.workspace_frame_context import build_frame_context
from web.workspace_concept import _build_creative_concept
from web.workspace_media import (
    _IMAGE_ASSET_SUFFIXES,
    _annotate_timeline_video_pushes,
    _asset_available,
    _build_expanded_frame,
    _entity_path_candidates,
    _manifest_frame_map,
    _relative_image_path_from_url,
    _resolve_entity_image_display_rel,
    _resolve_entity_image_rel,
    _resolve_existing_rel_path,
    _resolve_frame_image_display_rel,
    _resolve_frame_image_rel,
    _resolve_frame_video_rel,
    _resolve_path_with_variants,
    _video_push_base_id,
)
from web.workspace_timeline import (
    _build_beat_frame_sets,
    _build_storyboard_frames,
    _build_timeline_frames,
    _materialized_manifest_frames,
    _prompt_path,
    _prop_ids_for_frame,
    _sequence_for_frame,
    _visible_cast_ids_for_frame,
)
from web.workspace_outline import (
    _build_outline_bible,
    _build_outline_scene_packs,
    _build_outline_sections,
    _build_skeleton_plan,
    _camel_summary,
    _graph_outline_frames_by_beat,
    _legacy_outline_beat_lines,
    _location_name_map_from_bible,
    _manifest_field_refs,
    _manifest_field_value,
    _manifest_outline_frames,
    _manifest_outline_items,
    _merge_outline_main_fields,
    _outline_block_after_tag,
    _outline_bool,
    _outline_cam,
    _outline_csv,
    _outline_entity_cards,
    _outline_entity_cards_from_graph,
    _outline_frame_child_block_after_tag,
    _outline_frame_dialogue_line,
    _outline_frame_dialogue_records,
    _outline_frame_dialogue_text,
    _outline_scene_blocks,
    _outline_section_text,
    _outline_scene_projection,
    _outline_summary_conditions,
    _parse_outline_embedded_fields,
    _parse_outline_frames,
    _parse_outline_slash_fields,
    _parse_outline_tag_fields,
    _parse_scene_drafts,
    _scene_items_from_scene_packs,
    _unique_warnings,
)
from web.workspace_phase_status import (
    CHECKPOINT_PROGRESS,
    PHASE_SEGMENTS,
    PHASE_WEIGHTS,
    _active_phase_detail,
    _compute_active_phase_detail,
    _frame_has_core_enrichment,
    _lookup_nested,
    _manifest_export_path,
    _phase_1_progress_value,
    _phase_1_scene_state,
    _phase_checkpoint_path,
    _phase_progress_value,
    _phase_weight_cumulative,
    _pipeline_job_stalled_seconds,
    _safe_ratio,
    _status_from_phase_files,
    _sub_progress,
    derive_pipeline_blocked,
    is_phase_artifact_complete,
    load_phase_checkpoint,
    phase_completion_state,
    pipeline_artifact_progress,
    pipeline_runtime_progress,
    resolve_clean_phase_status,
    resolve_dirty_phase_status,
)
from web.workspace_ui_report import (
    _artifact_stats,
    _route_stats,
    _ui_break_findings,
    build_ui_phase_report,
    classify_ui_gate,
    load_ui_phase_report,
    write_ui_phase_report,
)
from web.workspace_project_summary import (
    _build_project_summary,
    _project_selection_description,
)
from web.workspace_snapshot import (
    _build_workspace_snapshot_uncached,
    build_workspace_snapshot,
)
from web.workspace_assets import (
    entity_upload_path,
    frame_upload_path,
    project_file_url as _project_file_url,
)
from web.workspace_graph import (
    attach_entity_image,
    clear_review_entity_changes,
    create_graph_node,
    delete_graph_node,
    get_graph_node,
    graph_collection_name,
    load_graph,
    load_review_entity_changes,
    patch_graph_node,
    record_review_entity_change,
    save_graph,
)
from web.workspace_graph_data import load_workspace_graph_data as _graph_data
