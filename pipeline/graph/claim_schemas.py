"""S2 — Bible + Story claim schemas (strict JSON for grok-latest).

Authoritative shapes from redesign §3. Used for:
- validation of LLM claim JSON
- JSON Schema export for xai structured output
- prompt↔schema truth-pass tests
"""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

ArbitrationAction = Literal["confirm", "merge", "split", "add", "drop"]
EntityKind = Literal["cast", "location", "prop"]
NarrativeType = Literal["main_plot", "story_narrative", "character_arc"]
KindHint = Literal[
    "establish",
    "character",
    "dialogue",
    "action",
    "reaction",
    "weight",
    "transition",
]


# ── Bible claim ──────────────────────────────────────────────────────────────


class CensusArbitration(BaseModel):
    """Per-census-candidate verdict (bible agent)."""

    candidate_id: str = ""
    action: ArbitrationAction = "confirm"
    reason: str = ""
    # merge/split/add targets
    into_id: str = ""  # merge into this id
    new_id: str = ""  # add/split result id
    display_name: str = ""
    kind: EntityKind = "cast"


class BibleEntityClaim(BaseModel):
    """Structural entity shell — no appearance prose."""

    id: str
    kind: EntityKind = "cast"
    display_name: str = ""
    role: str = ""  # protagonist|antagonist|supporting|…
    narrative_function: str = ""
    # cast
    age: str = ""
    age_edges: list[str] = Field(default_factory=list)  # related cast ids / age tags
    initial_state_tags: list[str] = Field(default_factory=list)
    # location
    parent_location_id: str = ""  # containment
    # prop
    owner_cast_id: str = ""
    # enrichable field names only (never prose values)
    fields_to_enrich: list[str] = Field(default_factory=list)
    provisional: bool = False
    claim_tensions: list[str] = Field(default_factory=list)

    @field_validator("id")
    @classmethod
    def _id_nonempty(cls, v: str) -> str:
        if not str(v or "").strip():
            raise ValueError("entity id required")
        return str(v).strip()


class WorldRulesClaim(BaseModel):
    """Structural world rules only — short statements, no essays."""

    era: str = ""
    culture: str = ""
    technology_level: str = ""
    physics: str = ""
    principles: str = ""
    architecture_style: str = ""
    controlled_vocab: dict[str, str] = Field(default_factory=dict)
    style_tags: list[str] = Field(default_factory=list)


class BibleClaim(BaseModel):
    """Stage 1B Bible agent output — what EXISTS."""

    arbitration: list[CensusArbitration] = Field(default_factory=list)
    entities: list[BibleEntityClaim] = Field(default_factory=list)
    world_rules: WorldRulesClaim = Field(default_factory=WorldRulesClaim)
    meta: dict[str, Any] = Field(default_factory=dict)

    def entity_ids(self) -> set[str]:
        return {e.id for e in self.entities if e.id}

    def entities_by_id(self) -> dict[str, BibleEntityClaim]:
        return {e.id: e for e in self.entities if e.id}


# ── Story claim ──────────────────────────────────────────────────────────────


class StorySpineClaim(BaseModel):
    logline: str = ""
    arc: list[str] = Field(default_factory=list)
    throughline: str = ""


class DialogueGistItem(BaseModel):
    cast_id: str = ""
    tone: str = ""
    gist: str = ""


class VisualRequirementsClaim(BaseModel):
    environment_keywords: list[str] = Field(default_factory=list)
    pacing: str = ""
    key_visual_moments: list[str] = Field(default_factory=list)


class FrameBulletClaim(BaseModel):
    local_index: int = 1
    kind_hint: str = "action"
    line: str = ""
    cast_hint: list[str] = Field(default_factory=list)
    prop_hint: list[str] = Field(default_factory=list)
    has_dialogue: bool = False


