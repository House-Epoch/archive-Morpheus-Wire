"""Read-only legacy-shaped view over a graph-v5 project, for agent discovery.

Morpheus's frame-discovery tools were written against the v3 ``NarrativeGraph``
that ``pipeline.graph.store.GraphStore`` loads from ``narrative_graph.json``.
Direct-graph-v5 projects — the current engine — never write that file, so on a
live project ``get_project_index``, ``search_frames``, ``find_frames_with_cast``,
``find_frames_with_entity``, ``get_frame_context``, ``plan_edit`` and
``audit_storyboard_continuity`` all raised
``FileNotFoundError: narrative graph not found``. Every path the agent uses to
locate work was dead, which is why it answered a request to change a character
across a film with "the project graph isn't loading yet" and narrated instead of
acting.

This is deliberately **not** a v5→v3 projection behind ``GraphStore``. That
class validates legacy dict registries and edge semantics, and a write path
(``_refresh_manifest_projection`` → ``materialize_all``) still runs through it;
feeding it a synthesized graph would invent or discard relation semantics
somewhere far from where the damage shows up. What this module provides is a
narrow, read-only, attribute-compatible *view* covering exactly the fields the
discovery tools read, so those tools can be pointed at it without believing they
hold a real graph.

Nothing here writes. Callers that mutate must keep using the v5 writers in
``web.workspace_graph_v5``.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from typing import Any

from pipeline.graph.v5.models import NarrativeGraphV5


class _DumpMixin:
    """``model_dump()`` for consumers that assume pydantic nodes.

    ``pipeline.graph.api.get_frame_context`` serializes registry entries with
    ``.model_dump()``. Returning the dataclass fields is the honest equivalent —
    the view has no hidden state to omit.
    """

    def model_dump(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return asdict(self)  # type: ignore[call-overload]


@dataclass(frozen=True, slots=True)
class _NullNode(_DumpMixin):
    """Stand-in for a v3-only sub-node with no v5 equivalent.

    ``visual`` (VisualDirection) has no v5 counterpart, but the context builder
    calls ``.model_dump()`` on it unconditionally. An empty dump says "this
    project has no such direction" rather than crashing the whole context read.
    """


@dataclass(frozen=True, slots=True)
class _CastVisible(_DumpMixin):
    """Legacy ``frame.cast_visible`` item: cast id plus its state variant."""

    cast_id: str
    state: str = ""


@dataclass(frozen=True, slots=True)
class _PropVisible(_DumpMixin):
    prop_id: str
    state: str = ""


@dataclass(frozen=True, slots=True)
class _DialogueTurn(_DumpMixin):
    text: str
    cast_id: str = ""
    speaker_tag: str = ""


@dataclass(frozen=True, slots=True)
class FrameView(_DumpMixin):
    """One frame in the shape the discovery tools expect.

    Field names mirror the v3 frame node, not the v5 one: the tools read
    ``sequence_index`` / ``cast_visible`` / ``shot_description``, and renaming
    them here rather than at ~20 call sites is the whole point of the view.
    """

    frame_id: str
    beat_id: str
    scene_id: str = ""
    sequence_index: int = 0
    location_id: str = ""
    sublocation_id: str = ""
    previous_frame_id: str = ""
    # v5 stores only the backward link; the forward one is derived from graph
    # frame order so the context builder's prev/next walk resolves both ways.
    next_frame_id: str = ""
    cast_visible: tuple[_CastVisible, ...] = ()
    prop_visible: tuple[_PropVisible, ...] = ()
    dialogue: tuple[_DialogueTurn, ...] = ()
    # v5 keeps this name, but the context builder reads it off the frame node
    # directly, so it has to be carried through rather than derived.
    dialogue_ids: tuple[str, ...] = ()
    # Search corpus fields. v5 keeps one assembled `image_prompt` where v3 had
    # separate authored slices, so the prompt backs shot_description and the
    # rest stay empty rather than being invented — an empty field searches as
    # absent, a fabricated one searches as a false hit.
    shot_description: str = ""
    action_summary: str = ""
    narrative_beat: str = ""
    source_text: str = ""
    background_visual_description: str = ""
    emotion: str = ""
    lighting: str = ""
    sfx_description: str = ""
    atmospheric_sound_description: str = ""
    # Left empty so `_frame_image_rel` falls through to the conventional
    # frame_image_path(frame_id), which is where v5 renders actually land.
    composed_image_path: str = ""
    video_path: str = ""


@dataclass(frozen=True, slots=True)
class BeatView(_DumpMixin):
    beat_id: str
    scene_id: str = ""
    title: str = ""
    summary: str = ""
    description: str = ""
    narrative: str = ""
    narrative_beat: str = ""


@dataclass(frozen=True, slots=True)
class EntityView(_DumpMixin):
    """A cast/prop/location/dialogue registry entry.

    The index and reference-resolution tools only read ``name`` off these, but
    they read it through ``getattr(node, "name", ...)`` on a dict-shaped
    registry, so the id has to be the key and the name an attribute.
    """

    id: str
    name: str = ""
    text: str = ""
    speaker_id: str = ""


# weakref_slot: pipeline.graph.api._get_graph_indexes caches its derived
# indexes keyed on a weakref to the graph, and a plain slots dataclass has no
# __weakref__ to point at — get_frame_context died with "cannot create weak
# reference" before this.
@dataclass(frozen=True, slots=True, weakref_slot=True)
class V5ReadView:
    """Legacy-shaped, read-only accessor over a v5 graph.

    Every collection is a dict keyed by id because the discovery tools index
    them (``frames.get(frame_id)``, ``registry.items()``), where v5 stores
    ordered lists. Omitting the entity registries made `get_project_index`
    report "cast: 0, locations: 0, props: 0" on a populated project and left
    `resolve_reference` unable to match a character by name — the index read as
    an empty project rather than an unsupported one.
    """

    frames: dict[str, FrameView] = field(default_factory=dict)
    beats: dict[str, BeatView] = field(default_factory=dict)
    frame_order: list[str] = field(default_factory=list)
    cast: dict[str, EntityView] = field(default_factory=dict)
    props: dict[str, EntityView] = field(default_factory=dict)
    locations: dict[str, EntityView] = field(default_factory=dict)
    sublocations: dict[str, EntityView] = field(default_factory=dict)
    dialogue: dict[str, EntityView] = field(default_factory=dict)
    # `pipeline.graph.frame_dialogue._legacy_dialogue_sequence` iterates this
    # before falling back to sorting `dialogue` by order key, so it must exist
    # even when empty or `get_frame_context` dies on the attribute.
    dialogue_order: list[str] = field(default_factory=list)
    scenes: dict[str, BeatView] = field(default_factory=dict)
    # Passed straight through from v5: these are already pydantic nodes with
    # model_dump, and the context builder only reads them.
    world: Any = None
    story: Any = None
    visual: Any = field(default_factory=_NullNode)
    # Present and empty so `_prompt_reference_images` degrades cleanly instead
    # of raising on a missing attribute.
    frame_prompt_nodes: dict[str, Any] = field(default_factory=dict)


def _state_for(frame: Any, entity_id: str) -> str:
    """The state variant this frame binds for an entity, if any.

    Checks ``bound_states`` first (the flat binding older graphs carry), then
    the Story Atom blocking tables, matching how
    ``pipeline.agent.edit_cost.shows_entity`` resolves the same question.
    """
    for binding in frame.bound_states or ():
        if binding.entity_id == entity_id:
            return str(binding.state_id or "")
    for blocking in frame.cast_blocking or ():
        if blocking.cast_id == entity_id:
            return str(blocking.state_id or "")
    for blocking in frame.prop_blocking or ():
        if blocking.prop_id == entity_id:
            return str(blocking.state_id or "")
    return ""


def build_read_view(graph: NarrativeGraphV5) -> V5ReadView:
    """Project a v5 graph into the read-only shape discovery tools expect."""
    cast_ids = {member.cast_id for member in graph.cast}
    prop_ids = {prop.prop_id for prop in graph.props}
    dialogue_by_id = {line.dialogue_id: line for line in graph.dialogue}

    beats = {
        beat.beat_id: BeatView(
            beat_id=beat.beat_id,
            scene_id=beat.scene_id,
            summary=str(getattr(beat, "initial_action", "") or ""),
            description=str(getattr(beat, "resolving_action", "") or ""),
        )
        for beat in graph.beats
    }

    frames: dict[str, FrameView] = {}
    order: list[str] = []
    for index, frame in enumerate(graph.frames, start=1):
        # Every id the frame references, from the visibility list and both
        # blocking tables, so a Story-Atom-authored frame that only populates
        # cast_blocking still resolves its cast.
        referenced: list[str] = list(frame.visible_entity_ids or ())
        referenced.extend(b.entity_id for b in (frame.bound_states or ()))
        referenced.extend(b.cast_id for b in (frame.cast_blocking or ()))
        referenced.extend(b.prop_id for b in (frame.prop_blocking or ()))

        seen: set[str] = set()
        cast_visible: list[_CastVisible] = []
        prop_visible: list[_PropVisible] = []
        for entity_id in referenced:
            if not entity_id or entity_id in seen:
                continue
            seen.add(entity_id)
            if entity_id in cast_ids:
                cast_visible.append(_CastVisible(entity_id, _state_for(frame, entity_id)))
            elif entity_id in prop_ids:
                prop_visible.append(_PropVisible(entity_id, _state_for(frame, entity_id)))

        turns: list[_DialogueTurn] = []
        for dialogue_id in frame.dialogue_ids or ():
            line = dialogue_by_id.get(dialogue_id)
            if line is None:
                continue
            speaker = str(getattr(line, "speaker_id", "") or "")
            turns.append(
                _DialogueTurn(
                    text=str(getattr(line, "text", "") or ""),
                    cast_id=speaker,
                    speaker_tag=speaker,
                )
            )

        frames[frame.frame_id] = FrameView(
            frame_id=frame.frame_id,
            beat_id=frame.beat_id,
            scene_id=frame.scene_id,
            # camera_ordinal is the authored slot within a beat; fall back to
            # enumeration order, which is the graph's own frame order.
            sequence_index=int(frame.camera_ordinal or index),
            location_id=frame.location_id,
            sublocation_id=frame.sublocation_id,
            previous_frame_id=frame.previous_frame_id,
            cast_visible=tuple(cast_visible),
            prop_visible=tuple(prop_visible),
            dialogue=tuple(turns),
            dialogue_ids=tuple(frame.dialogue_ids or ()),
            shot_description=str(frame.image_prompt or ""),
            atmospheric_sound_description=str(getattr(frame, "atmosphere", "") or ""),
        )
        order.append(frame.frame_id)

    for position, frame_id in enumerate(order):
        following = order[position + 1] if position + 1 < len(order) else ""
        if following:
            frames[frame_id] = replace(frames[frame_id], next_frame_id=following)

    return V5ReadView(
        world=graph.world,
        story=graph.story,
        frames=frames,
        beats=beats,
        frame_order=order,
        cast={
            member.cast_id: EntityView(member.cast_id, str(member.name or ""))
            for member in graph.cast
        },
        props={
            prop.prop_id: EntityView(prop.prop_id, str(prop.name or ""))
            for prop in graph.props
        },
        locations={
            loc.location_id: EntityView(loc.location_id, str(loc.name or ""))
            for loc in graph.locations
        },
        sublocations={
            loc.location_id: EntityView(loc.location_id, str(getattr(loc, "name", "") or ""))
            for loc in graph.sublocations
        },
        dialogue_order=[line.dialogue_id for line in graph.dialogue],
        dialogue={
            line.dialogue_id: EntityView(
                line.dialogue_id,
                name=str(getattr(line, "speaker_id", "") or ""),
                text=str(getattr(line, "text", "") or ""),
                speaker_id=str(getattr(line, "speaker_id", "") or ""),
            )
            for line in graph.dialogue
        },
        scenes={
            scene.scene_id: BeatView(
                beat_id=scene.scene_id,
                scene_id=scene.scene_id,
                title=str(getattr(scene, "title", "") or ""),
            )
            for scene in graph.scenes
        },
    )


__all__ = ["BeatView", "EntityView", "FrameView", "V5ReadView", "build_read_view"]
