"""Machine-readable Story Atom agent roster.

This table is scheduling/structural truth. Role prompts own semantic judgment.
Execution order is defined here so dependencies are real rather than implied by
row order.
"""
from __future__ import annotations
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from storyatom.policy import RunPolicy

NODES = "nodes"
PATCHES = "patches"
FANOUT_NONE = "none"
FANOUT_ROSTER_THEN_EACH = "roster_then_each"
FANOUT_PER_ENTITY = "per_entity"
FANOUT_PER_CHUNK = "per_chunk"
FANOUT_PER_SOURCE_CHUNK = "per_source_chunk"
FANOUT_SHAPES = (
    FANOUT_NONE, FANOUT_ROSTER_THEN_EACH, FANOUT_PER_ENTITY,
    FANOUT_PER_CHUNK, FANOUT_PER_SOURCE_CHUNK,
)
HANDOFF_NONE = "none"
HANDOFF_BOUNDARY_FRAME = "boundary_frame"
HANDOFF_EXIT_STATE = "exit_state"
CHUNK_HANDOFFS = (HANDOFF_NONE, HANDOFF_BOUNDARY_FRAME, HANDOFF_EXIT_STATE)
CHAINED_HANDOFFS = (HANDOFF_EXIT_STATE,)
ROSTER_PLAN = "roster"
ROSTER_SHAPES = (NODES, ROSTER_PLAN)
SOURCE = "source"
SCOPE = "scope"
DEEPSEEK_WAVES = ("5", "6")
# Generic runner image loading is intake/source-image context only. Video v2
# rendered anchors are supplied through agents.runner's dedicated Morpheus
# manifest path, so they can never be confused with source artwork.
IMAGE_WAVES = ("1", "2", "2.2")
VIDEO_WAVES = ("9", "10", "11")
VIDEO_AGENT_NAMES = ("clip_planner_agent", "video_acting_agent", "video_motion_agent")
FRAME_WAVE = "6"
PATCH_WAVE = "7"
GATED_WAVE = "3.2"
PICTURE_NAMESPACES = ("frame_", "panel_")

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
        return bool(set(self.namespaces) & set(PICTURE_NAMESPACES))

    @property
    def patch_fields(self) -> tuple[str, ...]:
        if not self.patches_field:
            return ()
        return tuple(x.strip() for x in self.patches_field.split(",") if x.strip())


def _spec(name, wave, kind, namespaces, load_bearing, *, fanout=FANOUT_NONE,
          fanout_over=None, roster_emits=None, roster_unit=None,
          scope_sensitive=False, patches_field=None, chunk_handoff=HANDOFF_NONE):
    if (fanout == FANOUT_ROSTER_THEN_EACH) != (roster_emits is not None):
        raise ValueError(f"{name}: roster_emits must be set exactly for roster_then_each")
    if roster_emits is not None and roster_emits not in ROSTER_SHAPES:
        raise ValueError(f"{name}: invalid roster_emits {roster_emits!r}")
    if (roster_emits == ROSTER_PLAN) != (roster_unit is not None):
        raise ValueError(f"{name}: planning rosters must declare roster_unit, and only they may")
    if chunk_handoff not in CHUNK_HANDOFFS:
        raise ValueError(f"{name}: invalid chunk_handoff {chunk_handoff!r}")
    if chunk_handoff != HANDOFF_NONE and fanout != FANOUT_PER_CHUNK:
        raise ValueError(f"{name}: only per-chunk fanout may declare a handoff")
    return AgentSpec(
        name=name, wave=wave, kind=kind, namespaces=namespaces,
        model="deepseek-v4" if wave in DEEPSEEK_WAVES else "grok-4.3",
        fanout=fanout, fanout_over=fanout_over, roster_emits=roster_emits,
        roster_unit=roster_unit, load_bearing=load_bearing,
        scope_sensitive=scope_sensitive, freedom_gated=wave == GATED_WAVE,
        reads_images=wave in IMAGE_WAVES, patches_field=patches_field,
        emits=PATCHES if (wave == PATCH_WAVE or patches_field is not None) else NODES,
        chunk_handoff=chunk_handoff,
    )

# Complete semantic intake needed by all three layered Video roles. Rendered
# pixels remain a separate Morpheus handoff and are routed only by agents.runner.
_VIDEO_CONTEXT = (
    "video_","media_","image_","sound_","frame_","panel_","scene_","page_","cut_",
    "evt_","chr_","lane_","rel_","mov_","dlg_","dlgx_","aes_","cast_","age_","arc_",
    "state_","state_trigger_","loc_","subloc_","prop_","mode_","xtr_","crd_",
)

