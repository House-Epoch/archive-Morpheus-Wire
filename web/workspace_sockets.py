"""Sockets: UI elements point at Story Atom graph fields, and nothing sits between.

A socket names one place in the Story Atom graph and the surface element that
renders it. There is no second schema in the middle. ``narrative_graph.v5.json``
was that second schema, and it had a structural problem no amount of mapping
fixes: every field it did not model was a field the product could not show, and
every reader that met a shape it did not recognise produced an empty tab with
nothing logged.

A socket is deliberately dumb. It says "this element shows ``syn_*.premise``".
It does not reshape, validate into another model, or re-author. When Story Atom
changes a field, the socket either finds it or reports itself unresolved -- and
an unresolved socket is *reported*, never quietly dropped, because a blank
surface with no explanation is the failure this layer exists to end.

Display vs machine values: Story Atom ships a rehydrated copy of each node in
which machine ids are replaced by the names a person recognises. The merge in
``pipeline.storyatom.v15_graph`` keeps the authored value on the key and parks
that human form on a ``<field>_display`` companion. Sockets that feed a human
surface ask for the display form and fall back to the raw one.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field as dataclass_field
from pathlib import Path
from typing import Any

LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class Socket:
    """One UI element pointed at one Story Atom field."""

    id: str
    """Dotted socket name the UI renders, e.g. ``outline.synopsis.premise``."""

    select: str | tuple[str, ...]
    """cid prefix(es) identifying the nodes this socket reads, e.g. ``syn_``."""

    field: str = ""
    """Field on the node. Empty means the socket wants the node id itself."""

    many: bool = False
    """Read every matching node instead of the first."""

    count: bool = False
    """Render how many nodes match rather than any field value."""

    display: bool = True
    """Prefer the rehydrated ``<field>_display`` companion for human surfaces."""

    label: str = ""
    """What this element is called on screen. Consumer wording, not schema."""

    fields: tuple[str, ...] = dataclass_field(default_factory=tuple)
    """For ``many`` sockets: the per-row fields to carry through."""


# ── surfaces ────────────────────────────────────────────────────────────────
#
# The Outline shows what the story IS before anything is drawn: what it is
# about, how much of it there is, what it is saying, how it should look, and
# the run of moments it moves through.

OUTLINE_SOCKETS: tuple[Socket, ...] = (
    Socket("outline.synopsis.premise", "syn_", "premise", label="What happens"),
    Socket("outline.synopsis.follows", "syn_", "follows", label="Who we follow"),
    Socket("outline.synopsis.turnsOn", "syn_", "turns_on", label="What it turns on"),
    Socket("outline.synopsis.changes", "syn_", "changes", label="What changes"),
    Socket("outline.synopsis.costs", "syn_", "costs", label="What it costs"),
    Socket("outline.synopsis.endsOn", "syn_", "ends_on", label="How it ends"),
    Socket("outline.counts.cast", "cast_", count=True, label="Cast"),
    Socket("outline.counts.props", "prop_", count=True, label="Props"),
    Socket("outline.counts.locations", "loc_", count=True, label="Locations"),
    Socket(
        "outline.narratives",
        "nar_",
        many=True,
        fields=("title", "spine", "resolution"),
        label="Story threads",
    ),
    Socket(
        "outline.themes",
        "thm_",
        many=True,
        fields=("name", "statement"),
        label="What it is about",
    ),
    Socket("outline.aesthetic.register", "aes_", "register", label="How it should look"),
    Socket(
        "outline.items",
        "chr_",
        many=True,
        fields=("line", "lane", "grain", "participants", "lane_seq", "dialogue"),
        label="Moments",
    ),
)

# The Cast / Props / Locations tabs.
#
# Every socket below was read off a real Story Atom graph, not inferred from a
# spec. What is deliberately ABSENT is as important as what is here: Story Atom
# holds no image path, no render status and no thumbnail for any entity — its
# media nodes are minted per *picture* (frame_/panel_), never per cast member,
# age, state, prop or location. Those stay Morpheus-owned, and an entity card is
# therefore half socket (who this is) and half production state (what we have
# rendered of them). Do not add a socket here for a field Story Atom does not
# author; the card composes the two halves instead.
#
# `display` is per socket and load-bearing. A socket that JOINS reads machine
# ids (display=False) because the rehydrated copy substitutes names and will not
# match; a socket that is READ BY A PERSON takes the rehydrated form.

ENTITY_SOCKETS: tuple[Socket, ...] = (
    # ── cast ────────────────────────────────────────────────────────────
    Socket("entities.cast.count", "cast_", count=True, label="Cast"),
    Socket(
        "entities.cast.items",
        "cast_",
        many=True,
        display=False,
        fields=("name", "role", "station", "ages", "branch", "gender", "first_seen"),
        label="Cast members",
    ),
    Socket(
        "entities.cast.appearance",
        "cast_",
        many=True,
        fields=("genotype", "color", "aliases"),
        label="How they look",
    ),
    Socket(
        "entities.cast.detail",
        "cast_",
        many=True,
        fields=(
            "pitch", "timbre", "tone", "delivery", "disposition", "under_pressure",
            "wants", "avoids", "moral_line", "humour", "tells", "contradiction",
        ),
        label="Character detail",
    ),
    Socket(
        "entities.crowds.items",
        "crd_",
        many=True,
        fields=("label", "appearance", "how_many", "scale", "occasion", "branch", "genotype"),
        label="Crowds",
    ),
    Socket(
        "entities.extras.items",
        "xtr_",
        many=True,
        fields=("name", "label", "appearance", "role", "station", "branch", "genotype"),
        label="Extras",
    ),
    # ── ages (the branch a cast card paginates) ──────────────────────────
    Socket(
        "entities.ages.items",
        "age_",
        many=True,
        display=False,
        fields=("band", "build", "height", "face", "hair", "marks"),
        label="Life stages",
    ),
    # display=False is not a preference here. The rehydrated edge reads
    # {"to": "Lira"} where the authored one reads {"to": "cast_lira"} — take the
    # human form and the age no longer binds to any cast member.
    Socket(
        "entities.ages.belongsTo",
        "age_",
        many=True,
        display=False,
        fields=("edges",),
        label="Whose life stage this is",
    ),
    # ── states (the thumbnail rail beside a portrait) ────────────────────
    # Split in two on purpose: the joining copy keeps ids so a state lands under
    # the right cast member AND the right age branch; the caption copy carries
    # the wording a person reads.
    Socket(
        "entities.states.items",
        "state_",
        many=True,
        display=False,
        fields=(
            "cast_id", "age_id", "name", "kind", "dress_source",
            "condition", "cause", "applies", "lane", "first_shown",
        ),
        label="Wardrobe and condition states",
    ),
    Socket(
        "entities.states.labels",
        "state_",
        many=True,
        fields=("name", "cast_id", "lane", "carried"),
        label="State captions",
    ),
    Socket(
        "entities.states.wardrobe",
        "state_",
        many=True,
        fields=("wardrobe",),
        label="What they are wearing",
    ),
    # ── locations ───────────────────────────────────────────────────────
    Socket("entities.locations.count", "loc_", count=True, label="Locations"),
    Socket(
        "entities.locations.items",
        "loc_",
        many=True,
        fields=("name", "description", "scale", "entered", "aliases", "first_seen"),
        label="Locations",
    ),
    Socket(
        "entities.locations.structure",
        "loc_",
        many=True,
        display=False,
        fields=("sub_locations", "belongs_to", "has_exterior", "has_interior", "facing", "entrance"),
        label="Place structure",
    ),
    Socket(
        "entities.locations.views",
        "loc_",
        many=True,
        fields=("orbital", "radial"),
        label="What you see from each side",
    ),
    Socket(
        "entities.sublocations.items",
        "subloc_",
        many=True,
        fields=(
            "name", "description", "scale", "entered", "aliases", "first_seen",
            "belongs_to", "parent", "has_exterior", "has_interior", "facing",
            "entrance", "orbital", "radial",
        ),
        label="Sub-locations",
    ),
    # ── props ───────────────────────────────────────────────────────────
    Socket("entities.props.count", "prop_", count=True, label="Props"),
    Socket(
        "entities.props.items",
        "prop_",
        many=True,
        fields=("name", "description", "function", "operation", "aliases", "first_seen", "seen"),
        label="Props",
    ),
    Socket(
        "entities.props.modes",
        "prop_",
        many=True,
        display=False,
        fields=("modes",),
        label="This prop's states",
    ),
    Socket(
        "entities.modes.items",
        "mode_",
        many=True,
        display=False,
        fields=("name", "appearance", "cause", "edges"),
        label="Prop states",
    ),
    Socket(
        "entities.provenance.tags",
        "cast_",
        many=True,
        display=False,
        fields=("tags",),
        label="Where this came from",
    ),
)

# Script / dialogue — scenes, beats, movements, spoken lines. Read-only shell
# surface; production state is not socketed here.
SCRIPT_SOCKETS: tuple[Socket, ...] = (
    Socket(
        "script.scenes",
        "scene_",
        many=True,
        fields=("title", "number", "events", "narratives", "act_position"),
        label="Scenes",
    ),
    Socket(
        "script.beats",
        "beat_",
        many=True,
        display=False,
        fields=(
            "title", "ordinal", "number", "delivery_order", "scene_id",
            "intent", "initial_action", "resolving_action", "events",
            "dialogue", "cast_present", "movements", "turn",
        ),
        label="Beats",
    ),
    Socket(
        "script.movements",
        "mov_",
        many=True,
        fields=(
            "description", "kind", "duration", "performance", "actors",
            "objects", "from", "to", "events", "chr_events",
        ),
        label="Actions",
    ),
    Socket(
        "script.dialogue",
        ("dlg_", "dlgx_"),
        many=True,
        fields=(
            "text", "speaker", "addressee", "line", "delivery",
            "performance", "frame_id", "start_frame_id", "end_frame_id",
        ),
        label="Dialogue",
    ),
    Socket(
        "script.events",
        "evt_",
        many=True,
        display=False,
        fields=(
            "delivery_order", "description", "dialogue", "location",
            "cast_age_state", "prop_state", "motion_phase", "edges",
        ),
        label="Events",
    ),
    Socket(
        "script.moments",
        "chr_",
        many=True,
        fields=("line", "lane", "grain", "participants", "lane_seq"),
        label="Chronicle",
    ),
    # Picture units — present once SA wave 6+ has authored them.
    Socket("script.frames.count", "frame_", count=True, label="Frames"),
    Socket("script.panels.count", "panel_", count=True, label="Panels"),
    Socket("script.pages.count", "page_", count=True, label="Pages"),
)

# Media leaves (wave 8+) — what handlers spend.
MEDIA_SOCKETS: tuple[Socket, ...] = (
    Socket(
        "media.images",
        "image_",
        many=True,
        display=False,
        fields=("prompt", "composition", "focus", "of"),
        label="Image leaves",
    ),
    Socket(
        "media.videos",
        "video_",
        many=True,
        display=False,
        fields=("prompt", "video_prompt", "motion", "of"),
        label="Video leaves",
    ),
    Socket(
        "media.frames",
        "frame_",
        many=True,
        display=False,
        fields=(
            "composition", "location", "subjects", "dialogue", "delivery_order",
            "evt_id", "event_id", "scene_id", "beat_id", "of", "camera",
            "camera_role", "camera_angle", "camera_focus", "cast_blocking",
            "prop_blocking", "time_of_day", "shot_description",
            "suggested_duration", "delivery_order",
        ),
        label="Frame nodes",
    ),
    Socket(
        "media.panels",
        "panel_",
        many=True,
        display=False,
        fields=(
            "composition", "location", "subjects", "dialogue", "edges",
            "delivery_order", "size", "shape", "evt_id", "event_id",
            "scene_id", "beat_id", "page_id", "of", "camera", "camera_role",
            "camera_angle", "camera_focus", "cast_blocking", "prop_blocking",
            "time_of_day", "shot_description", "delivery_order",
        ),
        label="Panel nodes",
    ),
    Socket(
        "media.pages",
        "page_",
        many=True,
        display=False,
        fields=(
            "number", "ordinal", "scene_id", "panels", "panel_ids",
            "frames", "frame_ids", "beats", "beat_ids",
        ),
        label="Comic pages",
    ),
)

SURFACES: dict[str, tuple[Socket, ...]] = {
    "outline": OUTLINE_SOCKETS,
    "entities": ENTITY_SOCKETS,
    "script": SCRIPT_SOCKETS,
    "media": MEDIA_SOCKETS,
}


# ── resolution ──────────────────────────────────────────────────────────────


def _pick(row: dict[str, Any], name: str, *, display: bool) -> Any:
    """Human form first when asked for, authored value otherwise."""
    if display:
        shown = row.get(f"{name}_display")
        if shown not in (None, "", [], {}):
            return shown
    return row.get(name)


def _scalar(value: Any) -> Any:
    return value.strip() if isinstance(value, str) else value


def resolve_socket(graph: dict[str, Any], socket: Socket) -> tuple[Any, bool]:
    """Return ``(value, resolved)`` for one socket against one graph.

    ``resolved`` is False when the socket found no node or no value. The caller
    reports that rather than dropping the element, so a field Story Atom stopped
    writing shows up as a named gap instead of a surface that silently shrinks.
    """
    from pipeline.storyatom.v15_graph import _nodes_by_prefix

    prefixes = (socket.select,) if isinstance(socket.select, str) else socket.select
    rows = [row for prefix in prefixes for row in _nodes_by_prefix(graph, prefix)]

    if socket.count:
        return len(rows), True

    if not rows:
        return ([] if socket.many else None), False

    if socket.many:
        out: list[dict[str, Any]] = []
        for index, row in enumerate(rows):
            item: dict[str, Any] = {"id": str(row.get("cid") or "")}
            for name in socket.fields:
                item[name] = _scalar(_pick(row, name, display=socket.display))
            out.append(item)
        # Order by the vendor's own sequence when it supplies one.
        if "lane_seq" in socket.fields:
            out.sort(
                key=lambda item: (
                    item.get("lane_seq") is None,
                    item.get("lane_seq") or 0,
                    item.get("id") or "",
                )
            )
        return out, True

    value = _scalar(_pick(rows[0], socket.field, display=socket.display))
    return value, value not in (None, "", [], {})


def _dialogue_catalog(graph: dict[str, Any]) -> dict[str, dict[str, str]]:
    """Spoken-line id → its authored DLG turn.

    Story Atom packages can retain extracted turns under the mechanical
    ``spk_`` prefix as well as native ``dlg_`` / ``dlgx_`` rows.  A ``chr_``
    references all three forms; the UI must receive the resolved line rather
    than ever displaying that storage id as dialogue.
    """
    from pipeline.storyatom.v15_graph import _nodes_by_prefix

    catalog: dict[str, dict[str, str]] = {}
    for row in (
        *_nodes_by_prefix(graph, "dlg_"),
        *_nodes_by_prefix(graph, "dlgx_"),
        *_nodes_by_prefix(graph, "spk_"),
    ):
        cid = str(row.get("cid") or "").strip()
        if not cid:
            continue
        text = str(
            row.get("line")
            or row.get("text")
            or row.get("line_display")
            or row.get("text_display")
            or ""
        ).strip()
        speaker = str(row.get("speaker_display") or row.get("speaker") or "").strip()
        catalog[cid] = {"id": cid, "text": text, "speaker": speaker}
    return catalog


def _is_spoken_line_id(token: str) -> bool:
    return token.startswith(("dlg_", "dlgx_", "spk_"))


def _bind_outline_dialogue(graph: dict[str, Any], values: dict[str, Any]) -> None:
    """Put spoken text on each outline moment from the ``dlg_`` ids ``chr_`` claimed.

    ``chr_.dialogue[]`` is the excerpt assignment. The socket keeps those ids.
    Display reads ``dialogueLines[].text`` so a missing rehydrate still letters.
    """
    from pipeline.storyatom.v15_graph import _nodes_by_prefix

    items = values.get("outline.items")
    if not isinstance(items, list):
        return
    catalog = _dialogue_catalog(graph)
    by_chr = {str(row.get("cid") or ""): row for row in _nodes_by_prefix(graph, "chr_")}
    for item in items:
        if not isinstance(item, dict):
            continue
        row = by_chr.get(str(item.get("id") or ""))
        raw = (row or {}).get("dialogue") if row is not None else item.get("dialogue")
        tokens = [str(token or "").strip() for token in (raw or []) if str(token or "").strip()]
        lines: list[dict[str, str]] = []
        for token in tokens:
            if _is_spoken_line_id(token):
                record = catalog.get(token)
                if record and record.get("text"):
                    lines.append(record)
                else:
                    lines.append({"id": token, "text": "", "speaker": ""})
            else:
                lines.append({"id": "", "text": token, "speaker": ""})
        item["dialogue"] = [token for token in tokens if _is_spoken_line_id(token)]
        item["dialogueLines"] = lines


def resolve_surface(graph: dict[str, Any], surface: str) -> dict[str, Any]:
    """Resolve every socket for one surface.

    Returns the values keyed by socket id, the labels the surface renders, and
    the ids that did not resolve. Nothing is omitted: an element with no value
    is listed in ``unresolved`` so the surface can say so out loud.
    """
    sockets = SURFACES.get(surface) or ()
    values: dict[str, Any] = {}
    labels: dict[str, str] = {}
    unresolved: list[str] = []

    for socket in sockets:
        try:
            value, ok = resolve_socket(graph, socket)
        except Exception as exc:  # noqa: BLE001 - one bad socket cannot blank a surface
            LOGGER.warning(
                "socket_resolve_failed socket=%s select=%s error=%s: %s",
                socket.id,
                socket.select,
                type(exc).__name__,
                exc,
            )
            value, ok = (None, False)
        values[socket.id] = value
        if socket.label:
            labels[socket.id] = socket.label
        if not ok:
            unresolved.append(socket.id)

    if surface == "outline":
        _bind_outline_dialogue(graph, values)

    if unresolved:
        LOGGER.info("socket_surface_partial surface=%s unresolved=%s", surface, unresolved)

    return {
        "surface": surface,
        "values": values,
        "labels": labels,
        "unresolved": unresolved,
    }


def storyatom_sandbox_dir(project_dir: Path) -> Path | None:
    """The Story Atom sandbox for this project, if one has been intaken.

    Delegates to the pipeline layer so the worker's success contracts and this
    read model resolve the same directory. Two copies of the rule would
    eventually disagree about whether a project has a story at all.
    """
    from pipeline.storyatom.v15_graph import find_sandbox_dir

    return find_sandbox_dir(Path(project_dir))


def surface_for_project(project_dir: Path, surface: str) -> dict[str, Any]:
    """Resolve a surface against the project's Story Atom graph."""
    return surfaces_for_project(project_dir, (surface,))[surface]


