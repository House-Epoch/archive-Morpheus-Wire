# Story Atom — MCP Core Loop

Story Atom turns source text into a time-anchored story graph. **An LLM agent does all the reasoning. An MCP server does all the scheduling, state and orchestration.** The same server runs locally and in the cloud; nothing structural changes between them.

Earlier LAYA / small-model / decision-model work is retired and lives in `archive/laya_era/` (and on branch `laya-experimental`). Nothing in this branch depends on it.

## The one rule of the loop

The agent is never "driven" by our code calling a model. The agent drives itself by calling MCP tools, and **every tool reply carries the next unit of work plus the exact instructions for it.** The server is the agent's external memory (the "hippocampus"): it holds all state so the agent's context stays small.

```
agent ──call──▶ next_job()           ◀─ server returns: job, instructions, schema slice, source text
agent ──call──▶ submit_job(answer)   ◀─ server validates, stores, logs, returns the next job
... repeat until server returns {done: true}
```

## Source

- Input is one raw text. The server cuts it into **time points** (TP_0001 …). Every claim in the graph must cite at least one time point.
- If there is no source, the conversational agent writes it with the user. **User-approved text is saved as source** and cut into time points like any other.

## Job 1 — Lay out the data points (single pass)

Batches of time points. For each, the agent returns only:

- `cast` — explicit proper names of people (titles stay attached: "Officer Reed")
- `locations` — explicit proper names of places
- `dialogue` — speaker + start/end time point IDs. **Dialogue text is never copied.**

Not labelled in Job 1: pronouns, roles ("the bartender"), descriptions ("the room").

## Job 2 — Populate from structure

The server cuts the Job 1 graph per data point (a character, a place, a dialogue span) with all of its time points, and redelivers it with:

- that slice of the graph,
- the matching source text,
- **the full Story Atom schema** (`story-atom-seed-specification-v2.md`).

The agent populates freely from context. Every node and edge it adds must point to a source time point.

## Scheduling

- Every tool call is logged in `records/loop/<run>/calls.jsonl`: job type, target items, time points, start, end, duration, tokens.
- Jobs are ranked by measured cost. Fast jobs run first to build the scaffold; heavy jobs follow.
- The finished graph is the base for later RAG search.

## Laws

1. **One authoritative input.** A run starts from the raw source text only.
2. **No inherited answers.** No run reads names, lists or labels from an earlier run. Context built step by step inside one run is fine.
3. **No formatting shortcuts.** No capitalisation rules or hand-made filters.
4. **Anchoring over accuracy.** Misses are costly; false alarms are cheap.
5. **Answer keys are opened only by a separate scoring step after a run.**
6. **Never report a run as started or finished without a verified tool result.** Past evidence is never rewritten.

## Layout

- `src/hippo/` — the core loop (MCP server + state)
- `src/pregraph/` — time-point chunker
- `src/mcp/`, `src/pipeline/` — graph tools (being cleaned of retired references)
- `ui/navigator-app/` — live graph viewer
- `records/` — runs and logs
- `archive/laya_era/` — retired work, read-only
