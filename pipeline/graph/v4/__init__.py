"""NarrativeGraph v4 load-boundary models (ENGINE_COMPLETENESS PR-04).

In-memory v4 is the strict authored shape. Default **save remains v3-compatible**
until cutover (MORPHEUSWIRE_GRAPH_SCHEMA=4 per project).

This package holds pure models + content_hash helpers; migration adapters live
in ``pipeline.graph.schema_migrations`` / store load path.
"""

from __future__ import annotations

from pipeline.graph.v4.models import (
    GRAPH_SCHEMA_VERSION_V4,
    FrameSpecV4,
    NarrativeGraphV4,
    content_hash_payload,
)
from pipeline.graph.v4.adapters import audit_v3_overlaps, v3_to_v4

__all__ = [
    "GRAPH_SCHEMA_VERSION_V4",
    "FrameSpecV4",
    "NarrativeGraphV4",
    "content_hash_payload",
    "audit_v3_overlaps",
    "v3_to_v4",
]
