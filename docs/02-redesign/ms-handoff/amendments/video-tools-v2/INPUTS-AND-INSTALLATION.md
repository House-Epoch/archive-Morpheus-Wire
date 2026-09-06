# Installation and input contract

Install this as a new video-only release. Assembly: this folder's SHARED-CONTRACT.md, then full 1_role.md, full 3_thinking.md, full 2_emit.md, then pinned task data and actual attachments. Do not append it to the old video runtime prompts. Keep the old release loadable for historical provenance, not simultaneous execution. The frame director remains ms.directors/1.0.0.

Use the original DIRECTOR-INPUTS sections CALL, PROJECT, TARGET_CLIP, STORY_SLICE, CATALOG, LOOK, CONTINUITY, MEDIA, BOARDS, EXECUTION, USER_NOTES. In CALL use prompt_release=ms.video-tools/2.0.0 and agent_role=video_director. The v2 EXECUTION.operation_options replaces the old at-most-one-option-per-operation restriction: unique route_id/profile pairs may share an operation. All other story, lock, complete context and evidence requirements persist. Do not run this through the old assembler without upgrading its release, option validation and output wrapper handling.

Each profile declares permitted_visual_modes and annotated_board_allowed, plus the detailed tool card fields in the companion research document. The chosen mode must appear in permitted_visual_modes. The runtime preflights all API mutual exclusions, duration/size limits, reference roles and tariff/permission gates against the exact selected profile. The illustrative checker here covers only key boundaries, not all production integration.

BOARDS includes exact immutable board manifests with purpose, annotations, source cell hashes, branch/revision and temporal mapping. MEDIA supplies actual attachments, their canonical source and type, and representation/full-video versus samples. A video-aware caller must supply actual clip/audio transport supported by the director model or accurately scoped samples and observations; reusing the still-only prepare_image_director does not satisfy this contract.

The new outer wrapper has three keys: format, selection, envelope. Existing inner envelope/VideoDirection schemas stay at 1.0.0. Strip only the wrapper when invoking existing semantic validation; validate selection independently, then bind selection plus envelope into one immutable request digest. Run permissions and exact-selection validation against the target ClipIntent. There is no downgrade fallback that silently discards a v2 selection. Non-ready responses remain non-executable.

The director does not choose arbitrary output duration mappings or audio bindings: it chooses among supplied profile IDs whose settings and timing conversion are already pinned. Unrepresentable edit/extension/voice choices require a producer/profile change. No default extra selector LLM call is introduced.

Regenerate leaf 2 from canonical schema when contracts change; do not hand-edit generated field shapes. This is a proposed release with structural examples, not a certified deployment. The full existing image/video media quality gates plus the new route/board tests must pass before enabling it.