def surfaces_for_project(
    project_dir: Path,
    surfaces: tuple[str, ...] | list[str],
) -> dict[str, dict[str, Any]]:
    """Resolve several UI surfaces from one Story Atom graph read.

    Workspace assembly needs outline, entity, script and media sockets together.
    Loading and JSON-decoding the authored graph once per surface made every
    cold snapshot repeat the most expensive local read four times.
    """
    from pipeline.storyatom.v15_graph import load_project_graph

    sandbox = storyatom_sandbox_dir(Path(project_dir))
    if sandbox is None:
        LOGGER.info("socket_surfaces_no_sandbox surfaces=%s project=%s", surfaces, project_dir)
        return {
            surface: {
                "surface": surface,
                "values": {},
                "labels": {},
                "unresolved": [],
                "ready": False,
            }
            for surface in surfaces
        }

    graph = load_project_graph(sandbox)
    if not graph:
        LOGGER.info("socket_surfaces_graph_unreadable surfaces=%s sandbox=%s", surfaces, sandbox)
        return {
            surface: {
                "surface": surface,
                "values": {},
                "labels": {},
                "unresolved": [],
                "ready": False,
            }
            for surface in surfaces
        }

    resolved_surfaces: dict[str, dict[str, Any]] = {}
    for surface in surfaces:
        resolved = resolve_surface(graph, surface)
        resolved["ready"] = True
        resolved_surfaces[surface] = resolved
    return resolved_surfaces


