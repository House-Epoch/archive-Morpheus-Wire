# AGENT_READ_HERE_FIRST

This folder is the priority onboarding surface for agents working in Morpheus Wire.
It replaces the prior accumulated notes with the current rebuild contract.

## Read Order

1. `CANONICAL_REBUILD_ARCHITECTURE.md`
2. `REP_COORDINATION_PROTOCOL.md`
3. `AGENT_OPERATING_RULES.md`

## Source Of Truth

- Rebuild design: `$MORPHEUS_DOCS_ROOT/morpheus_redesign.md`
- REP definition: `$MORPHEUS_DOCS_ROOT/REP.pdf`
- Stable repo snapshot: `docs/Architectural_Report.md`

## Required Architecture Refresh

After substantial code changes or architecture decisions, refresh the repo snapshot:

```bash
bash docs/Architecture/run_architecture_reports.sh
```

The generated entrypoint is `docs/Architectural_Report.md`. The snapshot must include codebase and instruction material, including this folder, while excluding secrets, generated runtime artifacts, generated media, local projects, and other non-representative outputs.

## Active Rebuild Principle

Phase 1 LLM authoring uses xAI `grok-latest` structured outputs and JSON
construction blocks as the authored contract. Any delimiter-style
`creative_output/manifest.md` text is a deterministic compatibility projection
for the current parser, not model-authored DSL. Phase 3 graph data must be
stored directly in canonical nodes and used directly for prompts. Do not add
intermediate adapter objects, renamed field layers, legacy prompt packets, or
fallback construction paths.
