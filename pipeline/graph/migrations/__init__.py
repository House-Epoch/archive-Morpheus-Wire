"""Graph ontology migrations (graph_schema_version bumps)."""

from pipeline.graph.migrations.v1_to_v2 import migrate_v1_to_v2

__all__ = ["migrate_v1_to_v2"]
