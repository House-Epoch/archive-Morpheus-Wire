---
permalink: luna-portal/repos/story-atom/docs/legacy-pregraph/readme
title: README
type: note
---

> ## CLEAR AUTHORITY: one owner per job, never intertwined (EJ, 2026-10-26)
> - **Story Atom (`storyatom-cloud-mcp`) owns and runs the story engine:** the graph, the source cut, the Time Graph, the name merge pre-binding, binding, every graph prompt, the build.
> - **Morpheus Wire (`morpheus-cloud-mcp`) makes the media from that graph.** It reads Story Atom's graph and never writes the story.
> - **Homepage (Cloud Studio) owns the chat agent integration, nothing more.** It calls Story Atom and Morpheus Wire through their tools; it holds no engine and no media code.
> - **Never intertwined.** No repo imports, copies or reads another repo's code or files; they meet only through the owner's tools and APIs. Work lands only in the repo that owns it.
>
> And the **no code checks** rule: no code checks, verifies, filters or overrides LLM output or its graph operations; the only deterministic step is the name merge pre-binding (business-vault `Rule-No-Code-Checks.md`).

# pregraph: the Story Atom graph engine

> **Legacy build (STORY_ATOM_BUILD=legacy, one release).** The default build is now the hybrid (`service/sa/hybrid/`, engine in `hybrid/`; see `docs/hybrid-wiring.md`). This engine runs only with the rollback setting `STORY_ATOM_BUILD=legacy`. `pregraph.mjs`'s `callModel`, governor and request timeout are still shared by both builds.

Turns a story source into a Story Atom graph: the source is cut into time points, then

1. **Time Graph** (`pregraph.mjs`, prompt `skill/prompts/time_graph.md`): 4 time points per call, every call at once. It extracts cast, wardrobe, locations, props, verbatim dialogue, action, time of day and owners.
2. **Graph Binding** (`skill/binding.mjs`, prompts `skill/prompts/binding_*.md`), two passes of:
   - **Round 1:** the name merge pre-binding (`merge-rules.mjs`, `names.mjs`) with one merge check, then one whole-list call per kind (characters, places with code-built evidence and the `read_slices` tool, time of day), plus the mention calls (`mentions.mjs`). Place parents land exactly as the model gave them (EXP-021).
   - **Round 2:** owners of dialogue, action and wardrobe.

Models: OpenAI `gpt-6-luna` by default (`CONFIG` in `pregraph.mjs`). Story Atom's definitions (forms, semantics, ids, level DAG, validator) are read from this repo (`sa-root.mjs`); `STAGE2_SA_ROOT` overrides it.

- **Tests:** `npm run test:pregraph` (part of `npm test`).
- **Binding only, in process, on a file store:** `skill/run-binding-only.mjs` (see its header).

## Service-owned build

`story_atom_pregraph_start {project_id}` starts the build for an owned project as a durable `sa_runs` record. Poll the owner-scoped `story_atom_run {run}` tool for execution status and `graph_status`; the latter is set only after a canonical `story_atom_next` readback. The worker calls Story Atom's own project tools with the requesting user identity and skips its own run while polling the project cursor.

## Where it came from
Moved from `House-Epoch/morpheuswire-homepage` `studio/` at `3ee5fb8` (homepage `main`, 2026-10-26), where it had grown since 2026-10-22, mostly without PRs. The engine files and prompts are unchanged.

What was left in the Studio: the run journal, build ticker, `pregraph-record` / `pregraph-resume`, and the graph-note chat prompts.

Next steps of the move:
1. Story Atom runs the build itself and exposes it through its own tools.
2. The Studio only asks for a build; it imports no engine code.
3. The homepage copy is deleted.