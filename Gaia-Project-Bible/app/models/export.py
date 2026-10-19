"""Export models for World Bible Builder."""

from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from uuid import UUID
from enum import Enum


class ExportFormat(str, Enum):
    JSON = "json"
    MARKDOWN = "markdown"
    PDF = "pdf"
    CSV = "csv"


class ExportSubset(str, Enum):
    ALL = "all"
    CATEGORY = "category"
    SELECTED = "selected"


class ExportRequest(BaseModel):
    """Export request."""
    project_id: UUID
    format: ExportFormat
    subset: ExportSubset = ExportSubset.ALL
    category_prefix: Optional[str] = None  # For category subset
    entity_ids: Optional[List[UUID]] = None  # For selected subset


class ExportPreview(BaseModel):
    """Export preview."""
    project_id: UUID
    format: ExportFormat
    entity_count: int
    incomplete_count: int
    preview_content: str  # First N lines/chars
    estimated_size: str  # "~45 KB"


class ImportValidation(BaseModel):
    """Import validation result."""
    valid: bool
    errors: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    entity_count: int = 0
    categories_found: List[str] = Field(default_factory=list)

