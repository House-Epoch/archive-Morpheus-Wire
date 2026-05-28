"""Media-tool skills — schema-first, mechanical, surface-level.

See docs/archive/build_specs/media_tools_plan.md for the design contract.
Skills here must not import from pipeline/orchestrator, manifest_*, phase3_*,
or pipeline/agent/context/. AST-enforced in a follow-up test.
"""

from __future__ import annotations

MEDIA_TOOL_SKILLS: list[str] = []
