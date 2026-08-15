"""Machine-readable Story Atom v1.5 agent roster.

Field ownership and data dependency are separate. The table declares who writes,
when they run, their fan-out shape, and the graph namespaces that are load-bearing
for each call. Role prompts own semantic instructions.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from storyatom.policy import RunPolicy

__all__ = [
    "AgentSpec", "AGENTS", "WAVE_ORDER", "SCOPE_BRANCHING_WAVES",
    "SCOPE_SHARED_WAVES", "DEEPSEEK_WAVES", "IMAGE_WAVES", "FRAME_WAVE",
    "PATCH_WAVE", "PATCH_TARGETS", "PATCH_FIELDS", "GATED_WAVE", "NODES",
    "PATCHES", "HANDOFF_NONE", "HANDOFF_BOUNDARY_FRAME", "HANDOFF_EXIT_STATE",
    "CHUNK_HANDOFFS", "CHAINED_HANDOFFS", "FANOUT_NONE",
    "FANOUT_ROSTER_THEN_EACH", "FANOUT_PER_ENTITY", "FANOUT_PER_CHUNK",
    "FANOUT_SHAPES", "ROSTER_PLAN", "ROSTER_SHAPES", "SOURCE", "SCOPE",
    "PICTURE_NAMESPACES", "agents_for", "agents_at", "fanout_over_for",
    "owner_of_namespace", "patch_targets_for", "picture_wave_for",
]

NODES = "nodes"
PATCHES = "patches"

# A picture is the unit that makes the artistic manifestation decision. Film and
# trailer use frame_; comics use panel_. Applicability is exposed only to agents
# that mint one of these namespaces. Downstream agents inherit the picture's
# authored manifestation instead of re-reading applies[].
PICTURE_NAMESPACES: tuple[str, ...] = ("frame_", "panel_")

FANOUT_NONE = "none"
FANOUT_ROSTER_THEN_EACH = "roster_then_each"
FANOUT_PER_ENTITY = "per_entity"
FANOUT_PER_CHUNK = "per_chunk"
FANOUT_SHAPES: tuple[str, ...] = (
    FANOUT_NONE, FANOUT_ROSTER_THEN_EACH, FANOUT_PER_ENTITY, FANOUT_PER_CHUNK,
)

HANDOFF_NONE = "none"
HANDOFF_BOUNDARY_FRAME = "boundary_frame"
HANDOFF_EXIT_STATE = "exit_state"
CHUNK_HANDOFFS: tuple[str, ...] = (
    HANDOFF_NONE, HANDOFF_BOUNDARY_FRAME, HANDOFF_EXIT_STATE,
)
CHAINED_HANDOFFS: tuple[str, ...] = (HANDOFF_EXIT_STATE,)

ROSTER_PLAN = "roster"
ROSTER_SHAPES: tuple[str, ...] = (NODES, ROSTER_PLAN)

SOURCE = "source"
SCOPE = "scope"

DEEPSEEK_WAVES: tuple[str, ...] = ("5", "6")
IMAGE_WAVES: tuple[str, ...] = ("1", "2")
FRAME_WAVE = "6"
PATCH_WAVE = "7"
GATED_WAVE = "3.2"


@dataclass(frozen=True)
class AgentSpec:
    name: str
    wave: str
    kind: str
    namespaces: tuple[str, ...]
    model: str
    fanout: str
    fanout_over: str | None
    roster_emits: str | None
    roster_unit: str | None
    load_bearing: tuple[str, ...]
    scope_sensitive: bool
    freedom_gated: bool
    reads_images: bool
    patches_field: str | None
    emits: str
    chunk_handoff: str = HANDOFF_NONE

    @property
    def runs_chained(self) -> bool:
        return self.chunk_handoff in CHAINED_HANDOFFS

    @property
    def composes_pictures(self) -> bool:
        """True only for the agent that authors a visual picture.

        applies[] establishes factual event presence. Frame/Panel decides what the
        picture actually manifests. Later agents consume that authored result.
        """
        return bool(set(self.namespaces) & set(PICTURE_NAMESPACES))

    @property
    def patch_fields(self) -> tuple[str, ...]:
        if not self.patches_field:
            return ()
        return tuple(
            part.strip() for part in self.patches_field.split(",") if part.strip()
        )


def _spec(
    name: str,
    wave: str,
    kind: str,
    namespaces: tuple[str, ...],
    load_bearing: tuple[str, ...],
    *,
    fanout: str = FANOUT_NONE,
    fanout_over: str | None = None,
    roster_emits: str | None = None,
    roster_unit: str | None = None,
    scope_sensitive: bool = False,
    patches_field: str | None = None,
    chunk_handoff: str = HANDOFF_NONE,
) -> AgentSpec:
    if (fanout == FANOUT_ROSTER_THEN_EACH) != (roster_emits is not None):
        raise ValueError(
            f"{name}: roster_emits must be set exactly for roster_then_each fan-out"
        )
    if roster_emits is not None and roster_emits not in ROSTER_SHAPES:
        raise ValueError(f"{name}: invalid roster_emits {roster_emits!r}")
    if (roster_emits == ROSTER_PLAN) != (roster_unit is not None):
        raise ValueError(
            f"{name}: planning rosters must declare roster_unit, and only they may"
        )
    if chunk_handoff not in CHUNK_HANDOFFS:
        raise ValueError(f"{name}: invalid chunk_handoff {chunk_handoff!r}")
    if chunk_handoff != HANDOFF_NONE and fanout != FANOUT_PER_CHUNK:
        raise ValueError(f"{name}: only per-chunk fan-out may declare a handoff")
    return AgentSpec(
        name=name,
        wave=wave,
        kind=kind,
        namespaces=namespaces,
        model="deepseek-v4" if wave in DEEPSEEK_WAVES else "grok-4.3",
        fanout=fanout,
        fanout_over=fanout_over,
        roster_emits=roster_emits,
        roster_unit=roster_unit,
        load_bearing=load_bearing,
        scope_sensitive=scope_sensitive,
        freedom_gated=wave == GATED_WAVE,
        reads_images=wave in IMAGE_WAVES,
        patches_field=patches_field,
        emits=PATCHES if (wave == PATCH_WAVE or patches_field is not None) else NODES,
        chunk_handoff=chunk_handoff,
    )


_TABLE: tuple[AgentSpec, ...] = (
    # Wave 1: shared ground.
    _spec("synopsis_agent", "1", "interpret", ("syn_",), (SOURCE,)),
    _spec("aesthetic_agent", "1", "interpret", ("aes_",), (SOURCE,)),
    _spec("visuals_agent", "1", "interpret", ("vis_",), (SOURCE,)),
    _spec("cultures_agent", "1", "interpret", ("cul_",), (SOURCE,)),
    _spec("species_agent", "1", "declare", ("spc_",), (SOURCE,)),

    # Wave 2: declared entities.
    _spec(
        "cast_agent", "2", "declare", ("cast_", "age_"),
        (SOURCE, "cul_", "aes_", "spc_"),
    ),
    _spec(
        "location_agent", "2", "declare", ("loc_", "subloc_"),
        (SOURCE, "cul_", "aes_", "vis_"),
        fanout=FANOUT_ROSTER_THEN_EACH, fanout_over="loc_", roster_emits=NODES,
    ),
    _spec(
        "prop_agent", "2", "declare", ("prop_", "mode_"),
        (SOURCE, "cul_", "aes_"),
    ),

    # Wave 2.5: canonical dialogue.
    _spec("dialogue_agent", "2.5", "extract", ("dlg_",), (SOURCE, "cast_")),

    # Wave 3: blind semantic/index lenses.
    _spec(
        "chrono_agent", "3", "index", ("chr_", "lane_"),
        (SOURCE, "cast_", "loc_", "prop_", "dlg_", SCOPE),
        scope_sensitive=True,
    ),
    _spec("relation_agent", "3", "extract", ("rel_",), (SOURCE, "cast_", "dlg_")),
    _spec("faction_agent", "3", "declare", ("fac_",), (SOURCE, "cast_", "cul_")),
    _spec(
        "narrative_agent", "3", "compose", ("nar_", "ke_", "cfl_"),
        (SOURCE, "cast_", "loc_", "prop_", "dlg_"),
    ),
    _spec("thematic_agent", "3", "interpret", ("thm_",), (SOURCE, "prop_", "loc_", "dlg_")),
    _spec("lore_agent", "3", "interpret", ("lore_",), (SOURCE, "loc_", "prop_", "cul_", "dlg_")),

    # Wave 3.2: authored dialogue, freedom-gated.
    _spec(
        "dlgx_agent", "3.2", "compose", ("dlgx_",),
        ("cast_", "dlg_", "chr_", "rel_", "cfl_"),
        fanout=FANOUT_ROSTER_THEN_EACH,
        roster_emits=ROSTER_PLAN, roster_unit="exchange", scope_sensitive=True,
    ),

    # Wave 3.5: cross-reading.
    _spec(
        "arc_agent", "3.5", "interpret", ("arc_",),
        ("rel_", "chr_", "cast_", "dlg_", "dlgx_", "fac_"),
        fanout=FANOUT_PER_ENTITY, fanout_over="cast_", scope_sensitive=True,
    ),
    _spec(
        "viewer_agent", "3.5", "interpret", ("vw_",),
        ("chr_", "nar_", "dlg_", "dlgx_", "lore_"), scope_sensitive=True,
    ),
    _spec(
        "movement_action_agent", "3.5", "compose", ("mov_",),
        ("chr_", "loc_", "cast_", "rel_"),
        fanout=FANOUT_PER_ENTITY, fanout_over="chr_", scope_sensitive=True,
    ),
    _spec(
        "states_agent", "3.5", "compose", ("state_", "state_trigger_"),
        ("cast_", "age_", "cul_", "fac_", "lane_", "chr_", "prop_", "mov_", SOURCE),
        scope_sensitive=True,
    ),
    _spec(
        "presence_agent", "3.5", "compose", ("xtr_", "crd_"),
        ("chr_", "lane_", "cast_", "spc_", "loc_", "subloc_", "dlg_", SOURCE),
        scope_sensitive=True,
    ),

    # Wave 4: exclusive medium segmentation.
    _spec(
        "scene_agent", "4", "compose", ("scene_",),
        ("syn_", "chr_", "nar_", "ke_", "arc_", "vw_", SCOPE),
        scope_sensitive=True,
    ),
    _spec(
        "cuts_agent", "4", "compose", ("cut_",),
        ("syn_", "chr_", "nar_", "ke_", "arc_", "vw_", SCOPE),
        scope_sensitive=True,
    ),
    _spec(
        "page_agent", "4", "compose", ("page_",),
        ("syn_", "chr_", "nar_", "ke_", "arc_", "vw_", SCOPE),
        scope_sensitive=True,
    ),

    # Wave 5: medium atoms. Panel is already the comic picture, so it receives
    # event-applicable xtr_/crd_ and makes the manifestation decision itself.
    _spec(
        "beat_agent", "5", "compose", ("beat_", "evt_"),
        ("scene_", "chr_", "dlg_", "dlgx_", "mov_", "nar_"),
        fanout=FANOUT_PER_ENTITY, fanout_over="scene_", scope_sensitive=True,
    ),
    _spec(
        "panel_agent", "5", "compose", ("panel_",),
        ("page_", "chr_", "dlg_", "dlgx_", "mov_", "xtr_", "crd_"),
        fanout=FANOUT_PER_ENTITY, fanout_over="page_", scope_sensitive=True,
    ),

    # Wave 6: film/trailer picture composition. Presence is factual input;
    # frame_agent owns whether and how it is visible in the authored picture.
    _spec(
        "frame_agent", "6", "render", ("frame_",),
        ("beat_", "evt_", "panel_", "mov_", "loc_", "subloc_", "state_",
         "dlg_", "dlgx_", "xtr_", "crd_", "vis_"),
        fanout=FANOUT_PER_CHUNK, scope_sensitive=True,
    ),

    # Wave 7: disjoint visual/audio patches over completed pictures.
    _spec(
        "blocking_agent", "7", "render", (),
        ("frame_", "panel_", "mov_", "loc_", "subloc_", SOURCE),
        fanout=FANOUT_PER_CHUNK, scope_sensitive=True,
        patches_field="position,bearing", chunk_handoff=HANDOFF_BOUNDARY_FRAME,
    ),
    _spec(
        "atmosphere_agent", "7", "render", (),
        ("frame_", "panel_", "aes_", "vis_", "chr_"),
        fanout=FANOUT_PER_CHUNK, scope_sensitive=True,
        patches_field="light,weather",
    ),
    _spec(
        "sfx_agent", "7", "render", (),
        ("frame_", "panel_", "mov_", "dlg_", "dlgx_", "aes_"),
        fanout=FANOUT_PER_CHUNK, scope_sensitive=True, patches_field="sound",
    ),

    # Wave 8: deterministic media tree ownership, not LLM-dispatched.
    _spec(
        "package_agent", "8", "render", ("media_", "image_", "sound_", "video_"),
        ("frame_", "panel_", "dlg_", "dlgx_", "mov_", "state_", "chr_"),
    ),

    # Wave 9: terminal agent-authored video planning. It consumes manifested
    # presence through authored pictures; composes_pictures is false so the raw
    # applicability hop is disabled. age_/arc_ are retained from merged PR #44.
    _spec(
        "video_prompt_agent", "9", "render", (),
        ("video_", "media_", "image_", "sound_", "frame_", "panel_",
         "scene_", "page_", "cut_", "mov_", "dlg_", "dlgx_", "aes_",
         "cast_", "age_", "arc_", "xtr_", "crd_"),
        fanout=FANOUT_PER_CHUNK, scope_sensitive=True,
        patches_field="video_prompt,video_extension_prompts,video_prompt_plan",
    ),
)

AGENTS: dict[str, AgentSpec] = {spec.name: spec for spec in _TABLE}
PATCH_TARGETS: tuple[str, ...] = ("frame_", "panel_")
PATCH_FIELDS: tuple[str, ...] = tuple(
    dict.fromkeys(
        field
        for spec in _TABLE
        if spec.wave == PATCH_WAVE
        for field in spec.patch_fields
    )
)

WAVE_ORDER: tuple[str, ...] = (
    "1", "2", "2.5", "3", "3.2", "3.5", "4", "5", "6", "7", "8", "9",
)

SCOPE_BRANCHING_WAVES: tuple[str, ...] = tuple(
    wave
    for wave in WAVE_ORDER
    if any(spec.scope_sensitive for spec in _TABLE if spec.wave == wave)
)
SCOPE_SHARED_WAVES: tuple[str, ...] = tuple(
    wave
    for wave in WAVE_ORDER
    if wave not in SCOPE_BRANCHING_WAVES
    and any(spec.wave == wave for spec in _TABLE)
)


def owner_of_namespace(prefix: str) -> str:
    for spec in _TABLE:
        if prefix in spec.namespaces:
            return spec.name
    raise KeyError(f"no agent in the v1.5 roster mints {prefix!r}")


def fanout_over_for(spec: AgentSpec, policy: "RunPolicy") -> str | None:
    if spec.fanout_over is not None:
        return spec.fanout_over
    if spec.fanout == FANOUT_NONE:
        return None
    if spec.wave in (FRAME_WAVE, PATCH_WAVE, "9"):
        return _chunk_prefix(policy)
    return None


def _chunk_prefix(policy: "RunPolicy") -> str:
    return _wave4_spec(policy).namespaces[0]


def _wave4_spec(policy: "RunPolicy") -> AgentSpec:
    name = policy.scope.wave4_agent
    spec = AGENTS.get(name)
    if spec is None:
        raise ValueError(
            f"scope {policy.scope.name!r} names {name!r} at wave 4, and no agent "
            "by that name is in the roster"
        )
    return spec


def _resolved(spec: AgentSpec, policy: "RunPolicy") -> AgentSpec:
    over = fanout_over_for(spec, policy)
    if over == spec.fanout_over:
        return spec
    return replace(spec, fanout_over=over)


def agents_at(wave: str) -> list[AgentSpec]:
    return [spec for spec in _TABLE if spec.wave == wave]


def agents_for(wave: str, policy: "RunPolicy") -> list[AgentSpec]:
    if wave not in WAVE_ORDER:
        raise ValueError(
            f"{wave!r} is not a wave; the pipeline runs " + " ".join(WAVE_ORDER)
        )
    if wave == GATED_WAVE and not policy.runs_freedom_gated():
        return []
    if wave == "4":
        return [_resolved(_wave4_spec(policy), policy)]
    if wave == "5":
        name = policy.scope.wave5_agent
        if name is None:
            return []
        spec = AGENTS.get(name)
        if spec is None:
            raise ValueError(
                f"scope {policy.scope.name!r} names {name!r} at wave 5, and no "
                "agent by that name is in the roster"
            )
        return [_resolved(spec, policy)]
    if wave == FRAME_WAVE and picture_wave_for(policy) == "5":
        return []
    if wave == "8":
        return []
    return [_resolved(spec, policy) for spec in _TABLE if spec.wave == wave]


def picture_wave_for(policy: "RunPolicy") -> str:
    return "5" if policy.scope.wave5_agent == "panel_agent" else FRAME_WAVE


def patch_targets_for(policy: "RunPolicy") -> tuple[str, ...]:
    return ("panel_",) if policy.scope.wave5_agent == "panel_agent" else ("frame_",)
