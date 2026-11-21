"""Story Atom graph as the pipeline's operational graph.

Morpheus shell and media handlers read Story Atom fields through this handle.
There is no second narrative schema in the middle: a socket or a render plan
names a cid prefix and a field, and either finds it or reports the gap.

Production artifacts (image paths, clip paths, render status) live in
:mod:`pipeline.storyatom.production_state`, keyed by the same cids.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, ClassVar, Iterable

from core.request_metrics import note_story_atom_open
from pipeline.media_style import lead_with_media_style_prefix, resolve_media_style_prefix
from pipeline.storyatom.production_state import (
    artifact_rel,
    durable_artifact_exists,
    get_artifact,
    load_production_state,
    save_production_state,
    stamp_artifact,
)
from pipeline.storyatom.v15_graph import (
    _nodes_by_prefix,
    find_sandbox_dir,
    load_project_graph,
)

_VIDEO_EXPORT_SCOPES = frozenset({"film", "short_story", "trailer"})


def export_record_is_ready(row: Any, scope: str) -> bool:
    """True when a scoped export stamp satisfies the progression gate.

    Video assembly is a browser download: the worker stamps ``complete`` with
    an empty ``artifact_id`` and the ordered clip list. Requiring a stored
    MP4 kept ``exports_done`` false after a successful export (Expand story
    proof 0824, 2026-08-25) and catch-up then flagged a gate contradiction.
    Comic still stores a durable PDF/zip, so it needs ``artifact_id``.
    """
    if not isinstance(row, dict):
        return False
    status = str(row.get("status") or "").strip().lower()
    if status not in {"complete", "degraded"}:
        return False
    if str(row.get("artifact_id") or "").strip():
        return True
    if str(scope or "").strip().lower() == "comic":
        return False
    if str(scope or "").strip().lower() not in _VIDEO_EXPORT_SCOPES:
        return False
    return bool(row.get("ordered_clip_ids") or row.get("ordered_clip_artifacts"))

LOGGER = logging.getLogger(__name__)


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if value in (None, "", [], {}):
        return ""
    return str(value).strip()


SPOKEN_LINE_PREFIXES = ("spk_", "dlgx_", "dlg_")


def _is_spoken_line_id(value: Any) -> bool:
    """True for mechanical ``spk_``, native ``dlgx_``, and source ``dlg_`` ids.

    ``dlgx_…`` does **not** start with ``dlg_`` — the fourth character is
    ``x``, not ``_`` — so a ``startswith("dlg_")`` check silently drops every
    extra line panel_agent placed as a balloon. Downstream video can cite
    both ``spk_`` chunks and native ``dlgx_``.
    """
    token = _text(value)
    return token.startswith(SPOKEN_LINE_PREFIXES)


def _authored_payload(node: dict[str, Any]) -> dict[str, Any]:
    """The authored content of one node, for hashing.

    ``nodes()`` hands back a *flattened* row: Story Atom's ``fields`` are hoisted
    to the top level and the original ``fields`` key is left empty. Hashing
    ``node["fields"]`` therefore hashed **nothing** — a spend authorization
    survived any change to the story, which is precisely the staleness the hash
    exists to catch. Caught by changing a wardrobe on a real graph and watching
    the hash not move.

    ``*_display`` companions are dropped: they are Story Atom's rehydrated
    human-readable mirrors of ids that are already in the payload, so including
    them would hash the same change twice.
    """
    return {
        key: value
        for key, value in node.items()
        if not str(key).endswith("_display")
    }


def _rows(value: Any) -> list[Any]:
    return [item for item in value] if isinstance(value, (list, tuple)) else []


@dataclass(frozen=True)
class PictureUnit:
    """One drawn unit: film ``frame_`` or comic ``panel_``."""

    cid: str
    kind: str  # "frame" | "panel"
    fields: dict[str, Any] = field(default_factory=dict)
    image_cid: str = ""
    video_cid: str = ""
    sound_cid: str = ""
    image_prompt: str = ""
    video_prompt: str = ""
    video_extension_prompts: tuple[str, ...] = ()
    video_prompt_plan: dict[str, Any] = field(default_factory=dict)
    sound_prompt: str = ""
    scene_id: str = ""
    beat_id: str = ""
    evt_id: str = ""
    location_id: str = ""
    subjects: tuple[str, ...] = ()
    dialogue_ids: tuple[str, ...] = ()
    delivery_order: int | None = None

    @property
    def picture_id(self) -> str:
        return self.cid


def _legacy_v2_follow_on_durations(plan: dict[str, Any] | None) -> tuple[float, ...]:
    """Authored tail lengths from ``storyatom.video_prompt_plan.v2``.

    Those rows look like ``{"index": 2, "duration_s": 2.0, "source":
    "previous_clip_tail"}`` — no ``clip_id``, no ``frame_ids``. The first
    row is the primary; later rows with a tail source are this frame's
    continuations. Do not treat a current ``clip_plan.v1`` list this way:
    those later rows are sibling primaries.
    """
    if not isinstance(plan, dict):
        return ()
    clips = plan.get("clips")
    if not isinstance(clips, list) or len(clips) < 2:
        return ()
    opener = clips[0] if isinstance(clips[0], dict) else {}
    looks_v2 = (
        "video_prompt_plan.v2" in str(plan.get("format") or "")
        or (
            not opener.get("clip_id")
            and not opener.get("frame_ids")
            and not opener.get("frames_consumed")
            and ("index" in opener or "source" in opener)
        )
    )
    if not looks_v2:
        return ()
    durations: list[float] = []
    for clip in clips[1:]:
        if not isinstance(clip, dict):
            continue
        source = str(clip.get("source") or "").strip()
        if source and source not in {"previous_clip_tail", "primary_tail", "extension"}:
            continue
        if not source:
            try:
                index = int(clip.get("index") or 0)
            except (TypeError, ValueError):
                index = 0
            if index <= 1:
                continue
        try:
            duration = float(clip.get("duration_s") or 0.0)
        except (TypeError, ValueError):
            continue
        if duration > 0:
            durations.append(min(10.0, duration))
    return tuple(durations)


@dataclass
class StoryAtomGraph:
    """Loaded SA graph + production overlay for one Morpheus project."""

    project_dir: Path
    sandbox_dir: Path | None
    graph: dict[str, Any]
    production: dict[str, Any]
    media_style: str = ""
    media_style_prefix: str = ""
    # Per-handle projection memo, used when no read scope is active. The
    # runtime resolves every picture's leaves through nodes(prefix); without
    # a memo each call re-merges the whole node list, and the loop watchdog
    # logged 1-5 s stalls in _nodes_by_prefix under pictures() (2026-09-02).
    _projection: dict[tuple[str, int, int], list[dict[str, Any]]] = field(default_factory=dict, repr=False, compare=False)
    # Per-handle memo of derived read models (picture units, leaf and
    # dialogue-link indexes), keyed on the node list's identity and length
    # like `_projection`. One workspace snapshot asked for pictures() 238
    # times and each call rescanned every dialogue row for every picture:
    # 27 s of CPU per uncached build on a 134-frame project, 79 million
    # string normalisations (profiled 2026-09-04, WP-12 Part E.3).
    _memo: dict[str, tuple[tuple[int, int], Any]] = field(default_factory=dict, repr=False, compare=False)

    def _graph_key(self) -> tuple[int, int]:
        node_list = self.graph.get("nodes") or []
        return (id(node_list), len(node_list))

    def _memoized(self, name: str, build: Callable[[], Any]) -> Any:
        key = self._graph_key()
        entry = self._memo.get(name)
        if entry is not None and entry[0] == key:
            return entry[1]
        value = build()
        self._memo[name] = (key, value)
        return value

    # ── construction ────────────────────────────────────────────────────

    @classmethod
    def open(cls, project_dir: Path | str) -> "StoryAtomGraph":
        # Each open parses the multi-MB graph and production-state JSON; the
        # gateway's request log counts them per request so "how many times
        # did this route open the graph" is one grep, not a theory.
        started = time.perf_counter()
        root = Path(project_dir)
        sandbox = find_sandbox_dir(root)
        graph = load_project_graph(sandbox) if sandbox is not None else None
        if not isinstance(graph, dict) or not graph.get("nodes"):
            canonical_graph = root / "graph" / "project_graph.json"
            if canonical_graph.is_file():
                try:
                    loaded = json.loads(canonical_graph.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict) and loaded.get("nodes"):
                        graph = loaded
                except Exception:
                    pass
        if not isinstance(graph, dict):
            graph = {"nodes": []}
        production = load_production_state(root)
        style, prefix = _resolve_style(root, production)
        handle = cls(
            project_dir=root,
            sandbox_dir=sandbox,
            graph=graph,
            production=production,
            media_style=style,
            media_style_prefix=prefix,
        )
        note_story_atom_open((time.perf_counter() - started) * 1000.0)
        return handle

    @property
    def ready(self) -> bool:
        return bool((self.sandbox_dir or (self.project_dir / "graph").is_dir()) and (self.graph.get("nodes") or []))

    def counts(self) -> dict[str, int]:
        # The handle already owns the package selected against store.db.
        # Reopening it here repeated the checkpoint freshness query during
        # every gate/status read and made large projects time out in Studio.
        def _count(prefix: str) -> int:
            return len(self.nodes(prefix))

        return {
            "scenes": _count("scene_"),
            "cast": _count("cast_"),
            "locations": _count("loc_"),
            "props": _count("prop_"),
            "moments": _count("chr_"),
            "nodes": len(self.graph.get("nodes") or []),
        }

    def nodes(self, prefix: str) -> list[dict[str, Any]]:
        from pipeline.storyatom.v15_graph import _NODE_PROJECTION_CACHE

        if _NODE_PROJECTION_CACHE.get() is not None:
            return _nodes_by_prefix(self.graph, prefix)
        node_list = self.graph.get("nodes") or []
        key = (str(prefix), id(node_list), len(node_list))
        rows = self._projection.get(key)
        if rows is None:
            rows = _nodes_by_prefix(self.graph, prefix)
            self._projection[key] = rows
        # Same ownership as the uncached path: fresh top-level dicts whose
        # nested values still belong to the graph.
        return [dict(row) for row in rows]

    def _store_has_prefix(self, prefix: str) -> bool:
        if self.sandbox_dir is None:
            return False
        try:
            from pipeline.storyatom.v15_graph import store_node_cids

            needle = str(prefix or "").strip()
            return any(cid.startswith(needle) for cid in store_node_cids(self.sandbox_dir))
        except Exception:  # noqa: BLE001 - store is evidence, never a crash
            return False

    def _node_index(self) -> dict[str, dict[str, Any]]:
        """cid → raw node, built once per graph (node() scanned every row per call)."""

        def _build() -> dict[str, dict[str, Any]]:
            index: dict[str, dict[str, Any]] = {}
            for node in self.graph.get("nodes") or []:
                if not isinstance(node, dict):
                    continue
                cid = _text(node.get("cid") or node.get("id"))
                if cid and cid not in index:
                    index[cid] = node
            return index

        return self._memoized("node_index", _build)

    def node(self, cid: str) -> dict[str, Any] | None:
        want = _text(cid)
        if not want:
            return None
        node = self._node_index().get(want)
        if node is not None:
            rows = _nodes_by_prefix(
                {"nodes": [node]},
                want.split("_")[0] + "_" if "_" in want else want,
            )
            return rows[0] if rows else None
        # Fallback: scan by exact cid via all prefixes is expensive; linear search fields
        for prefix in (
            "frame_",
            "panel_",
            "image_",
            "video_",
            "sound_",
            "scene_",
            "beat_",
            "dlg_",
            "cast_",
            "age_",
            "state_",
            "xtr_",
            "crd_",
            "loc_",
            "subloc_",
            "prop_",
            "page_",
            "mov_",
            "chr_",
            "evt_",
        ):
            if want.startswith(prefix):
                for row in self.nodes(prefix):
                    if _text(row.get("cid")) == want:
                        return row
        return None

    # ── identity lists (shell entities) ─────────────────────────────────

    def cast(self) -> list[dict[str, Any]]:
        return self.nodes("cast_")

    def extras(self) -> list[dict[str, Any]]:
        """Walk-on bodies. Same reference path as featured cast; one appearance."""
        return self.nodes("xtr_")

    def crowds(self) -> list[dict[str, Any]]:
        """Group plates. One p-image, no ages, no states."""
        return self.nodes("crd_")

    def locations(self) -> list[dict[str, Any]]:
        return self.nodes("loc_")

    def sublocations(self) -> list[dict[str, Any]]:
        """Rooms / courtyards / facades. Each owns its own degree-view tour."""
        return self.nodes("subloc_")

    def props(self) -> list[dict[str, Any]]:
        return self.nodes("prop_")

    def scenes(self) -> list[dict[str, Any]]:
        rows = self.nodes("scene_")
        rows.sort(
            key=lambda r: (
                r.get("number") is None,
                r.get("number") or 0,
                _text(r.get("cid")),
            )
        )
        return rows

    def beats(self) -> list[dict[str, Any]]:
        rows = self.nodes("beat_")
        rows.sort(
            key=lambda r: (
                r.get("ordinal") is None and r.get("number") is None,
                r.get("ordinal") if r.get("ordinal") is not None else r.get("number") or 0,
                _text(r.get("cid")),
            )
        )
        return rows

    def dialogue(self) -> list[dict[str, Any]]:
        return self.nodes("spk_") + self.nodes("dlgx_") + self.nodes("dlg_")

    def movements(self) -> list[dict[str, Any]]:
        return self.nodes("mov_")

    def pages(self) -> list[dict[str, Any]]:
        rows = self.nodes("page_")
        rows.sort(
            key=lambda r: (
                r.get("number") is None and r.get("ordinal") is None,
                r.get("number") if r.get("number") is not None else r.get("ordinal") or 0,
                _text(r.get("cid")),
            )
        )
        return rows

    def _readiness(self, *, require_scope: bool = True):
        """Read-only Story Atom shape. Never mutates the vendored graph."""
        from pipeline.storyatom.readiness import inspect_graph, inspect_sandbox, _unavailable

        try:
            from pipeline.storyatom.adapter import project_scope

            scope = project_scope(self.project_dir)
        except Exception as exc:  # noqa: BLE001 - damaged config must fail closed
            LOGGER.warning(
                "Could not resolve Story Atom project scope for %s: %s",
                self.project_dir,
                exc,
            )
            if require_scope:
                return _unavailable("")
            scope = ""
        if self.sandbox_dir is not None:
            try:
                # Sandbox inspection includes the authored run report.  That
                # evidence is required to distinguish an intentionally
                # character-free story from a failed cast wave.
                return inspect_sandbox(self.sandbox_dir, scope=scope)
            except Exception:  # noqa: BLE001 - store is evidence, never a crash
                LOGGER.debug(
                    "Could not inspect Story Atom sandbox for %s",
                    self.project_dir,
                    exc_info=True,
                )
        return inspect_graph(self.graph, scope=scope)

    def stage3_authored(self) -> bool:
        """Whether the scope-specific post-outline authoring pass landed.

        Wave 3.5 authors ``mov_`` nodes for every scope, so movement presence
        cannot prove that Morpheus' later Script/Layout step ran. Outline
        ``chr_`` nodes are also not a script. Film-family projects require
        ``beat_``; comics require pages and panels; trailers require cuts.
        """
        return self._readiness().script.complete

    def stage4_packaged(self) -> bool:
        """Whether every primary-scope picture has its Wave-8 image leaf.

        Comic pages/panels are authored during Stage 3.  Their mere presence
        therefore means "ready for Script/Layout Review", not "page assembly
        may start".  Wave 8 packages the image leaves consumed by Morpheus'
        page renderer, which is the real boundary that opens Timeline/Page
        Layout Review for a comic.
        """
        return self._readiness().pictures.complete

    # ── picture units (frame_ / panel_) ─────────────────────────────────

    def pictures(self, *, kinds: Iterable[str] | None = None) -> list[PictureUnit]:
        """All picture units in delivery order when available.

        Memoised per handle and kind set; PictureUnit is frozen, so callers
        share the units and get their own list.
        """
        want = {str(k).strip().lower() for k in (kinds or ("frame", "panel")) if str(k).strip()}
        units = self._memoized(
            "pictures:" + ",".join(sorted(want)),
            lambda: self._build_pictures(want),
        )
        return list(units)

    def _build_pictures(self, want: set[str]) -> list[PictureUnit]:
        units: list[PictureUnit] = []
        if "frame" in want:
            for row in self.nodes("frame_"):
                units.append(self._picture_from_row(row, kind="frame"))
            # SA v1.5 film/short-film authors events (`evt_`), not `frame_`
            # cids. Live Orchids Gambit (2026-08-14) packaged 54 `evt_` and
            # zero `frame_`, so run_image_generation planned nothing and
            # Replicate never received a frame call.
            if not units:
                for row in self.nodes("evt_"):
                    units.append(self._picture_from_row(row, kind="frame"))
        if "panel" in want:
            for row in self.nodes("panel_"):
                units.append(self._picture_from_row(row, kind="panel"))
        units.sort(
            key=lambda u: (
                u.delivery_order is None,
                u.delivery_order if u.delivery_order is not None else 10**9,
                u.cid,
            )
        )
        return units

    def frames(self) -> list[PictureUnit]:
        return self.pictures(kinds=("frame",))

    def panels(self) -> list[PictureUnit]:
        return self.pictures(kinds=("panel",))

    def panels_for_page(self, page_id: str) -> list[PictureUnit]:
        """Panels belonging to one authored page, in reading order."""
        wanted = _text(page_id)
        rows = [
            panel
            for panel in self.panels()
            if _text((panel.fields or {}).get("page_id")) == wanted
            or any(
                isinstance(edge, dict)
                and _text(edge.get("type")) == "belongs_to"
                and _text(edge.get("to")) == wanted
                for edge in (panel.fields or {}).get("edges") or []
            )
        ]
        rows.sort(
            key=lambda panel: (
                panel.delivery_order is None,
                panel.delivery_order if panel.delivery_order is not None else 10**9,
                panel.cid,
            )
        )
        return rows

    def _picture_from_row(self, row: dict[str, Any], *, kind: str) -> PictureUnit:
        cid = _text(row.get("cid"))
        image_cid = f"image_{cid}" if cid else ""
        video_cid = f"video_{cid}" if cid else ""
        sound_cid = f"sound_{cid}" if cid else ""
        image_leaf = self._leaf_for(image_cid, "image_")
        video_leaf = self._leaf_for(video_cid, "video_")
        sound_leaf = self._leaf_for(sound_cid, "sound_")

        image_prompt = _text(
            (image_leaf or {}).get("prompt")
            or row.get("packaged_prompt")
            or row.get("shot_description")
            or row.get("composition")
            or row.get("description")
        )
        video_prompt = _text(
            (video_leaf or {}).get("video_prompt")
            or (video_leaf or {}).get("prompt")
            or row.get("packaged_motion_prompt")
            or row.get("motion_prompt")
        )
        raw_extensions = (video_leaf or {}).get("video_extension_prompts") or []
        video_extension_prompts = tuple(
            prompt.strip()
            for prompt in raw_extensions
            if isinstance(prompt, str) and prompt.strip()
        ) if isinstance(raw_extensions, (list, tuple)) else ()
        raw_video_plan = (video_leaf or {}).get("video_prompt_plan")
        video_prompt_plan = dict(raw_video_plan) if isinstance(raw_video_plan, dict) else {}
        sound_prompt = _text(
            (sound_leaf or {}).get("prompt")
            or row.get("packaged_sound_prompt")
        )

        subject_ids: list[str] = []
        for item in _rows(row.get("subjects") or row.get("cast_present")):
            if isinstance(item, dict):
                sid = _text(item.get("cast_id") or item.get("id"))
            else:
                sid = _text(item)
            if sid:
                subject_ids.append(sid)
        subjects = tuple(subject_ids)

        dialogue_ids = self._dialogue_ids_on_picture(row)
        delivery = row.get("delivery_order")
        try:
            delivery_order = int(delivery) if delivery is not None else None
        except (TypeError, ValueError):
            delivery_order = None

        location = row.get("location")
        if isinstance(location, list) and location:
            location_id = _text(location[0] if not isinstance(location[0], dict) else location[0].get("id"))
        elif isinstance(location, dict):
            location_id = _text(location.get("id") or location.get("cid"))
        else:
            location_id = _text(location)

        return PictureUnit(
            cid=cid,
            kind=kind,
            fields=dict(row),
            image_cid=image_cid if image_leaf else "",
            video_cid=video_cid if video_leaf else "",
            sound_cid=sound_cid if sound_leaf else "",
            image_prompt=image_prompt,
            video_prompt=video_prompt,
            video_extension_prompts=video_extension_prompts,
            video_prompt_plan=video_prompt_plan,
            sound_prompt=sound_prompt,
            scene_id=_text(row.get("scene_id") or row.get("of")),
            beat_id=_text(row.get("beat_id")),
            evt_id=_text(row.get("evt_id") or row.get("event_id")),
            location_id=location_id,
            subjects=subjects,
            dialogue_ids=dialogue_ids,
            delivery_order=delivery_order,
        )

    def _dialogue_ids_on_picture(self, row: dict[str, Any]) -> tuple[str, ...]:
        """Every ``dlg_`` / ``dlgx_`` this panel/frame holds — field list *and* edges.

        Story Atom authors speech as a spoken-line id on the ``panel_``
        (``dialogue: [{id, lettering}]``), sometimes also as an edge. A
        reader that only walks one of those, or that treats ``dlgx_`` as
        not a ``dlg_`` prefix, drops the balloon.
        """
        cid = _text(row.get("cid") or row.get("id"))
        found: list[str] = []

        def add(token: Any) -> None:
            did = _text(token)
            if _is_spoken_line_id(did) and did not in found:
                found.append(did)

        for item in _rows(row.get("dialogue")):
            if isinstance(item, dict):
                add(item.get("cid") or item.get("id") or item.get("dialogue_id"))
            else:
                add(item)
        for edge in _rows(row.get("edges")):
            if not isinstance(edge, dict):
                continue
            add(edge.get("to") or edge.get("to_cid") or edge.get("cid"))
            add(edge.get("from") or edge.get("from_cid"))
        if cid:
            for token in self._picture_link_index().get(cid, ()):
                add(token)
        return tuple(found)

    def _picture_link_index(self) -> dict[str, list[str]]:
        """cid → ids linked to it by dialogue placement, dialogue edges and graph edges.

        Built once per graph, in the same order the per-picture scan used to
        visit them (dialogue rows first, then graph edges), so
        ``_dialogue_ids_on_picture`` returns exactly what it did when it
        rescanned every row for every picture.
        """

        def _build() -> dict[str, list[str]]:
            index: dict[str, list[str]] = {}

            def link(target: str, token: str) -> None:
                if target:
                    index.setdefault(target, []).append(token)

            for dlg in self.dialogue():
                did = _text(dlg.get("cid"))
                placed = _text(dlg.get("frame_id") or dlg.get("panel_id") or dlg.get("of"))
                link(placed, did)
                for edge in _rows(dlg.get("edges")):
                    if not isinstance(edge, dict):
                        continue
                    dest = _text(edge.get("to") or edge.get("to_cid"))
                    src = _text(edge.get("from") or edge.get("from_cid"))
                    link(dest, did)
                    if src != dest:
                        link(src, did)
            for edge in _rows(self.graph.get("edges")):
                if not isinstance(edge, dict):
                    continue
                src = _text(edge.get("from_cid") or edge.get("from"))
                dest = _text(edge.get("to_cid") or edge.get("to"))
                link(src, dest)
                link(dest, src)
            return index

        return self._memoized("picture_link_index", _build)

    def _leaf_index(self, prefix: str) -> tuple[dict[str, dict[str, Any]], list[tuple[str, dict[str, Any]]]]:
        """(cid → leaf row, [(of-text, leaf row)]) for one leaf prefix, built once."""

        def _build() -> tuple[dict[str, dict[str, Any]], list[tuple[str, dict[str, Any]]]]:
            by_cid: dict[str, dict[str, Any]] = {}
            by_of: list[tuple[str, dict[str, Any]]] = []
            for row in self.nodes(prefix):
                cid = _text(row.get("cid"))
                if cid and cid not in by_cid:
                    by_cid[cid] = row
                of = _text(row.get("of") or row.get("picture") or row.get("parent"))
                if of:
                    by_of.append((of, row))
            return by_cid, by_of

        return self._memoized(f"leaf_index:{prefix}", _build)

    def _leaf_for(self, cid: str, prefix: str) -> dict[str, Any] | None:
        want = _text(cid)
        if not want:
            return None
        by_cid, by_of = self._leaf_index(prefix)
        row = by_cid.get(want)
        if row is not None:
            return dict(row)
        # Some packages name leaves by picture without the full prefix match
        # already covered; also accept of= edge.
        stem = f"{prefix.rstrip('_')}_"
        for of, row in by_of:
            if want.endswith(of) or want == f"{stem}{of}":
                return dict(row)
        return None

    # ── prompts with media_style_prefix ─────────────────────────────────

    def style_led_prompt(self, body: str, *, lead_instruction: str = "") -> str:
        """Build a generation prompt: media style, then preset, then details."""
        from pipeline.media_style import compose_generation_prompt

        return compose_generation_prompt(
            self.media_style_prefix, lead_instruction, body
        )

    def frame_generation_prompt(self, picture: PictureUnit) -> str:
        """Prompt used to draw one still from the SA image leaf / frame node."""
        from pipeline.frame_prompt_preset import frame_still_hidden_instruction

        body = picture.image_prompt
        if not body:
            body = _text(picture.fields.get("composition")) or picture.cid
        return self.style_led_prompt(body, lead_instruction=frame_still_hidden_instruction())

    def video_generation_prompt(self, picture: PictureUnit) -> str:
        """Prompt used to animate one picture from the SA video leaf."""
        body = picture.video_prompt or picture.image_prompt or picture.cid
        # Video has no still-hidden instruction; style prefix still leads.
        return self.style_led_prompt(body)

    def video_extension_generation_prompts(self, picture: PictureUnit) -> tuple[str, ...]:
        """Wave-9 continuation prompts, style-led and in authored clip order."""
        return tuple(
            self.style_led_prompt(prompt)
            for prompt in picture.video_extension_prompts
            if _text(prompt)
        )

    def clip_plan_row_for(self, picture_or_clip_id: str) -> dict[str, Any] | None:
        """The authored clip-local plan row that owns this picture or clip id.

        Only matches the current ``storyatom.clip_plan.v1`` shape (``clip_id``
        / ``frame_ids``). Legacy ``video_prompt_plan.v2`` rows have neither;
        follow-on lengths for those plans are read by
        :meth:`video_extension_generation_durations`.
        """
        wanted = _text(picture_or_clip_id)
        if not wanted:
            return None
        for picture in self.frames():
            clips = picture.video_prompt_plan.get("clips")
            if not isinstance(clips, list):
                continue
            for row in clips:
                if not isinstance(row, dict):
                    continue
                frame_ids = [
                    _text(item)
                    for item in (row.get("frame_ids") or row.get("frames_consumed") or [])
                    if _text(item)
                ]
                if wanted in {_text(row.get("clip_id")), *frame_ids}:
                    return dict(row)
        return None

    def video_extension_generation_durations(self, picture: PictureUnit) -> tuple[float, ...]:
        """This picture's own preplanned continuation, never sibling primaries.

        Current clip-local plans declare one ``extension`` block on the owning
        row. Older ``storyatom.video_prompt_plan.v2`` plans have no
        ``clip_id`` / ``frame_ids`` / ``extension``; their follow-on clips
        (``clips[1:]`` with ``source=previous_clip_tail``) are this frame's
        authored tail lengths and must still be honoured.
        """
        row = self.clip_plan_row_for(picture.cid)
        if isinstance(row, dict):
            extension = row.get("extension") if isinstance(row.get("extension"), dict) else None
            if extension is not None and extension.get("required"):
                try:
                    duration = float(extension.get("duration_s") or 0.0)
                except (TypeError, ValueError):
                    duration = 0.0
                if duration > 0:
                    return (min(15.0, duration),)
            return ()
        return _legacy_v2_follow_on_durations(picture.video_prompt_plan)

    def comic_page_generation_prompt(self, page_body: str, *, page_lead: str) -> str:
        """Page prompts: media style, page preset, then panel details."""
        from pipeline.media_style import compose_generation_prompt

        return compose_generation_prompt(self.media_style_prefix, page_lead, page_body)

    # ── production stamps ───────────────────────────────────────────────

    def image_artifact(self, picture_id: str) -> str:
        return artifact_rel(self.production, picture_id, "image_artifact_id")

    def _artifact_available(self, cid: str, field: str) -> bool:
        record = get_artifact(self.production, cid)
        rel = _text(record.get(field))
        if not rel:
            return False
        return durable_artifact_exists(self.project_dir, record, rel=rel, field=field)

    def image_available(self, picture_id: str) -> bool:
        return self._artifact_available(picture_id, "image_artifact_id")

    def video_artifact(self, picture_id: str) -> str:
        # Prefer video leaf cid, then picture cid.
        for key in (f"video_{picture_id}", picture_id, f"clip_{picture_id}"):
            rel = artifact_rel(self.production, key, "video_artifact_id")
            if rel:
                return rel
        return ""

    def video_available(self, picture_id: str) -> bool:
        for key in (f"video_{picture_id}", picture_id, f"clip_{picture_id}"):
            if self._artifact_available(key, "video_artifact_id"):
                return True
        return False

    def page_available(self, page_id: str) -> bool:
        return self._artifact_available(page_id, "image_artifact_id")

    def stamp_image(
        self,
        picture_id: str,
        *,
        image_artifact_id: str,
        status: str = "complete",
        prompt: str = "",
        **extra: Any,
    ) -> None:
        artifact_kind = str(extra.pop("kind", "image") or "image")
        stamp_artifact(
            self.production,
            picture_id,
            image_artifact_id=image_artifact_id,
            status=status,
            kind=artifact_kind,
            prompt=prompt or None,
            **extra,
        )
        self.production["media_style"] = self.media_style
        self.production["media_style_prefix"] = self.media_style_prefix

    def stamp_video(
        self,
        clip_or_picture_id: str,
        *,
        video_artifact_id: str,
        status: str = "complete",
        prompt: str = "",
        frame_ids: list[str] | None = None,
        **extra: Any,
    ) -> None:
        stamp_artifact(
            self.production,
            clip_or_picture_id,
            video_artifact_id=video_artifact_id,
            status=status,
            kind="video",
            prompt=prompt or None,
            frame_ids=list(frame_ids or []) or None,
            **extra,
        )
        self.production["media_style"] = self.media_style
        self.production["media_style_prefix"] = self.media_style_prefix

    def stamp_page(
        self,
        page_id: str,
        *,
        image_artifact_id: str,
        status: str = "complete",
        prompt: str = "",
        **extra: Any,
    ) -> None:
        stamp_artifact(
            self.production,
            page_id,
            image_artifact_id=image_artifact_id,
            status=status,
            kind="comic_page",
            prompt=prompt or None,
            **extra,
        )
        self.production["media_style"] = self.media_style
        self.production["media_style_prefix"] = self.media_style_prefix

    def stamp_export(
        self,
        scope: str,
        *,
        artifact_id: str = "",
        status: str = "complete",
        **extra: Any,
    ) -> None:
        stamp_artifact(
            self.production,
            f"export_{_text(scope).lower()}",
            # An unsuccessful retry must invalidate the previous deliverable.
            # ``stamp_artifact`` deliberately ignores ``None`` for partial
            # updates, so pass the empty string through when no output exists.
            artifact_id=artifact_id,
            status=status,
            kind="export",
            scope=_text(scope).lower(),
            **extra,
        )

    def save_production(self) -> Path:
        return save_production_state(self.project_dir, self.production)

    # ── script surface ──────────────────────────────────────────────────

    def script_markdown(self) -> str:
        """Human-readable script from SA scenes / beats / movements / dialogue."""
        lines: list[str] = ["# Script", ""]
        scenes = self.scenes()
        beats = self.beats()
        movements = self.movements()
        dialogue = self.dialogue()
        dlg_by_id = {_text(d.get("cid")): d for d in dialogue}

        if not scenes and not beats and not movements:
            # Stage-1 outline only: chronicle as a readable spine.
            for row in self.nodes("chr_"):
                line = _text(row.get("line_display") or row.get("line") or row.get("cid"))
                if line:
                    lines.append(f"- {line}")
            return "\n".join(lines).strip() + ("\n" if len(lines) > 2 else "")

        # A comic's script is its panels, in reading order.
        #
        # Story Atom gives a comic no scenes and no beats — its structure is
        # pages and panels — so the scene/beat walk below finds nothing to say
        # and falls through to the movement bullets at the end. A twelve-panel
        # issue rendered as three lines of prose, and the Script tab read as a
        # story that had barely been written.
        comic_pages = self.pages()
        comic_panels = self.panels()
        if comic_pages and comic_panels and not scenes:
            return self._comic_script_markdown(comic_pages, comic_panels, dlg_by_id)

        beats_by_scene: dict[str, list[dict[str, Any]]] = {}
        for beat in beats:
            sid = _text(beat.get("scene_id") or beat.get("of") or "")
            beats_by_scene.setdefault(sid, []).append(beat)

        mov_by_chr: dict[str, list[dict[str, Any]]] = {}
        for mov in movements:
            for evt in _rows(mov.get("chr_events") or mov.get("events")):
                mov_by_chr.setdefault(_text(evt), []).append(mov)

        if scenes:
            for scene in scenes:
                sid = _text(scene.get("cid"))
                title = _text(scene.get("title") or scene.get("name") or sid)
                number = scene.get("number") or scene.get("ordinal") or ""
                header = f"## Scene {number}: {title}" if number != "" else f"## {title}"
                lines.extend([header, ""])
                body = _text(scene.get("body") or scene.get("summary") or scene.get("description"))
                if body:
                    lines.extend([body, ""])
                for beat in beats_by_scene.get(sid, []):
                    bid = _text(beat.get("cid"))
                    lines.append(f"### {_text(beat.get('title') or bid)}")
                    for key in ("initial_action", "resolving_action", "action", "description"):
                        text = _text(beat.get(key))
                        if text:
                            lines.append(text)
                    for dlg_id in _rows(beat.get("dialogue") or beat.get("dialogue_ids")):
                        did = _text(dlg_id if not isinstance(dlg_id, dict) else dlg_id.get("cid"))
                        rec = dlg_by_id.get(did) or {}
                        text = _text(rec.get("text") or rec.get("line") or "")
                        if not text:
                            continue
                        speaker = _text(
                            rec.get("speaker_display")
                            or rec.get("speaker_name")
                            or rec.get("speaker")
                            or "SPEAKER"
                        )
                        lines.append(f"**{speaker}:** {text}")
                    lines.append("")
                # Movements cited by this scene's chronicle events
                for edge in _rows(scene.get("events") or scene.get("edges")):
                    evt = _text(edge if not isinstance(edge, dict) else edge.get("to") or edge.get("cid"))
                    for mov in mov_by_chr.get(evt, []):
                        desc = _text(mov.get("description"))
                        if desc:
                            lines.append(f"*Action:* {desc}")
                lines.append("")
        else:
            for beat in beats:
                bid = _text(beat.get("cid"))
                lines.extend([f"### {_text(beat.get('title') or bid)}", ""])
                for key in ("initial_action", "resolving_action", "action", "description"):
                    text = _text(beat.get(key))
                    if text:
                        lines.append(text)
                lines.append("")
            for mov in movements:
                desc = _text(mov.get("description"))
                if desc:
                    lines.append(f"- {desc}")

        return "\n".join(line for line in lines if line is not None).strip() + "\n"

    @staticmethod
    def _page_ordinal(cid: str) -> int:
        """Reading order from a page cid (``page_0001`` → 1)."""
        digits = "".join(ch for ch in _text(cid) if ch.isdigit())
        return int(digits) if digits else 0

    def _comic_script_markdown(
        self,
        pages: list[dict[str, Any]],
        panels: list[PictureUnit],
        dlg_by_id: dict[str, dict[str, Any]],
    ) -> str:
        """Every panel of the issue, page by page, in reading order.

        Ordered explicitly rather than taken as it comes: the graph stores
        panels grouped by the beat that produced them, so the natural order is
        ``page 1 panel 1, page 2 panel 1, page 3 panel 1, page 1 panel 2`` —
        which is a correct set of panels in an order no one reads a comic in.
        """
        by_page: dict[str, list[PictureUnit]] = {}
        for panel in panels:
            page_id = _text((panel.fields or {}).get("page_id"))
            by_page.setdefault(page_id, []).append(panel)
        for group in by_page.values():
            group.sort(key=lambda p: (p.delivery_order or 0, self._page_ordinal(p.cid), p.cid))

        lines: list[str] = ["# Script", ""]
        ordered_pages = sorted(pages, key=lambda page: self._page_ordinal(_text(page.get("cid"))))
        number = 0
        for page in ordered_pages:
            page_id = _text(page.get("cid"))
            group = by_page.get(page_id) or []
            if not group:
                continue
            number += 1
            lines.extend([f"## Page {number}", ""])
            for index, panel in enumerate(group, start=1):
                fields = panel.fields or {}
                lines.append(f"### Panel {index}")
                shape = " · ".join(
                    _text(fields.get(key)) for key in ("shape", "size") if _text(fields.get(key))
                )
                if shape:
                    lines.append(f"*{shape}*")
                description = _text(fields.get("description") or fields.get("composition"))
                if description:
                    lines.append(description)

                # Who is in the panel and what state they are in — the same
                # binding that picks their reference image.
                references = self.frame_reference_ids(panel)
                who = [
                    " · ".join(
                        part
                        for part in (
                            _text(entry.get("cast_id")),
                            _text(entry.get("age_id")),
                            _text(entry.get("state_id")),
                        )
                        if part
                    )
                    for entry in references.get("cast") or []
                ]
                if who:
                    lines.append(f"**Cast:** {'; '.join(who)}")
                props = references.get("props") or []
                if props:
                    lines.append(f"**Props:** {', '.join(props)}")

                # A panel says how each line is lettered. A caption box is
                # narration with no speaker, so attributing it to "SPEAKER"
                # reads as a character saying the story's own logline aloud.
                lettering = {
                    _text(entry.get("id") or entry.get("cid")): _text(entry.get("lettering"))
                    for entry in _rows(fields.get("dialogue"))
                    if isinstance(entry, dict)
                }
                for dlg_id in panel.dialogue_ids or _rows(fields.get("dialogue")):
                    did = _text(dlg_id if not isinstance(dlg_id, dict) else dlg_id.get("cid"))
                    record = dlg_by_id.get(did) or {}
                    text = _text(record.get("text") or record.get("line"))
                    if not text:
                        continue
                    speaker = _text(
                        record.get("speaker_display")
                        or record.get("speaker_name")
                        or record.get("speaker")
                        or record.get("attribution")
                    )
                    style = lettering.get(did, "").lower()
                    if style in {"caption", "narration"} or not speaker:
                        label = (style or "caption").upper()
                        lines.append(f"**{label}:** {text}")
                    else:
                        lines.append(f"**{speaker}:** {text}")

                sfx = _text(fields.get("sfx_lettering"))
                if sfx:
                    lines.append(f"*SFX:* {sfx}")
                lines.append("")

        return "\n".join(lines).strip() + "\n"

    #: The age band a cast member's base plate is drawn at. Every other band is
    #: generated *from* that plate rather than from scratch, so a teen is the
    #: same person younger instead of a second person who shares a name.
    BASE_AGE_BAND: ClassVar[str] = "adult"

    def ages_for_cast(self, cast_id: str) -> list[dict[str, Any]]:
        """This cast member's age nodes, base band first.

        The render chain is ``cast base → age plate → states``: the age plate is
        conditioned on the base, and a state is conditioned on its own age's
        plate. So which age *is* the base decides what every other picture of
        that person is derived from.

        Story Atom answers it — each `age_` node carries a ``band`` — and the
        base is the adult one. Ordering by band here rather than taking whatever
        the graph listed first matters the moment a cast member has two: a
        teen-first list would base the whole person on the teen plate and
        generate the adult from it, which is the same mistake as drawing the
        character twice.
        """
        target = _text(cast_id)
        if not target:
            return []
        rows = [
            row
            for row in self.nodes("age_")
            if target
            in (
                [_text(row.get("cast_id"))]
                + [
                    _text(edge.get("to"))
                    for edge in (row.get("edges") or [])
                    if isinstance(edge, dict) and _text(edge.get("type")) == "belongs_to"
                ]
            )
        ]
        rows.sort(
            key=lambda row: (
                0 if _text(row.get("band")).lower() == self.BASE_AGE_BAND else 1,
                _text(row.get("cid")),
            )
        )
        return rows

    def base_age_for_cast(self, cast_id: str) -> dict[str, Any] | None:
        """The age this cast member's base plate is drawn at, or None."""
        ages = self.ages_for_cast(cast_id)
        return ages[0] if ages else None

    def prop_modes(self, prop_id: str) -> list[dict[str, Any]]:
        """The states a prop is seen in, from Story Atom's `mode_` nodes.

        A prop's reference is one grid with a cell per state, so the state list
        decides whether there is anything to draw at all. Read from the
        translated copy it came back empty on a comic whose Story Atom graph
        held `mode_ledger_closed`, `mode_envelope_returned` and
        `mode_brass_route_key_carried` — and the renderer skipped every prop
        without a word, leaving three cards reading "pending" forever.

        Ordered by the prop's own `modes` list where it has one, so the grid's
        cells keep the order Story Atom wrote them in.
        """
        target = _text(prop_id)
        if not target:
            return []
        owned = {
            _text(row.get("cid")): row
            for row in self.nodes("mode_")
            if target
            in (
                [_text(row.get("prop_id"))]
                + [
                    _text(edge.get("to"))
                    for edge in (row.get("edges") or [])
                    if isinstance(edge, dict) and _text(edge.get("type")) == "belongs_to"
                ]
            )
        }
        if not owned:
            return []
        prop = self.node(target) or {}
        ordered = [
            owned[cid]
            for cid in (_text(item) for item in (prop.get("modes") or []))
            if cid in owned
        ]
        ordered.extend(row for cid, row in owned.items() if row not in ordered)
        return ordered

    def frame_reference_ids(self, picture: PictureUnit) -> dict[str, Any]:
        """Who and what this shot is drawn from, as ids.

        The wave-6/7 frame node holds the structure — its ``views`` edge names
        the location, its ``props`` names prop ids — and the wave-8 image leaf
        holds the cast tag with the **state** resolved:
        ``cast_keeper at age_keeper_adult · state_keeper_lighthouse_working``.
        Both halves are needed; neither carries the whole answer.

        This exists because the translated copy degraded the one field that
        picks a cast reference. Every v5 binding came through as
        ``state_id: "state"`` — the literal type name, not the state — so no
        cast variant could ever match, and all 34 frames of a film rendered
        with a location reference, a prop reference and **no cast reference at
        all**. The likeness came from prose alone on every shot, which is why
        nothing held between them.
        """
        leaf = (self.node(picture.image_cid) if picture.image_cid else None) or {}
        node = self.node(picture.cid) or {}

        # Story Atom states this twice, in two dialects, because a film shot and
        # a comic panel are authored by different waves. A frame carries its
        # cast on the wave-8 image leaf as "cast_x at age_y · state_z"; a panel
        # carries it on the panel node itself as `cast_age_state`, written
        # "cast_x at age_y in state_z". Reading only the film dialect resolved
        # no cast at all for comics -- twelve panels drew their people from
        # prose with no reference image, which is how a crow came out as a
        # person -- so both are read here rather than in each caller.
        cast: list[dict[str, str]] = []
        seen_cast: set[str] = set()
        # Richest source first: the leaf names the state, the panel field names
        # the state, and `subjects` names only who is in the shot. Deduped by
        # cast id, so the entry carrying the state survives and the barer
        # statement of the same person does not displace it.
        for raw in [
            *(leaf.get("cast") or []),
            *(node.get("cast_age_state") or []),
            *(node.get("subjects") or []),
        ]:
            if isinstance(raw, dict):
                # Production Story Atom writes `cast_age_state` as rows
                # ({cast_id, age_id, state_id}); read them as such. Stringifying
                # the dict produced a bogus "cast" whose id was the whole row.
                entry = {
                    "cast_id": _text(raw.get("cast_id")),
                    "age_id": _text(raw.get("age_id")),
                    "state_id": _text(raw.get("state_id")),
                }
                if entry["cast_id"] and entry["cast_id"] not in seen_cast:
                    seen_cast.add(entry["cast_id"])
                    cast.append(entry)
                continue
            text = _text(raw)
            if not text:
                continue
            head, _, state = text.partition("·")
            if not state:
                head, _, state = text.partition(" in ")
            who, _, age = head.partition(" at ")
            entry = {"cast_id": _text(who), "age_id": _text(age), "state_id": _text(state)}
            if entry["cast_id"] and entry["cast_id"] not in seen_cast:
                seen_cast.add(entry["cast_id"])
                cast.append(entry)
        for raw in [
            *(node.get("extras") or []),
            *(node.get("crowds") or []),
            *(leaf.get("extras") or []),
            *(leaf.get("crowds") or []),
        ]:
            text = _text(raw.get("cid") or raw.get("id") if isinstance(raw, dict) else raw)
            if text.startswith(("xtr_", "crd_")) and text not in seen_cast:
                seen_cast.add(text)
                cast.append({"cast_id": text, "age_id": "", "state_id": ""})

        # Some frame/panel waves deliberately keep a compact picture node and
        # point at the canonical chronicle row. Follow that authored evt_ /
        # event_id pointer for every identity participant, including extras and
        # crowds; never guess from prose or a display label.
        for source in (node, leaf):
            event_id = _text(source.get("evt_id") or source.get("event_id"))
            chronicle = self.node(event_id) if event_id.startswith("chr_") else None
            if not isinstance(chronicle, dict):
                continue
            for raw in chronicle.get("participants") or []:
                participant = _text(raw.get("cid") or raw.get("id") if isinstance(raw, dict) else raw)
                if participant.startswith(("cast_", "xtr_", "crd_")) and participant not in seen_cast:
                    seen_cast.add(participant)
                    cast.append({"cast_id": participant, "age_id": "", "state_id": ""})

        # Props are plain ids on a frame (`props`) and bound to a mode on a
        # panel (`prop_state`: "prop_x in mode_y"). The mode is the prop's
        # appearance in this shot, so it is a reference in its own right.
        props: list[str] = []
        modes: list[str] = []
        for raw in [*(node.get("props") or []), *(node.get("prop_state") or [])]:
            if isinstance(raw, dict):
                # Row form ({prop_id, mode_id}), as production frames write it.
                prop, mode = _text(raw.get("prop_id") or raw.get("cid")), _text(raw.get("mode_id") or raw.get("state_id"))
                if not prop:
                    continue
            else:
                text = _text(raw)
                if not text:
                    continue
                prop, _, mode = text.partition(" in ")
                prop, mode = _text(prop), _text(mode)
            if prop.startswith("prop_") and prop not in props:
                props.append(prop)
            if mode.startswith("mode_") and mode not in modes:
                modes.append(mode)

        location = ""
        for edge in node.get("edges") or []:
            if isinstance(edge, dict) and _text(edge.get("type")) == "views":
                location = _text(edge.get("to"))
                break
        location = (
            self._place_cid(location)
            or self._place_cid(_text(node.get("location") or node.get("sublocation")))
            or self._place_cid(picture.location_id)
        )
        return {
            "cast": cast,
            "props": props,
            "prop_modes": modes,
            "location": location,
        }

    def _place_cid(self, token: str) -> str:
        """Resolve a views/location pointer to the loc_ / subloc_ that owns a plate."""
        cid = _text(token)
        if cid.startswith(("loc_", "subloc_")):
            return cid
        if not cid:
            return ""
        node = self.node(cid) or {}
        raw = {}
        for item in self.graph.get("nodes") or []:
            if isinstance(item, dict) and _text(item.get("cid") or item.get("id")) == cid:
                raw = item
                break
        for edge in list(node.get("edges") or []) + list(raw.get("edges") or []):
            if not isinstance(edge, dict):
                continue
            dest = _text(edge.get("to") or edge.get("to_cid"))
            if dest.startswith(("loc_", "subloc_")):
                return dest
        for edge in self.graph.get("edges") or []:
            if not isinstance(edge, dict):
                continue
            source = _text(edge.get("from_cid") or edge.get("from"))
            if source != cid:
                continue
            dest = _text(edge.get("to_cid") or edge.get("to"))
            if dest.startswith(("loc_", "subloc_")):
                return dest
        owner = _text(node.get("location_id") or node.get("sublocation_id") or node.get("of"))
        if owner.startswith(("loc_", "subloc_")):
            return owner
        return ""

    # ── costing inputs ──────────────────────────────────────────────────

    #: Which Story Atom node prefixes decide what a paid stage renders.
    _STAGE_AUTHORING_PREFIXES: ClassVar[dict[str, tuple[str, ...]]] = {
        "references": (
            "cast_",
            "xtr_",
            "crd_",
            "age_",
            "state_",
            "prop_",
            "mode_",
            "loc_",
            "subloc_",
            "spc_",
        ),
        "frames": ("frame_", "image_"),
        "pages": ("panel_", "page_", "image_"),
        "clips": ("video_", "frame_"),
    }

    def authoring_hash(self, stage: str) -> str:
        """Hash the authored inputs that decide what ``stage`` will render.

        This is the Story Atom side of the spend plan's staleness check: if the
        story changed in a way that changes the work, the hash changes and a
        prior authorization no longer covers the run.

        Story Atom is text-only, so this is much simpler than the graph-v5
        equivalent it replaces. `_stage_authoring_hash` had to strip generated
        media out of the payload first, because v5 carried render artifacts on
        the same nodes as the authored content -- and the one field that got
        missed, `base_reference_artifact_id`, silently invalidated every frame
        and clip authorization the moment references rendered. Nothing here can
        reproduce that: SA nodes hold no artifact ids to leak, and Morpheus
        keeps its own in production_state.json.

        The media style prefix IS part of the hash. Restyling genuinely changes
        every prompt, so it must invalidate the plan rather than quietly render
        new work under an old authorization.
        """
        prefixes = self._STAGE_AUTHORING_PREFIXES.get(stage)
        if prefixes is None:
            prefixes = tuple(self._STAGE_AUTHORING_PREFIXES["frames"])
        payload: list[Any] = []
        for prefix in sorted(prefixes):
            for node in sorted(self.nodes(prefix), key=lambda n: _text(n.get("cid"))):
                payload.append([_text(node.get("cid")), _authored_payload(node)])
        unsigned = {
            "schema": "morpheus.sa_authoring/v1",
            "stage": stage,
            "mediaStylePrefix": self.media_style_prefix,
            "nodes": payload,
        }
        return hashlib.sha256(
            json.dumps(unsigned, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
        ).hexdigest()

    def unit_input_hash(self, picture: PictureUnit, *, video: bool = False) -> str:
        """Fingerprint of everything that decides how this one picture renders.

        This replaces the invalidation ledger rather than re-homing it. graph-v5
        answered "is this stale?" with a ``DirtyRecord`` store plus a dependency
        closure that had to be planned, merged, cascaded and persisted — and a
        lost update to it silently discarded edits made while a render was
        running. The same question is answered here by comparing this hash to
        the one stamped on the artifact when it was drawn: equal means current,
        different means stale, absent means never drawn. No ledger, no cascade,
        nothing to keep in sync.

        It is deliberately *inputs only* — the prompt, the subjects, the
        location, the dialogue and the style. Nothing produced by rendering is
        in here, so drawing a picture cannot invalidate the picture it just
        drew, nor anything downstream of it.
        """
        subjects = sorted({str(s).strip() for s in (picture.subjects or []) if str(s).strip()})
        location = picture.location_id or ""
        # One hop of propagation, without a dependency graph. A picture is drawn
        # *from* its subjects' reference images, so those references are inputs
        # to it. Folding each reference's own fingerprint in here means changing
        # a cast member's wardrobe re-renders their reference, which changes
        # this hash, which re-renders the shots that show them — and nothing
        # else. graph-v5 did this with a DirtyRecord store and a transitive
        # closure; the same reachability falls out of hashing what you actually
        # consumed.
        #
        # The ids have to come from `frame_reference_ids`, not from `subjects`.
        # Story Atom writes a subject as the phrase "cast_keeper at
        # age_keeper_adult" -- a cast id, a binding word and an age id in one
        # string -- so looking a subject up in production state asks for an
        # artifact called "cast_keeper at age_keeper_adult", which nothing has
        # ever been stamped as. Every cast lookup missed, `upstream` came back
        # holding only the location, and the propagation this docstring
        # describes never happened: a cast member's reference could be redrawn
        # from scratch and not one shot showing them would notice. Changing a
        # crow into a cat redrew the reference sheet and left a crow in all
        # twelve panels. `frame_reference_ids` already splits the phrase into
        # cast, age and state, and already reads props off the frame node --
        # which is where props were being missed too, since they are not
        # subjects at all.
        references = self.frame_reference_ids(picture)
        upstream_ids: list[str] = []
        for entry in references.get("cast") or []:
            upstream_ids.extend(
                str(entry.get(key) or "").strip() for key in ("cast_id", "age_id", "state_id")
            )
        upstream_ids.extend(str(prop or "").strip() for prop in references.get("props") or [])
        upstream_ids.extend(str(mode or "").strip() for mode in references.get("prop_modes") or [])
        upstream_ids.append(str(references.get("location") or "").strip() or location)

        upstream = {}
        for cid in upstream_ids:
            if not cid:
                continue
            record = get_artifact(self.production, cid)
            if isinstance(record, dict):
                stamp = str(record.get("input_hash") or record.get("image_artifact_id") or "").strip()
                if stamp:
                    upstream[cid] = stamp
        # The shot's own authored fields, not just the prompt packaged from
        # them. `image_prompt` lives on the wave-8 leaf; the light, the weather,
        # the staging and the blocking live on the wave-6/7 frame node. Hashing
        # only the leaf meant a user could change a shot's lighting through the
        # agent, watch the graph accept it, and find the picture reported as
        # current — the edit landing everywhere except the one place it was
        # asked for.
        authored = {
            key: value
            for key, value in (picture.fields or {}).items()
            if not str(key).endswith("_display")
        }
        unsigned = {
            "schema": "morpheus.unit_input/v1",
            "cid": picture.cid,
            "kind": "video" if video else "image",
            "authored": authored,
            "prompt": picture.video_prompt if video else picture.image_prompt,
            "extension_prompts": list(picture.video_extension_prompts) if video else [],
            "video_prompt_plan": picture.video_prompt_plan if video else {},
            "subjects": subjects,
            "location": location,
            "dialogue": list(picture.dialogue_ids or []),
            "references": upstream,
            "mediaStylePrefix": self.media_style_prefix,
        }
        return hashlib.sha256(
            json.dumps(unsigned, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
        ).hexdigest()

    def unit_is_current(self, picture: PictureUnit, *, video: bool = False) -> bool:
        """Is the artifact on record the one these inputs would produce today?"""
        record = None
        if video:
            # Clips have their own production record.  Looking at the picture
            # record here compares an image fingerprint with a video
            # fingerprint and can silently re-bill an already rendered clip.
            record = get_artifact(self.production, f"video_{picture.cid}")
        if not isinstance(record, dict):
            record = get_artifact(self.production, picture.cid)
        if not isinstance(record, dict):
            return False
        if _text(record.get("status")).lower() in {
            "stale",
            "dirty",
            "invalidated",
            "pending",
            "failed",
            "dialogue_incomplete",
            "dialogue_unverified",
            "dialogue_check_failed",
        }:
            return False
        stamped = str(record.get("input_hash") or "").strip()
        if not stamped:
            # Drawn before fingerprints existed. Treat as current rather than
            # re-billing every artifact once: a re-render is a real charge, and
            # "I cannot tell" must not silently spend the operator's money.
            return True
        return stamped == self.unit_input_hash(picture, video=video)

    def page_input_hash(self, page_id: str) -> str:
        """Fingerprint everything used to draw one comic page."""
        page = self.node(page_id) or {}
        panels = self.panels_for_page(page_id)
        panel_payload: list[dict[str, Any]] = []
        upstream: dict[str, str] = {}
        for panel in panels:
            leaf = self.node(panel.image_cid) if panel.image_cid else None
            panel_payload.append(
                {
                    "cid": panel.cid,
                    "fields": _authored_payload(panel.fields),
                    "image": _authored_payload(leaf or {}),
                }
            )
            references = self.frame_reference_ids(panel)
            reference_ids: list[str] = []
            for entry in references.get("cast") or []:
                reference_ids.extend(
                    _text(entry.get(key)) for key in ("cast_id", "age_id", "state_id")
                )
            reference_ids.extend(_text(cid) for cid in references.get("props") or [])
            reference_ids.extend(_text(cid) for cid in references.get("prop_modes") or [])
            reference_ids.append(_text(references.get("location")))
            for cid in reference_ids:
                if not cid:
                    continue
                record = get_artifact(self.production, cid)
                stamp = _text(record.get("input_hash") or record.get("image_artifact_id"))
                if stamp:
                    upstream[cid] = stamp

        dialogue_ids = {
            _text(item.get("id") or item.get("cid"))
            for panel in panels
            for item in _rows((panel.fields or {}).get("dialogue"))
            if isinstance(item, dict)
        }
        dialogue = [
            _authored_payload(row)
            for row in self.dialogue()
            if _text(row.get("cid")) in dialogue_ids
        ]
        unsigned = {
            "schema": "morpheus.page_input/v1",
            "page": _authored_payload(page),
            "panels": panel_payload,
            "dialogue": dialogue,
            "references": upstream,
            "mediaStylePrefix": self.media_style_prefix,
        }
        return hashlib.sha256(
            json.dumps(unsigned, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
        ).hexdigest()

    def page_is_current(self, page_id: str) -> bool:
        record = get_artifact(self.production, page_id)
        if _text(record.get("status")).lower() in {"stale", "dirty", "invalidated", "pending"}:
            return False
        stamped = _text(record.get("input_hash"))
        if not stamped:
            return bool(record.get("image_artifact_id"))
        return stamped == self.page_input_hash(page_id)

    # ── gate facts from SA + production ─────────────────────────────────

    def gate_facts(self) -> dict[str, Any]:
        """Facts the gate ladder can measure without narrative-v5."""
        pictures = self.pictures()
        frames = [p for p in pictures if p.kind == "frame"]
        panels = [p for p in pictures if p.kind == "panel"]
        pages = self.pages()
        counts = self.counts()

        frames_rendered = bool(frames) and all(self.image_available(p.cid) for p in frames)
        # Comic: every page that has panels should have a page image, or every
        # panel has an image when pages are not yet stamped.
        if pages:
            pages_rendered = all(
                self.page_available(_text(p.get("cid")))
                for p in pages
                if _text(p.get("cid"))
            )
        else:
            pages_rendered = bool(panels) and all(self.image_available(p.cid) for p in panels)

        packaged_clip_ids: tuple[str, ...] | None = None
        try:
            from pipeline.storyatom.consumption import consume_handoff

            consumed = consume_handoff(self.project_dir)
            if consumed.clip_set_known:
                packaged_clip_ids = consumed.clip_ids
        except Exception:  # noqa: BLE001 - unpackaged projects keep the graph walk
            packaged_clip_ids = None

        leftover_clip_ids: set[str] = set()
        try:
            from pipeline.storyatom.packages.planner import leftover_video_v2_clip_ids

            leftover_clip_ids = leftover_video_v2_clip_ids(self.project_dir)
        except Exception:  # noqa: BLE001 - leftover exclusion is advisory
            leftover_clip_ids = set()

        if packaged_clip_ids is not None:
            clip_units = [
                clip_id
                for clip_id in packaged_clip_ids
                if clip_id not in leftover_clip_ids
            ]
            rendered_clip_units = [
                clip_id
                for clip_id in clip_units
                if self.video_available(clip_id)
            ]
            clips_started = bool(rendered_clip_units)
            clips_complete = bool(clip_units) and len(rendered_clip_units) == len(clip_units)
            expected_clip_count = len(clip_units)
            rendered_clip_count = len(rendered_clip_units)
        else:
            clip_units = [picture for picture in frames if picture.video_prompt]
            rendered_clip_units = [
                picture
                for picture in clip_units
                if self.video_available(picture.cid)
                and self.unit_is_current(picture, video=True)
            ]
            clips_started = bool(rendered_clip_units)
            clips_complete = bool(clip_units) and len(rendered_clip_units) == len(
                clip_units
            )
            expected_clip_count = len(clip_units)
            rendered_clip_count = len(rendered_clip_units)

        from media.paths import age_plate_is_base_alias

        reference_cids: set[str] = set()
        seen_ages: set[str] = set()
        for prefix in ("cast_", "state_", "prop_", "loc_"):
            for row in self.nodes(prefix):
                cid = _text(row.get("cid"))
                if cid:
                    reference_cids.add(cid)
        for cast_row in self.nodes("cast_"):
            cast_id = _text(cast_row.get("cid"))
            siblings = self.ages_for_cast(cast_id)
            for age in siblings:
                age_id = _text(age.get("cid"))
                if not age_id:
                    continue
                seen_ages.add(age_id)
                if age_plate_is_base_alias(cast_id, age_id, ages=siblings):
                    continue
                reference_cids.add(age_id)
        for age in self.nodes("age_"):
            age_id = _text(age.get("cid"))
            if age_id and age_id not in seen_ages:
                reference_cids.add(age_id)
        rendered_reference_cids = {
            cid for cid in reference_cids if self._artifact_available(cid, "image_artifact_id")
        }
        package_reference_status = None
        try:
            from pipeline.storyatom.recovery import reference_package_status

            package_reference_status = reference_package_status(self)
        except Exception:  # noqa: BLE001 - legacy graph facts remain available
            package_reference_status = None
        if package_reference_status is not None:
            references_complete = package_reference_status.ready
            expected_reference_count = package_reference_status.expected
            rendered_reference_count = package_reference_status.complete
        else:
            references_complete = bool(reference_cids) and len(
                rendered_reference_cids
            ) == len(reference_cids)
            expected_reference_count = len(reference_cids)
            rendered_reference_count = len(rendered_reference_cids)
        try:
            from pipeline.project_runtime_config import (
                project_scopes_from_config,
                read_onboarding_config,
            )

            required_exports = {
                scope
                for scope in project_scopes_from_config(read_onboarding_config(self.project_dir))
                if scope in {"film", "short_story", "trailer", "comic"}
            }
        except Exception:  # noqa: BLE001 - facts remain readable with a damaged config
            required_exports = set()
        artifacts = self.production.get("artifacts") or {}
        exports_done = bool(required_exports) and all(
            export_record_is_ready(artifacts.get(f"export_{scope}"), scope)
            for scope in required_exports
        )

        readiness = self._readiness()
        authored = readiness.as_facts()
        return {
            **authored,
            "has_story": bool(counts.get("nodes")),
            "has_moments": bool(counts.get("moments")),
            "has_cast": bool(counts.get("cast")),
            "has_locations": bool(counts.get("locations")),
            "has_scenes": bool(counts.get("scenes") or counts.get("moments")),
            "has_pictures": bool(pictures),
            "has_frames": bool(frames),
            "has_panels": bool(panels),
            "has_pages": bool(pages),
            "stage3_authored": readiness.script.complete,
            "stage4_packaged": readiness.pictures.complete,
            "field_routes": [route.as_dict() for route in readiness.routes],
            "graph_readiness": readiness.as_dict(),
            "frames_rendered": frames_rendered if frames else False,
            "pages_rendered": pages_rendered if (pages or panels) else False,
            # ``clips_done`` remains the public boolean consumed by existing
            # gates, but now means every canonical Story Atom clip is present
            # and current. A single surviving clip can no longer complete a
            # film whose package authored many.
            "clips_done": clips_complete,
            "clips_started": clips_started,
            "clips_complete": clips_complete,
            "expected_clip_count": expected_clip_count,
            "rendered_clip_count": rendered_clip_count,
            "references_complete": references_complete,
            "expected_reference_count": expected_reference_count,
            "rendered_reference_count": rendered_reference_count,
            "exports_done": exports_done,
            # Compatibility names retained for worker/read-model callers. The
            # value is the scope-specific Stage-3 contract, not a literal
            # "beat or movement exists" test (trailers/comics do not author
            # film beats, and movements already exist in the outline pass).
            "beats_authored": self.stage3_authored(),
            "beats_compiled": self.stage3_authored(),
        }


def _resolve_style(project_dir: Path, production: dict[str, Any]) -> tuple[str, str]:
    """Style from production state, else onboarding, else live_clear."""
    slug = _text(production.get("media_style"))
    prefix = _text(production.get("media_style_prefix"))
    if slug or prefix:
        return slug or "live_clear", resolve_media_style_prefix(prefix, slug)

    # Onboarding / project config
    try:
        from pipeline.project_runtime_config import read_onboarding_config

        cfg = read_onboarding_config(project_dir) or {}
        slug = _text(cfg.get("mediaStyle") or cfg.get("media_style"))
        prefix = _text(cfg.get("mediaStylePrefix") or cfg.get("media_style_prefix"))
        if slug or prefix:
            return slug or "live_clear", resolve_media_style_prefix(prefix, slug)
    except Exception:  # noqa: BLE001
        LOGGER.debug("style_from_onboarding_failed", exc_info=True)

    # Last resort: default
    return "live_clear", resolve_media_style_prefix(None, "live_clear")


def open_story_atom_graph(project_dir: Path | str) -> StoryAtomGraph:
    """Open the project's Story Atom handle, once per composite read.

    ``load_project_graph`` already reuses the decoded graph inside
    :func:`pipeline.storyatom.v15_graph.story_atom_graph_read_scope`, but
    ``StoryAtomGraph.open`` also walks the sandbox directory, parses the
    production state (megabytes on a mature title) and reconciles dialogue
    audits. Clip binding recovery opens the handle once per package, so one
    status derivation on the live gateway reopened it ~30 times per project,
    per card, per workspace open; the loop watchdog logged the pod
    GIL-starved and Studio timed out at 75 s (2026-09-04). Inside a read
    scope the same handle is returned; outside one every call is fresh.
    """
    from pipeline.storyatom.v15_graph import _GRAPH_READ_SCOPE_CACHE

    cache = _GRAPH_READ_SCOPE_CACHE.get()
    if cache is None:
        return StoryAtomGraph.open(project_dir)
    key = f"{_HANDLE_CACHE_PREFIX}{Path(project_dir).resolve()}"
    cached = cache.get(key)
    if isinstance(cached, StoryAtomGraph):
        return cached
    handle = StoryAtomGraph.open(project_dir)
    cache[key] = handle  # type: ignore[assignment] - the scope dict is a per-read scratch map
    return handle


#: Scope-cache key prefix for opened handles (the same dict holds decoded graphs by sandbox path).
_HANDLE_CACHE_PREFIX = "handle::"


__all__ = [
    "PictureUnit",
    "SPOKEN_LINE_PREFIXES",
    "StoryAtomGraph",
    "export_record_is_ready",
    "open_story_atom_graph",
]