class StoryBeatClaim(BaseModel):
    beat_id: str
    title: str = ""
    time_of_day: str = ""
    cast_present: list[str] = Field(default_factory=list)
    primary_location: str = ""
    props_present: list[str] = Field(default_factory=list)
    source_anchor: str = ""
    beat_intent: str = ""
    entry_state: str = ""
    exit_state: str = ""
    arc_position: str = ""
    what_happens: str = ""
    dialogue_gist: list[DialogueGistItem] = Field(default_factory=list)
    visual_requirements: VisualRequirementsClaim = Field(
        default_factory=VisualRequirementsClaim
    )
    frame_bullets: list[FrameBulletClaim] = Field(default_factory=list)

    @field_validator("beat_id")
    @classmethod
    def _beat_id(cls, v: str) -> str:
        if not str(v or "").strip():
            raise ValueError("beat_id required")
        return str(v).strip()

    @model_validator(mode="before")
    @classmethod
    def _coerce_dialogue_gist(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        migrated = dict(data)
        gist = migrated.get("dialogue_gist")
        if isinstance(gist, str) and gist.strip():
            migrated["dialogue_gist"] = [{"cast_id": "", "tone": "", "gist": gist}]
        return migrated


class PropTrackClaim(BaseModel):
    prop_id: str = ""
    introduced_beat: str = ""
    held_by: str = ""
    resolved_beat: str = ""


class CastArcLineClaim(BaseModel):
    cast_id: str = ""
    per_beat: list[str] = Field(default_factory=list)


class KnowledgeAsymmetryClaim(BaseModel):
    beat_boundary: str = ""
    note: str = ""


class ContinuityChainClaim(BaseModel):
    prop_tracks: list[PropTrackClaim] = Field(default_factory=list)
    cast_arc_lines: list[CastArcLineClaim] = Field(default_factory=list)
    knowledge_asymmetry: list[KnowledgeAsymmetryClaim] = Field(default_factory=list)


class ThreadBeatTag(BaseModel):
    beat_id: str = ""
    intensity: float = 0.5


class NarrativeThreadClaim(BaseModel):
    thread_id: str = ""
    name: str = ""
    description: str = ""
    narrative_type: str = "main_plot"
    is_main_plot: bool = False
    related_entity_ids: list[str] = Field(default_factory=list)
    beat_tags: list[ThreadBeatTag] = Field(default_factory=list)


class StoryClaim(BaseModel):
    """Stage 1B Story agent output — what HAPPENS."""

    story_spine: StorySpineClaim = Field(default_factory=StorySpineClaim)
    beats: list[StoryBeatClaim] = Field(default_factory=list)
    continuity_chain: ContinuityChainClaim = Field(default_factory=ContinuityChainClaim)
    narrative_threads: list[NarrativeThreadClaim] = Field(default_factory=list)
    # Invention sensitivities (REP) — claim metadata, not graph pollution
    invention_sensitivities: list[str] = Field(default_factory=list)
    meta: dict[str, Any] = Field(default_factory=dict)

    def all_entity_refs(self) -> set[str]:
        """Collect cast/loc/prop ids referenced by story claim."""
        refs: set[str] = set()
        for beat in self.beats:
            refs.update(beat.cast_present or [])
            refs.update(beat.props_present or [])
            if beat.primary_location:
                refs.add(beat.primary_location)
            for g in beat.dialogue_gist or []:
                if g.cast_id:
                    refs.add(g.cast_id)
            for b in beat.frame_bullets or []:
                refs.update(b.cast_hint or [])
                refs.update(b.prop_hint or [])
        for track in self.continuity_chain.prop_tracks or []:
            if track.prop_id:
                refs.add(track.prop_id)
            if track.held_by:
                refs.add(track.held_by)
        for arc in self.continuity_chain.cast_arc_lines or []:
            if arc.cast_id:
                refs.add(arc.cast_id)
        for th in self.narrative_threads or []:
            refs.update(th.related_entity_ids or [])
        return {r for r in refs if str(r).strip()}


# ── JSON Schema helpers (for xai strict mode) ────────────────────────────────


def bible_claim_json_schema() -> dict[str, Any]:
    return BibleClaim.model_json_schema()


def story_claim_json_schema() -> dict[str, Any]:
    return StoryClaim.model_json_schema()


def parse_bible_claim(data: Any) -> BibleClaim:
    if isinstance(data, BibleClaim):
        return data
    return BibleClaim.model_validate(data or {})


def parse_story_claim(data: Any) -> StoryClaim:
    if isinstance(data, StoryClaim):
        return data
    return StoryClaim.model_validate(data or {})


# Field names mandated in story prompts (truth-pass)
STORY_MANDATE_FIELDS = (
    "story_spine.logline",
    "story_spine.arc",
    "story_spine.throughline",
    "beats[].beat_intent",
    "beats[].entry_state",
    "beats[].exit_state",
    "beats[].what_happens",
    "beats[].frame_bullets",
)

BIBLE_MANDATE_FIELDS = (
    "arbitration",
    "entities",
    "world_rules",
    "entities[].id",
    "entities[].kind",
    "entities[].display_name",
)

__all__ = [
    "BIBLE_MANDATE_FIELDS",
    "BibleClaim",
    "BibleEntityClaim",
    "CensusArbitration",
    "ContinuityChainClaim",
    "FrameBulletClaim",
    "NarrativeThreadClaim",
    "STORY_MANDATE_FIELDS",
    "StoryBeatClaim",
    "StoryClaim",
    "StorySpineClaim",
    "WorldRulesClaim",
    "bible_claim_json_schema",
    "parse_bible_claim",
    "parse_story_claim",
    "story_claim_json_schema",
]
