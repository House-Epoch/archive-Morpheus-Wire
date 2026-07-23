"""Named agent response contracts for the graph-first pipeline."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AgentQualityReport(ContractModel):
    """Concise, operational disclosure of coverage and node logic.

    These are deliberately not chain-of-thought fields. Agents report the
    externally checkable coverage they satisfied and the graph invariants they
    checked before returning their structured node payload.
    """

    coverage: list[str] = Field(
        min_length=1,
        description="Concise checklist of source/context coverage fulfilled by this output.",
    )
    logic_checks: list[str] = Field(
        min_length=1,
        description="Concise externally checkable graph and production-logic checks performed.",
    )

    @field_validator("coverage", "logic_checks")
    @classmethod
    def _quality_items_must_be_nonblank(cls, value: list[str]) -> list[str]:
        if any(not item.strip() for item in value):
            raise ValueError("quality disclosure entries must be non-blank")
        return value


class TargetedRepairPatch(ContractModel):
    """One surgical JSON-Pointer edit against an already accepted draft."""

    path: str = Field(
        min_length=1,
        description="JSON Pointer to the field explicitly listed in the repair sheet.",
    )
    operation: Literal["replace", "add", "remove"] = "replace"
    value: Any = None


class TargetedRepairOutput(AgentQualityReport):
    """Repair response containing only the fields that failed validation."""

    patches: list[TargetedRepairPatch] = Field(min_length=1)
    assumptions: list[str] = Field(default_factory=list)
    missing_dependencies: list[str] = Field(default_factory=list)


class SourceEvidence(ContractModel):
    document_id: str
    excerpt: str


class PrincipleOutput(ContractModel):
    tag: str
    description: str


class SpeciesOutput(ContractModel):
    species_id: str
    description: str


class WorldPayload(ContractModel):
    era: str
    advancements: str
    principles: list[PrincipleOutput]
    species_records: list[SpeciesOutput]


class LocationOutput(ContractModel):
    id: str
    name: str
    classification: Literal["named", "implied", "cast_contacted"]
    description: str
    evidence: list[SourceEvidence]
    inferred: bool


class WorldAgentOutput(AgentQualityReport):
    world: WorldPayload
    locations: list[LocationOutput]
    assumptions: list[str]
    missing_dependencies: list[str]


class EventOutput(ContractModel):
    id: str
    summary: str
    evidence: list[SourceEvidence]


class NarrativeOutput(ContractModel):
    id: str
    description: str
    events: list[str]


class StoryAgentOutput(AgentQualityReport):
    synopsis: str
    key_events: list[EventOutput]
    narratives: list[NarrativeOutput]
    assumptions: list[str]
    missing_dependencies: list[str]


class DialogueOutput(ContractModel):
    id: str
    speaker_id: str
    text: str
    evidence: list[SourceEvidence]
    invented: bool
    delivery: str


class SceneOutput(ContractModel):
    id: str
    number: int = Field(ge=1)
    title: str
    summary: str = ""
    start: str
    events: list[str]
    end_fulfillment: str
    cast_present: list[str]
    locations: list[str]
    sublocations: list[str]
    props_present: list[str]
    dialogue: list[DialogueOutput]
    narrative: str


class SceneAgentOutput(AgentQualityReport):
    scenes: list[SceneOutput]
    assumptions: list[str]
    missing_dependencies: list[str]


class WardrobeOutput(ContractModel):
    headwear: str
    top: str
    bottom: str
    footwear: str
    accessories: str
    hair_style: str


class CastStateOutput(ContractModel):
    tag: str
    trigger: str
    wardrobe: WardrobeOutput
    description: str


class GenotypeOutput(ContractModel):
    gender: str
    hair_color: str
    eye_color: str
    species: str


class PhenotypeOutput(ContractModel):
    hair_length: str
    height: str
    stature: str


class CastOutput(ContractModel):
    id: str
    name: str
    tier: Literal["key", "extra"]
    genotype: GenotypeOutput
    age: str
    phenotype: PhenotypeOutput
    states: list[CastStateOutput]
    evidence: list[SourceEvidence]
    inferred: bool


class CastAgentOutput(AgentQualityReport):
    cast: list[CastOutput]
    assumptions: list[str]
    missing_dependencies: list[str]


class PropStateOutput(ContractModel):
    tag: str
    appearance_delta: str
    trigger: str


class PropOutput(ContractModel):
    id: str
    name: str
    appearance: str
    function: str
    states: list[PropStateOutput]
    evidence: list[SourceEvidence]
    inferred: bool


class PropAgentOutput(AgentQualityReport):
    props: list[PropOutput]
    assumptions: list[str]
    missing_dependencies: list[str]


class PropPlacementOutput(ContractModel):
    prop_id: str
    entity_path: str


class CameraAnchorOutput(ContractModel):
    name: str
    entity_path: str


class SpatialMapOutput(ContractModel):
    structures: list[dict[str, Any]]
    navigable_areas: list[str]


class SpatialLocationOutput(ContractModel):
    location_id: str
    build_source: str
    map: SpatialMapOutput
    prop_placements: list[PropPlacementOutput]
    camera_anchors: list[CameraAnchorOutput]


class SpatialAgentOutput(AgentQualityReport):
    locations_3d: list[SpatialLocationOutput]
    assumptions: list[str]
    missing_dependencies: list[str]


class PerformanceOutput(ContractModel):
    cast_id: str
    note: str


class StateBindingOutput(ContractModel):
    entity_id: str
    state_tag: str
    base_reset: bool


class BeatActOutput(ContractModel):
    t: float = Field(ge=0)
    lines: list[str] = Field(min_length=1)


class BeatOutput(ContractModel):
    id: str
    order: int = Field(ge=1)
    location_id: str
    sublocation_id: str
    time_of_day: Literal["dawn", "day", "dusk", "night"]
    initial_action: str
    resolving_action: str
    performance: list[PerformanceOutput]
    dialogue_ids: list[str]
    cast_states: list[StateBindingOutput]
    prop_states: list[StateBindingOutput]
    duration_target: float = Field(gt=0)
    narration: str
    act: BeatActOutput


class BeatAgentOutput(AgentQualityReport):
    scene_id: str
    beats: list[BeatOutput]
    assumptions: list[str]
    missing_dependencies: list[str]


class SpatialActOutput(AgentQualityReport):
    """Cast-only SpatialLang act compiled against an existing world."""

    beat_id: str
    t: float = Field(ge=0)
    lines: list[str] = Field(min_length=1)
    assumptions: list[str] = Field(default_factory=list)
    missing_dependencies: list[str] = Field(default_factory=list)


class FrameValidatorOutput(AgentQualityReport):
    valid: bool
    errors: list[str]
    warnings: list[str]


class TrailerSlotOutput(ContractModel):
    order: int = Field(ge=1)
    role: Literal["hook", "escalation", "button"]
    beat: str
    narration: str
    reuse_frames: list[str]
    dialogue_ids: list[str] = Field(default_factory=list)


class TrailerCutOutput(AgentQualityReport):
    source_project: str
    slots: list[TrailerSlotOutput]
    withheld: list[str]
    assumptions: list[str]


class PageOutput(ContractModel):
    id: str
    number: int = Field(ge=1)
    beats: list[str]
    frames: list[str]
    dialogue_map: list[dict[str, Any]]
    onomatopoeia_cues: list[str]


class PageBatchOutput(AgentQualityReport):
    scene_id: str
    pages: list[PageOutput] = Field(min_length=2, max_length=4)
    assumptions: list[str]


CONTRACTS: dict[str, type[ContractModel]] = {
    "targeted_repair_schema": TargetedRepairOutput,
    "world_schema": WorldAgentOutput,
    "story_schema": StoryAgentOutput,
    "scene_schema": SceneAgentOutput,
    "cast_schema": CastAgentOutput,
    "prop_schema": PropAgentOutput,
    "3d_location_schema": SpatialAgentOutput,
    # Provider-safe alias: xAI schema names must begin with an ASCII letter.
    "spatial_3d_location_schema": SpatialAgentOutput,
    "beat_schema": BeatAgentOutput,
    "spatial_act_schema": SpatialActOutput,
    "frame_validator_schema": FrameValidatorOutput,
    "trailer_cut_schema": TrailerCutOutput,
    "page_batch_schema": PageBatchOutput,
}


def schema_for(name: str) -> dict[str, Any]:
    try:
        return CONTRACTS[name].model_json_schema()
    except KeyError as exc:
        raise KeyError(f"unknown ensemble contract: {name}") from exc


def validate_contract(name: str, payload: dict[str, Any]) -> ContractModel:
    try:
        return CONTRACTS[name].model_validate(payload)
    except KeyError as exc:
        raise KeyError(f"unknown ensemble contract: {name}") from exc


__all__ = ["CONTRACTS", "ContractModel", "SpatialActOutput", "schema_for", "validate_contract"]
