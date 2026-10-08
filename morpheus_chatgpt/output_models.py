"""Schemas of existing MCP result envelopes; no domain or lifecycle authority.

The service modules still author and validate these records. These presentation
models let the SDK publish exact structuredContent schemas without hand-written
protocol serialization or a second story model.
"""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel, StrictInt


MetadataRevision = Annotated[StrictInt, Field(ge=0, le=9_007_199_254_740_991)]
Nonnegative = Annotated[StrictInt, Field(ge=0)]


class OutputModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ProjectRecord(OutputModel):
    project_id: str
    name: str | None
    metadata_revision: MetadataRevision | None
    metadata_revision_status: Literal["recorded", "unavailable"]
    listing_status: str | None
    created_at: str | None
    updated_at: str | None
    revision: str | StrictInt | None
    revision_status: Literal["recorded", "unavailable"]


class AssetRecord(OutputModel):
    asset_id: str
    project_id: str
    logical_path: str
    role: Literal["story_source_reference", "story_projection", "media"]
    content_type: str | None
    sha256: str | None
    updated_at: str | None
    current_authority: Literal["not_established_by_asset_index"]


class ProjectListOutput(OutputModel):
    envelope_schema_version: Literal[1]
    projects: list[ProjectRecord]
    next_offset: Nonnegative | None
    pagination_consistency: Literal["live_index_not_snapshot"]


class ProjectRecallOutput(OutputModel):
    envelope_schema_version: Literal[1]
    project: ProjectRecord
    story_model: Literal["Story Atom"]
    read_only: Literal[True]
    current_story_revision: None
    current_story_status: Literal["requires_authoritative_source_pin"]


class AssetListOutput(OutputModel):
    envelope_schema_version: Literal[1]
    assets: list[AssetRecord]
    next_offset: Nonnegative | None
    pagination_consistency: Literal["live_index_not_snapshot"]
    selection: Literal["explicit_asset_id_and_hash_required"]
    note: Literal["An asset index does not prove which source or projection is current."]


class StorySnapshotOutput(OutputModel):
    envelope_schema_version: Literal[1]
    snapshot: AssetRecord
    story_model: Literal["Story Atom"]
    authority: Literal["projection_not_authoring_source"]
    text: str
    offset_unit: Literal["unicode_codepoints"]
    offset: Nonnegative
    total_characters: Nonnegative
    next_offset: Nonnegative | None


class MediaDeliveryOutput(OutputModel):
    envelope_schema_version: Literal[1]
    asset: AssetRecord
    url: str
    expires_in_seconds: Literal[300]
    delivery: Literal["short_lived_bearer_link"]
    revocation: Literal["project_revocation_blocks_new_links; issued_links_expire_within_300_seconds"]
    integrity: Literal["content_addressed_reference; recipient_should_verify_sha256"]


class CommandReceipt(OutputModel):
    schema_version: Literal[1]
    command_id: str
    project_id: str
    command_type: Literal["project.rename"]
    request_sha256: str
    expected_metadata_revision: MetadataRevision
    applied_metadata_revision: MetadataRevision
    name: str
    committed_at: str


class CurrentMetadata(OutputModel):
    project_id: str
    name: str
    metadata_revision: MetadataRevision
    updated_at: str


class RenameSuccess(OutputModel):
    envelope_schema_version: Literal[1]
    replayed: bool
    receipt: CommandReceipt
    current: CurrentMetadata
    current_matches_receipt: bool


class CommandLookupSuccess(OutputModel):
    envelope_schema_version: Literal[1]
    receipt: CommandReceipt | None


class ConflictRevision(OutputModel):
    metadata_revision: MetadataRevision


class CommandError(OutputModel):
    code: str
    message: str
    action: str
    retryable: bool
    outcome_unknown: bool
    command_id: str | None = None
    current: ConflictRevision | None = None


class CommandFailure(OutputModel):
    envelope_schema_version: Literal[1]
    error: CommandError


class RenameOutput(RootModel[RenameSuccess | CommandFailure]):
    # The union contains only objects. State the root type explicitly for the
    # 2025-11-25 protocol, which requires an object outputSchema at the root.
    model_config = ConfigDict(strict=True, json_schema_extra={"type": "object"})


class CommandLookupOutput(RootModel[CommandLookupSuccess | CommandFailure]):
    model_config = ConfigDict(strict=True, json_schema_extra={"type": "object"})
