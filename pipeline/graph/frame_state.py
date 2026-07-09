"""R1 — Single canonical per-frame state store.

**Registry is SoT:** ``NarrativeGraph.frames[frame_id]`` is the only durable
home for FrameNode story/spatial fields.

**Prompt views are derived:** ``FramePromptNode`` may cache prompt media and
text, but must not carry a divergent embedded ``FrameNode``. On write we
update the registry and rebind/clear ``frame_prompt_nodes[id].frame`` so it
points at (or mirrors) the registry node.

Confirm:
  * single write path: :func:`write_frame` / :func:`upsert_frame_node`
  * :func:`assert_no_dual_frame_mismatch` for fixtures
"""

from __future__ import annotations

import logging
from typing import Any, Mapping, MutableMapping, Optional, Sequence, Union

logger = logging.getLogger("morpheuswire.frame_state")

# Fields compared for dual-mismatch (story/spatial geometry — not media paths)
_MISMATCH_KEYS = (
    "camera_facing",
    "shot_description",
    "background_visual_description",
    "lighting",
    "emotion",
    "location_id",
    "parent_beat_id",
    "scene_id",
    "narrative_beat",
    "rank",
    "is_hero_camera",
    "include_in_video",
)


def get_frame(graph: Any, frame_id: str) -> Any:
    """Return FrameNode from the registry only."""
    frames = getattr(graph, "frames", None) or {}
    if not isinstance(frames, Mapping):
        return None
    return frames.get(str(frame_id))


def list_frame_ids(graph: Any) -> list[str]:
    order = list(getattr(graph, "frame_order", None) or [])
    frames = getattr(graph, "frames", None) or {}
    if order:
        return [fid for fid in order if fid in frames]
    return list(frames.keys()) if isinstance(frames, Mapping) else []


def upsert_frame_node(
    graph: Any,
    frame: Any,
    *,
    writer: str = "frame_state",
    sync_prompt_view: bool = True,
) -> str:
    """Insert/replace a FrameNode in the registry (canonical write)."""
    from pipeline.graph.schema import FrameNode

    if isinstance(frame, FrameNode):
        node = frame
    elif isinstance(frame, Mapping):
        node = FrameNode.model_validate(dict(frame))
    else:
        raise TypeError(f"expected FrameNode or mapping, got {type(frame)!r}")

    fid = str(node.frame_id or "").strip()
    if not fid:
        raise ValueError("FrameNode.frame_id required")

    if not hasattr(graph, "frames") or graph.frames is None:
        graph.frames = {}
    graph.frames[fid] = node

    order = list(getattr(graph, "frame_order", None) or [])
    if fid not in order:
        order.append(fid)
        graph.frame_order = order

    # Parent beat index
    beat_id = str(getattr(node, "parent_beat_id", None) or getattr(node, "beat_id", None) or "")
    beats = getattr(graph, "beats", None) or {}
    if beat_id and isinstance(beats, Mapping) and beat_id in beats:
        beat = beats[beat_id]
        fids = list(getattr(beat, "frame_ids", None) or [])
        if fid not in fids:
            fids.append(fid)
            try:
                beat.frame_ids = fids
            except Exception:  # noqa: BLE001
                pass

    if sync_prompt_view:
        rebind_frame_prompt_view(graph, fid)

    # Light audit trail on graph meta when present
    try:
        meta = dict(getattr(graph, "meta", None) or {})
        meta["last_frame_write"] = {"frame_id": fid, "writer": writer}
        if hasattr(graph, "meta"):
            graph.meta = meta
    except Exception:  # noqa: BLE001
        pass

    return fid


def write_frame(
    graph: Any,
    frame_id: str,
    fields: Optional[Mapping[str, Any]] = None,
    *,
    writer: str = "frame_state",
    create_if_missing: bool = False,
    **extra: Any,
) -> Any:
    """Patch fields onto the registry FrameNode (single writer entrypoint).

    Prefer this over ``graph.frames[id].field = …`` for new call sites.
    """
    from pipeline.graph.schema import FrameNode

    fid = str(frame_id or "").strip()
    if not fid:
        raise ValueError("frame_id required")

    existing = get_frame(graph, fid)
    patch = dict(fields or {})
    patch.update(extra)
    patch.pop("frame_id", None)

    if existing is None:
        if not create_if_missing:
            raise KeyError(f"frame {fid} not in graph.frames")
        data = {"frame_id": fid, "scene_id": patch.get("scene_id") or fid, **patch}
        node = FrameNode.model_validate(data)
    else:
        data = existing.model_dump(mode="python") if hasattr(existing, "model_dump") else dict(existing)
        data.update(patch)
        data["frame_id"] = fid
        node = FrameNode.model_validate(data)

    upsert_frame_node(graph, node, writer=writer, sync_prompt_view=True)
    return get_frame(graph, fid)