_TABLE = (
    _spec("synopsis_agent","1","interpret",("syn_",),(SOURCE,)),
    _spec("aesthetic_agent","1","interpret",("aes_",),(SOURCE,)),
    _spec("visuals_agent","1","interpret",("vis_",),(SOURCE,)),
    _spec("cultures_agent","1","interpret",("cul_",),(SOURCE,)),
    _spec("species_agent","1","declare",("spc_",),(SOURCE,)),

    _spec("cast_agent","2","declare",("cast_","age_"),(SOURCE,"cul_","aes_","spc_")),
    _spec("location_agent","2","declare",("loc_","subloc_"),(SOURCE,"cul_","aes_","vis_"),
          fanout=FANOUT_ROSTER_THEN_EACH,fanout_over="loc_",roster_emits=NODES),
    _spec("prop_agent","2","declare",("prop_","mode_"),(SOURCE,"cul_","aes_")),
    _spec("body_roster_agent","2.2","declare",("xtr_","crd_"),
          (SOURCE,"cast_","spc_","cul_","aes_")),

    _spec("dialogue_agent","2.5","extract",("dlg_",),(SOURCE,"cast_","xtr_"),
          fanout=FANOUT_PER_SOURCE_CHUNK,fanout_over=SOURCE),
    _spec("thematic_agent","2.7","interpret",("nar_","ke_","cfl_","thm_"),
          (SOURCE,"cast_","loc_","prop_","dlg_")),
    _spec("choreography_agent","2.7","extract",("cho_",),
          (SOURCE,"cast_","xtr_","crd_","spc_","loc_","subloc_","prop_","dlg_")),

    _spec("chrono_agent","3","index",("chr_","lane_"),
          (SOURCE,"cast_","xtr_","crd_","loc_","prop_","dlg_","nar_","ke_","cfl_","thm_","cho_",SCOPE),
          fanout=FANOUT_ROSTER_THEN_EACH,fanout_over="chr_",roster_emits=NODES,
          scope_sensitive=True),
    _spec("relation_agent","3","extract",("rel_",),(SOURCE,"cast_","dlg_")),
    _spec("faction_agent","3","declare",("fac_",),(SOURCE,"cast_","cul_")),
    _spec("lore_agent","3","interpret",("lore_",),(SOURCE,"loc_","prop_","cul_","dlg_")),
    _spec("dlgx_agent","3.2","compose",("dlgx_",),("cast_","dlg_","chr_","rel_","cfl_"),
          fanout=FANOUT_ROSTER_THEN_EACH,roster_emits=ROSTER_PLAN,roster_unit="exchange",scope_sensitive=True),
    _spec("arc_agent","3.4","interpret",("arc_",),("rel_","chr_","cast_","dlg_","dlgx_","fac_"),
          fanout=FANOUT_PER_ENTITY,fanout_over="cast_",scope_sensitive=True),

    _spec("viewer_agent","3.5","interpret",("vw_",),("chr_","nar_","dlg_","dlgx_","lore_"),scope_sensitive=True),
    _spec("movement_action_agent","3.5","compose",("mov_",),
          ("chr_","arc_","loc_","subloc_","cast_","xtr_","crd_","prop_","rel_","dlg_","dlgx_"),
          fanout=FANOUT_PER_ENTITY,fanout_over="chr_",scope_sensitive=True),
    _spec("states_agent","3.5","compose",("state_","state_trigger_"),
          ("cast_","age_","cul_","fac_","lane_","chr_","prop_",SOURCE),
          fanout=FANOUT_PER_ENTITY,fanout_over="cast_",scope_sensitive=True),
    _spec("presence_agent","3.5","compose",(),
          (SOURCE,"chr_","lane_","cast_","xtr_","crd_","spc_","loc_","subloc_","dlg_"),
          scope_sensitive=True,patches_field="applies"),

    _spec("scene_agent","4","compose",("scene_",),("syn_","chr_","nar_","ke_","arc_","vw_",SCOPE),scope_sensitive=True),
    _spec("cuts_agent","4","compose",("cut_",),("syn_","chr_","nar_","ke_","arc_","vw_",SCOPE),scope_sensitive=True),
    _spec("page_agent","4","compose",("page_",),("syn_","chr_","nar_","ke_","arc_","vw_",SCOPE),scope_sensitive=True),
    _spec("beat_agent","5","compose",("beat_","evt_"),("scene_","chr_","dlg_","dlgx_","mov_","nar_"),
          fanout=FANOUT_PER_ENTITY,fanout_over="scene_",scope_sensitive=True),
    _spec("panel_agent","5","compose",("panel_",),("page_","chr_","arc_","dlg_","dlgx_","mov_","xtr_","crd_"),
          fanout=FANOUT_PER_ENTITY,fanout_over="page_",scope_sensitive=True),
    _spec("frame_agent","6","render",("frame_",),
          ("beat_","evt_","panel_","chr_","arc_","mov_","loc_","subloc_","state_","dlg_","dlgx_","xtr_","crd_","vis_"),
          fanout=FANOUT_PER_CHUNK,scope_sensitive=True),
    _spec("blocking_agent","7","render",(),("frame_","panel_","mov_","loc_","subloc_",SOURCE),
          fanout=FANOUT_PER_CHUNK,scope_sensitive=True,patches_field="position,bearing",chunk_handoff=HANDOFF_BOUNDARY_FRAME),
    _spec("atmosphere_agent","7","render",(),("frame_","panel_","aes_","vis_","chr_"),
          fanout=FANOUT_PER_CHUNK,scope_sensitive=True,patches_field="light,weather"),
    _spec("sfx_agent","7","render",(),("frame_","panel_","mov_","dlg_","dlgx_","aes_"),
          fanout=FANOUT_PER_CHUNK,scope_sensitive=True,patches_field="sound"),
    _spec("package_agent","8","render",("media_","image_","sound_","video_","comic_page_"),("frame_","panel_","dlg_","dlgx_","mov_","state_","chr_")),

    _spec("clip_planner_agent","9","render",(),_VIDEO_CONTEXT,
          fanout=FANOUT_PER_CHUNK,scope_sensitive=True,patches_field="video_clip_plan_v2"),
    _spec("video_acting_agent","10","render",(),_VIDEO_CONTEXT,
          fanout=FANOUT_PER_CHUNK,scope_sensitive=True,patches_field="video_acting_plan_v2"),
    _spec("video_motion_agent","11","render",(),_VIDEO_CONTEXT,
          fanout=FANOUT_PER_CHUNK,scope_sensitive=True,patches_field="video_motion_plan_v2"),
)

