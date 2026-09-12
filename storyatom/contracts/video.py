"""Video tool selection over exact authored intent and runtime evidence.

These checks do not establish cloud access, acceptance, current budget or route
quality. The caller supplies authenticated manifests; dispatch must recheck the
durable fence and the selected profile's complete native input contract.
"""
from __future__ import annotations

import math
import re

from . import require, validate
from .direction import validate_direction


def _index(rows: list[dict], key: str, code: str) -> dict:
    require(isinstance(rows, list) and all(isinstance(row, dict) for row in rows), code, "/" + key, "explicit manifest list required")
    ids = [row.get(key) for row in rows]
    require(all(isinstance(value, str) and value for value in ids), code, "/" + key, "exact identities required")
    require(len(set(ids)) == len(ids), code, "/" + key, "duplicate identity")
    return dict(zip(ids, rows))


def validate_options(options: list[dict]) -> None:
    require(isinstance(options, list), "INVALID_PROFILE", "/operation_options", "explicit profile list required")
    identities = []
    for option in options:
        require(isinstance(option, dict), "INVALID_PROFILE", "/operation_options", "profile object required")
        identity = (option.get("route_id"), option.get("request_profile_id"))
        require(all(isinstance(value, str) and value for value in identity), "INVALID_PROFILE", "/operation_options", "route and profile IDs required")
        identities.append(identity)
        validate("ProviderCapability", option.get("capability"))
        modes = option.get("permitted_visual_modes")
        require(isinstance(modes, list) and bool(modes) and all(mode in (
            "single_frame", "reference_set", "storyboard", "video_source", "editorial") for mode in modes)
            and len(modes) == len(set(modes)), "INVALID_PROFILE", "/permitted_visual_modes", "unique supported modes required")
        require(type(option.get("enabled")) is bool and type(option.get("annotated_board_allowed")) is bool,
                "INVALID_PROFILE", "/operation_options", "explicit enablement and annotation policy required")
    require(len(identities) == len(set(identities)), "DUPLICATE_PROFILE", "/operation_options", "route/profile pairs must be unique")