def script_markdown_from_surface(surface: dict[str, Any]) -> str:
    """Render the Studio's script text from resolved Story Atom sockets."""
    if not surface.get("ready"):
        return ""
    values = surface.get("values") or {}

    def rows(socket_id: str) -> list[dict[str, Any]]:
        value = values.get(socket_id)
        return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []

    scenes = rows("script.scenes")
    beats = rows("script.beats")
    moments = {str(item.get("id") or ""): item for item in rows("script.moments")}
    dialogue = {str(item.get("id") or ""): item for item in rows("script.dialogue")}
    beats_by_scene: dict[str, list[dict[str, Any]]] = {}
    for beat in beats:
        beats_by_scene.setdefault(str(beat.get("scene_id") or ""), []).append(beat)
    for grouped in beats_by_scene.values():
        grouped.sort(
            key=lambda item: (
                item.get("delivery_order") is None and item.get("ordinal") is None,
                item.get("delivery_order") or item.get("ordinal") or item.get("number") or 0,
                str(item.get("id") or ""),
            )
        )

    lines = ["# Script", ""]
    if not scenes:
        lines.extend(
            f"- {str(item.get('line') or '').strip()}"
            for item in moments.values()
            if str(item.get("line") or "").strip()
        )
        return "\\n".join(lines).strip() + ("\\n" if len(lines) > 2 else "")

    for index, scene in enumerate(
        sorted(
            scenes,
            key=lambda item: (
                item.get("number") is None,
                item.get("number") or 0,
                str(item.get("id") or ""),
            ),
        ),
        start=1,
    ):
        scene_id = str(scene.get("id") or "")
        number = scene.get("number") or index
        title = str(scene.get("title") or scene_id)
        lines.extend([f"## Scene {number}: {title}", ""])
        for moment_id in scene.get("events") or []:
            body = str((moments.get(str(moment_id)) or {}).get("line") or "").strip()
            if body:
                lines.extend([body, ""])
        for beat_index, beat in enumerate(beats_by_scene.get(scene_id, []), start=1):
            ordinal = beat.get("delivery_order") or beat.get("ordinal") or beat.get("number") or beat_index
            heading = str(beat.get("title") or f"Beat {ordinal}")
            lines.append(f"### {heading}")
            action = str(
                beat.get("intent")
                or beat.get("initial_action")
                or beat.get("resolving_action")
                or ""
            ).strip()
            if action:
                lines.append(action)
            for dialogue_id in beat.get("dialogue") or []:
                record = dialogue.get(str(dialogue_id)) or {}
                text = str(record.get("text") or record.get("line") or "").strip()
                if not text:
                    continue
                speaker = str(record.get("speaker") or "SPEAKER").strip()
                lines.append(f"**{speaker}:** {text}")
            lines.append("")
    return "\\n".join(lines).strip() + "\\n"


__all__ = [
    "Socket",
    "SURFACES",
    "OUTLINE_SOCKETS",
    "ENTITY_SOCKETS",
    "SCRIPT_SOCKETS",
    "MEDIA_SOCKETS",
    "resolve_socket",
    "resolve_surface",
    "surface_for_project",
    "surfaces_for_project",
    "script_markdown_from_surface",
    "storyatom_sandbox_dir",
]