AGENTS = {s.name:s for s in _TABLE}
PATCH_TARGETS = ("frame_","panel_")
PATCH_FIELDS = tuple(dict.fromkeys(f for s in _TABLE if s.wave == PATCH_WAVE for f in s.patch_fields))
WAVE_ORDER = ("1","2","2.2","2.5","2.7","3","3.2","3.4","3.5","4","5","6","7","8","9","10","11")
SCOPE_BRANCHING_WAVES = tuple(w for w in WAVE_ORDER if any(s.scope_sensitive for s in _TABLE if s.wave == w))
SCOPE_SHARED_WAVES = tuple(w for w in WAVE_ORDER if w not in SCOPE_BRANCHING_WAVES and any(s.wave == w for s in _TABLE))

def owner_of_namespace(prefix):
    for s in _TABLE:
        if prefix in s.namespaces: return s.name
    raise KeyError(f"no agent mints {prefix!r}")

def _wave4_spec(policy):
    spec=AGENTS.get(policy.scope.wave4_agent)
    if spec is None: raise ValueError(f"scope {policy.scope.name!r} names unknown wave-4 agent")
    return spec

def _chunk_prefix(policy): return _wave4_spec(policy).namespaces[0]

def fanout_over_for(spec, policy):
    if spec.fanout_over is not None: return spec.fanout_over
    if spec.fanout == FANOUT_NONE: return None
    if spec.wave in (FRAME_WAVE,PATCH_WAVE,*VIDEO_WAVES): return _chunk_prefix(policy)
    return None

def _resolved(spec, policy):
    over=fanout_over_for(spec,policy); return spec if over == spec.fanout_over else replace(spec,fanout_over=over)

def agents_at(wave): return [s for s in _TABLE if s.wave == wave]

def agents_for(wave, policy):
    if wave not in WAVE_ORDER: raise ValueError(f"{wave!r} is not a wave; pipeline: {' '.join(WAVE_ORDER)}")
    if wave == GATED_WAVE and not policy.runs_freedom_gated(): return []
    if wave == "4": return [_resolved(_wave4_spec(policy),policy)]
    if wave == "5":
        name=policy.scope.wave5_agent
        if name is None: return []
        spec=AGENTS.get(name)
        if spec is None: raise ValueError(f"scope {policy.scope.name!r} names unknown wave-5 agent")
        return [_resolved(spec,policy)]
    if wave == FRAME_WAVE and picture_wave_for(policy) == "5": return []
    if wave == "8": return []
    return [_resolved(s,policy) for s in _TABLE if s.wave == wave]

def picture_wave_for(policy): return "5" if policy.scope.wave5_agent == "panel_agent" else FRAME_WAVE

def patch_targets_for(policy): return ("panel_",) if policy.scope.wave5_agent == "panel_agent" else ("frame_",)

__all__ = [
    "AgentSpec","AGENTS","WAVE_ORDER","SCOPE_BRANCHING_WAVES","SCOPE_SHARED_WAVES","DEEPSEEK_WAVES","IMAGE_WAVES","VIDEO_WAVES","VIDEO_AGENT_NAMES",
    "FRAME_WAVE","PATCH_WAVE","PATCH_TARGETS","PATCH_FIELDS","GATED_WAVE","NODES","PATCHES","HANDOFF_NONE",
    "HANDOFF_BOUNDARY_FRAME","HANDOFF_EXIT_STATE","CHUNK_HANDOFFS","CHAINED_HANDOFFS","FANOUT_NONE","FANOUT_ROSTER_THEN_EACH",
    "FANOUT_PER_ENTITY","FANOUT_PER_CHUNK","FANOUT_PER_SOURCE_CHUNK","FANOUT_SHAPES","ROSTER_PLAN","ROSTER_SHAPES","SOURCE","SCOPE","PICTURE_NAMESPACES",
    "agents_for","agents_at","fanout_over_for","owner_of_namespace","patch_targets_for","picture_wave_for",
]