def validate_video_tool_decision(decision: dict, *, intent: dict, context: dict,
        decision_id: str, binding_ids: list[str], operation_options: list[dict],
        media: list[dict], boards: list[dict], continuity: dict,
        pinned_references: list[dict] | None = None,
        director_contract_version: str | None = None) -> None:
    """Validate the outer selection and unchanged inner direction together.

    MEDIA rows describe bytes actually supplied to the director. `accepted`
    comes from the cloud acceptance snapshot, never from model output. A sampled
    predecessor row uses its sample artifact ID; its source video is a separate
    row with `representation=temporal_samples` and no provider-input roles.
    """
    from .director_semantics import contract_type
    validate(contract_type("VideoToolDecision", director_contract_version), decision)
    validate_direction(decision["envelope"], intent=intent, context=context,
        decision_id=decision_id, binding_ids=binding_ids, pinned_references=pinned_references,
        director_contract_version=director_contract_version)
    if decision["envelope"]["status"] != "ready":
        return
    validate_options(operation_options)
    selection, result = decision["selection"], decision["envelope"]["result"]
    matches = [option for option in operation_options if (option["route_id"], option["request_profile_id"]) ==
               (selection["route_id"], selection["request_profile_id"])]
    require(len(matches) == 1, "UNKNOWN_PROFILE", "/selection", "choose one exact offered profile")
    option = matches[0]
    require(option["enabled"] and option.get("eligibility") == "eligible", "INELIGIBLE_PROFILE", "/selection", "selected profile must be enabled and eligible")
    capability = option["capability"]
    require(result["operation"] == capability["operation"], "OPERATION_MISMATCH", "/operation", "operation must match selected profile")
    mode = selection["visual_input_mode"]
    require(mode in option["permitted_visual_modes"], "UNSUPPORTED_VISUAL_MODE", "/selection/visual_input_mode", "profile does not support selected mode")
    duration = result["target_duration_ms"]
    if not director_contract_version:
        require(capability["min_output_duration_ms"] <= duration <= capability["max_output_duration_ms"], "DURATION_RANGE", "/target_duration_ms", "generation duration outside selected capability")
    else:
        from .director_semantics import duration_range_intersects
        require(duration_range_intersects(intent['duration_authority'], capability),
                'CAPABILITY_BLOCK', '/selection', 'provider range has no duration inside Story Atom authority')
    # V2 semantic target remains distinct from provider execution duration.
    # The consumer must prove a legal supported duration before reservation.

    attached = _index(media, "artifact_id", "INVALID_MEDIA")
    board_index = _index(boards, "artifact_id", "INVALID_BOARD")
    selected = result["selected_frame_ids"]
    selected_sources = {}
    for frame_id in selected:
        sources = [row for row in media if frame_id in row.get("source_ids", []) and row.get("accepted") is True
                   and row.get("media_type", "").startswith("image/") and row.get("representation") == "full_media"
                   and row.get("artifact_id") not in board_index
                   and any(role in row.get("allowed_reference_roles", []) for role in ("opening_anchor", "closing_anchor", "action_beat", "montage_cut"))]
        require(len(sources) == 1, "ACCEPTED_FRAME_REQUIRED", "/selected_frame_ids", "each selected frame needs one exact accepted clean image")
        selected_sources[frame_id] = sources[0]
    previous = (continuity.get("previous_clip_artifact_id"), continuity.get("previous_observation_id"))
    require((previous[0] is None) == (previous[1] is None), "OBSERVATION_REQUIRED", "/continuity", "predecessor and observation must be paired")
    require((result["previous_clip_artifact_id"], result["previous_observation_id"]) == previous,
            "STALE_PREDECESSOR", "/previous_clip_artifact_id", "predecessor differs from pinned continuity")
    require(previous[0] is None or (previous[0] in context["prior_accepted_artifact_ids"] and previous[1] in context["observation_ids"]),
            "STALE_PREDECESSOR", "/previous_observation_id", "predecessor must belong to pinned context")

    references = result["references"]
    for reference in references:
        artifact = attached.get(reference["artifact_id"])
        require(artifact is not None and artifact.get("representation") == "full_media", "REFERENCE_NOT_ATTACHED", "/references", "provider references require actual full media")
        require(reference["role"] in artifact.get("allowed_reference_roles", []), "REFERENCE_ROLE", "/references", "reference role not allowed for supplied artifact")
        require(reference["artifact_id"] not in board_index or reference["role"] == "storyboard",
                "BOARD_BINDING", "/references", "a board cannot masquerade as a clean image reference")
        variant = reference["variant_id"]
        require(variant is None or (variant in artifact.get("source_ids", []) and variant in intent["eligible_variant_ids"]),
                "INELIGIBLE_VARIANT", "/references", "variant must own supplied artifact and be eligible")
        if reference["role"] in ("opening_anchor", "closing_anchor", "action_beat"):
            require(artifact["artifact_id"] in {row["artifact_id"] for row in selected_sources.values()},
                    "FRAME_SELECTION", "/references", "frame anchor must be a selected accepted frame")
        if reference["role"] == "storyboard":
            require(mode == "storyboard" and reference["artifact_id"] == selection["board_artifact_id"],
                    "BOARD_BINDING", "/references", "storyboard binding must be the selected board")
    image_count = sum(attached[reference["artifact_id"]]["media_type"].startswith("image/") for reference in references)
    require(image_count <= capability["max_input_images"], "REFERENCE_LIMIT", "/references", "image count exceeds selected capability")
    roles = [reference["role"] for reference in references]
    operation = result["operation"]
    if operation == "image_to_video":
        require(mode == "single_frame" and roles == ["opening_anchor"], "OPENING_ANCHOR_REQUIRED", "/references", "image-to-video needs one clean opening frame")
    if operation == "temporal_anchors":
        require(capability["supports_temporal_anchors"] and roles.count("opening_anchor") == 1 and roles.count("closing_anchor") == 1,
                "TEMPORAL_ANCHORS_REQUIRED", "/references", "verified temporal anchors require opening and closing images")
    if intent["opening_frame_id"] and "opening_anchor" in roles:
        expected = selected_sources[intent["opening_frame_id"]]["artifact_id"]
        require(all(reference["artifact_id"] == expected for reference in references if reference["role"] == "opening_anchor"),
                "FRAME_SELECTION", "/references", "opening anchor differs from authored opening frame")
    if operation in ("edit_video", "extend"):
        require(mode == "video_source" and any(attached[reference["artifact_id"]]["media_type"].startswith("video/") for reference in references),
                "VIDEO_SOURCE_REQUIRED", "/references", "edit and extension require actual source video")
    if mode == "storyboard":
        require(not capability["first_frame_conditioning"], "BOARD_AS_OPENING_FRAME", "/selection", "a board cannot be first-frame conditioning")
        board_id = selection["board_artifact_id"]
        require(any(reference["artifact_id"] == board_id and reference["role"] == "storyboard" for reference in references),
                "BOARD_BINDING_MISSING", "/references", "selected board needs its storyboard binding")
        board = board_index.get(board_id)
        require(board is not None, "BOARD_MANIFEST_REQUIRED", "/boards", "exact board manifest required")
        _validate_board(board, attached[board_id], selected_sources, selected, context, intent, option)


