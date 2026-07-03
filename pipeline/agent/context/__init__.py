"""Read-only context-query tools for the Morpheus agent.

Tools here surface manifest + creative documents as immutable typed
snapshots. They never mutate. They are the only path through which agent
reasoning sees project state — skills and evaluators do not read manifest
themselves; they receive snapshots via OperationContext.
"""

from __future__ import annotations

CONTEXT_QUERY_TOOLS: list[str] = []