def rebind_frame_prompt_view(graph: Any, frame_id: str) -> None:
    """Point FramePromptNode.frame at registry FrameNode (or drop stale embed)."""
    fid = str(frame_id)
    frame = get_frame(graph, fid)
    prompts = getattr(graph, "frame_prompt_nodes", None)
    if not isinstance(prompts, MutableMapping) or fid not in prompts:
        return
    prompt = prompts[fid]
    if frame is None:
        return
    try:
        # Rebind to same object identity as registry when possible
        if hasattr(prompt, "frame"):
            prompt.frame = frame
        # Keep view ids aligned with registry
        if hasattr(prompt, "visible_cast_ids"):
            prompt.visible_cast_ids = list(getattr(frame, "cast_ids", None) or [])
        if hasattr(prompt, "visible_prop_ids"):
            prompt.visible_prop_ids = list(getattr(frame, "prop_ids", None) or [])
        if hasattr(prompt, "location_id"):
            prompt.location_id = str(getattr(frame, "location_id", None) or "")
        if hasattr(prompt, "parent_beat_id"):
            prompt.parent_beat_id = str(
                getattr(frame, "parent_beat_id", None) or getattr(frame, "beat_id", None) or ""
            )
    except Exception as exc:  # noqa: BLE001
        logger.debug("rebind_frame_prompt_view %s: %s", fid, exc)


def rebind_all_frame_prompt_views(graph: Any) -> int:
    """After load: rebind every prompt view to registry frames. Returns count."""
    n = 0
    for fid in list_frame_ids(graph):
        rebind_frame_prompt_view(graph, fid)
        n += 1
    return n


def _field_val(node: Any, key: str) -> Any:
    if node is None:
        return None
    if isinstance(node, Mapping):
        return node.get(key)
    return getattr(node, key, None)


def dual_frame_mismatches(graph: Any) -> list[dict[str, Any]]:
    """List frames where embedded FramePromptNode.frame diverges from registry."""
    mismatches: list[dict[str, Any]] = []
    prompts = getattr(graph, "frame_prompt_nodes", None) or {}
    if not isinstance(prompts, Mapping):
        return mismatches
    for fid, prompt in prompts.items():
        embedded = getattr(prompt, "frame", None) if prompt is not None else None
        if embedded is None:
            continue
        reg = get_frame(graph, fid)
        if reg is None:
            mismatches.append(
                {
                    "frame_id": fid,
                    "error": "prompt embed present but registry missing",
                }
            )
            continue
        # Same object → always consistent
        if embedded is reg:
            continue
        for key in _MISMATCH_KEYS:
            a, b = _field_val(reg, key), _field_val(embedded, key)
            # normalize empty
            if a is None:
                a = ""
            if b is None:
                b = ""
            if str(a) != str(b):
                mismatches.append(
                    {
                        "frame_id": fid,
                        "field": key,
                        "registry": a,
                        "embedded": b,
                    }
                )
    return mismatches


def assert_no_dual_frame_mismatch(graph: Any) -> None:
    """R1 confirm: fixture/graph must not dual-diverge."""
    bad = dual_frame_mismatches(graph)
    if bad:
        sample = bad[:5]
        raise AssertionError(
            f"dual frame state mismatch on {len(bad)} field(s); sample={sample}"
        )


def strip_embedded_frames(graph: Any) -> int:
    """Clear embedded FrameNode copies on prompt nodes (views re-derived)."""
    prompts = getattr(graph, "frame_prompt_nodes", None) or {}
    n = 0
    if not isinstance(prompts, Mapping):
        return 0
    for fid, prompt in prompts.items():
        if prompt is not None and getattr(prompt, "frame", None) is not None:
            try:
                prompt.frame = None
                n += 1
            except Exception:  # noqa: BLE001
                pass
    rebind_all_frame_prompt_views(graph)
    return n


__all__ = [
    "assert_no_dual_frame_mismatch",
    "dual_frame_mismatches",
    "get_frame",
    "list_frame_ids",
    "rebind_all_frame_prompt_views",
    "rebind_frame_prompt_view",
    "strip_embedded_frames",
    "upsert_frame_node",
    "write_frame",
]