def _validate_board(board, artifact, selected_sources, selected, context, intent, option):
    require(board.get("purpose") == "provider_guidance", "BOARD_PURPOSE", "/boards", "analysis boards are not provider guidance")
    require(board.get("branch_id") == context["revision"]["branch_id"] and board.get("board_revision") == context["revision"]["board_revision"],
            "STALE_BOARD", "/boards", "board belongs to another branch or revision")
    require(board.get("sha256") == artifact.get("sha256") and re.fullmatch(r"[a-f0-9]{64}", board.get("sha256", "")) is not None,
            "BOARD_HASH", "/boards", "board hash differs from attached bytes")
    annotation = board.get("annotation_mode")
    require(annotation in ("none", "minimal_labels") and (annotation == "none" or option["annotated_board_allowed"]),
            "BOARD_ANNOTATION", "/boards", "annotation mode unsupported by this profile")
    cells = board.get("cells")
    cell_index = _index(cells, "cell_id", "INVALID_BOARD_CELL")
    order = board.get("reading_order")
    require(isinstance(order, list) and bool(order) and len(order) == len(set(order)) and set(order) == set(cell_index),
            "BOARD_ORDER", "/boards/reading_order", "reading order must contain every cell exactly once")
    frame_order = []
    for cell_id in order:
        cell = cell_index[cell_id]
        source = selected_sources.get(cell.get("frame_id"))
        require(source is not None and cell.get("source_artifact_id") == source["artifact_id"] and cell.get("source_sha256") == source["sha256"],
                "BOARD_SOURCE", "/boards/cells", "cell must derive from the exact selected accepted source")
        frame_order.append(cell["frame_id"])
        for key in ("chr_ids", "entity_ids", "state_ids"):
            values = cell.get(key)
            require(isinstance(values, list) and all(isinstance(value, str) and value for value in values) and len(values) == len(set(values)),
                    "BOARD_CELL_MAPPING", "/boards/cells/" + key, "explicit unique canonical mapping required")
            require(key in source and values == source[key], "BOARD_CELL_MAPPING", "/boards/cells/" + key,
                    "cell mapping must match the accepted source's canonical metadata")
        require(bool(cell["chr_ids"]) and set(cell["chr_ids"]) <= set(intent["chr_ids"]),
                "BOARD_CELL_MAPPING", "/boards/cells/chr_ids", "cell must be within authored clip chronology")
        bbox = cell.get("bbox")
        require(isinstance(bbox, list) and len(bbox) == 4 and all(type(value) in (int, float) and math.isfinite(value) for value in bbox),
                "BOARD_CELL_BOUNDS", "/boards/cells/bbox", "normalized rectangle required")
        x, y, width, height = bbox
        require(0 <= x < 1 and 0 <= y < 1 and width > 0 and height > 0 and x + width <= 1 and y + height <= 1,
                "BOARD_CELL_BOUNDS", "/boards/cells/bbox", "cell rectangle leaves board bounds")
    require(frame_order == [frame for frame in selected if frame in frame_order], "BOARD_ORDER", "/boards/cells", "board cells must preserve selected frame order without duplication")
