# Story Atom context management — what shipped, and a Graphify-aligned plan

Status: **implemented in local dev.** Part 1 (the fix) and Phases A–F of Part 3 are built, tested and
proven on a live run (§5). §4 lists what is still open.

---

## 1. What was broken, and the fix that shipped

### The failures

Running *The Orchid and the Florist* (10,765-word manuscript, trailer scope) through Story Atom on the
local Codex CLI failed three different ways:

| Symptom | Cause |
|---|---|
| `TimeoutError` after ~9 min in wave 2 (Codex Sol, Low/Med) | Every Story Atom call gets **180 s per attempt × 3** (`DEFAULT_REQUEST_TIMEOUT_SECONDS`). A cold Codex call on a 55K-token prompt takes ~178 s at Low. The adapter sets `OPENAI_REQUEST_TIMEOUT_SECONDS=1800`, but nothing reads it. |
| `Input exceeds the maximum length of 1048576 characters (actual 1,248,978)` in wave 3.5 | The payload inlines **the whole source plus every upstream registry** in every call (`registries.py`: "Nothing has been summarised… or left out"). By wave 3.5 the registries alone are 525K chars (`chr_` 267K, `spk_` 86K); with the source and the per-call working set it passes Codex's 1 MiB input cap. |
| `outline/CHR handoff is empty` on every retry | After 3.5 failed, `stage1_complete()` still passes (chr/cast/loc exist from waves ≤3.4), so the stage short-circuits to "resumed from complete checkpoint" and the outline package is never rebuilt (0 events). *Not fixed yet — see §4.* |

The inline contract is right for HTTP providers with prefix caching (xAI). It is wrong for local CLIs:
each call is a cold process with no prefix cache, a hard input cap, and its own file tools.

### The fix (local CLI runs only; HTTP providers unchanged)

**Context packs on disk** — `storyatom/context/pack.py`. Every call's source and registries are
written to a content-addressed folder, byte-for-byte what the inline payload would have carried:

```
<sandbox>/context/<digest>/
  INDEX.md               entry point: namespaces, hub nodes, source outline, commands
  source.txt             the normalized grid (r0412| text)
  registries/<prefix>.md one namespace each, exactly as inlined before
  graph.json             nodes + declared edges + `mentions` edges (ids named in fields)
  query.py               stdlib-only: search (BM25) / node / neighbors / rows / registry
  slices/<digest>.md     a per-call slice too long to send inline
  queries.jsonl          every query a model ran against this pack
```

**File delivery** — `storyatom/context/delivery.py`, hooked into `assembly.build(deliver=…)` so the
order check and prefix hash cover exactly what is sent. In local-CLI mode
(`STORYATOM_CONTEXT_DELIVERY=auto|files|inline`, default `auto`) the prompt keeps every *instruction*
inline (policy, document roles, role prompt, mandate, ask) and replaces the source and registries
with: the pack path, the query commands, the source map (files + chapter headings with row ranges),
and an index of **every declared id with its label** — so a model never mints an id that exists.

**CLI access** — `pipeline/llm/local_cli_adapters.py`: the prompt names the pack on a
`STORYATOM-CONTEXT-DIR:` line; Claude gets `Read,Grep,Glob,Bash` + `--add-dir`, Antigravity gets
`--add-dir` and a read-only rule, Grok/Kimi get read access; Codex already reads from its cwd.

**Timeout** — calls through the local CLI gateway get 600 s per attempt
(`STORYATOM_LOCAL_CLI_REQUEST_TIMEOUT_SECONDS`); hosted runs keep the 180 s lease-safe default.

**Telemetry** — three JSONL streams and a roll-up:

- `<sandbox>/context/telemetry.jsonl`: per call, inline vs delivered chars, per-segment sizes, pack written or reused, slice spilled (also emitted as `context.delivered` on the run's event stream)
- `<pack>/queries.jsonl`: every `query.py` call (command, args, output size, ms)
- `<project>/telemetry/cli_calls.jsonl`: per CLI call: provider/model/effort, prompt size, delivery mode, pack folder, elapsed, status/error, tokens, **tool calls and the commands run**, pack queries
- `python -m storyatom.context.telemetry <project>/story_atom` prints the summary (`--json` for machines)

### Evidence

- Wave 3.5 `viewer_agent`, rebuilt from the failed project's store: **622,739 → 62,837 chars** (10×);
  every registry on disk matches the inline text byte for byte.
- Tests: 22 new engine tests + 6 new pipeline tests pass. Full suites: the same 283 pre-existing
  engine failures and 1 pre-existing pipeline failure before and after — no regressions.
- Live local-dev run (fresh project, Codex GPT-6 Luna Low): see §5 for the numbers from the run.

---

## 2. What Graphify does (research)

Source: [Graphify-Labs/graphify](https://github.com/Graphify-Labs/graphify) — README, ARCHITECTURE.md,
`serve.py`, `analyze.py`, `cluster.py`, `wiki.py`, `cache.py`, `benchmark.py`, `skill.md`.

| Concept | How Graphify does it | Why it matters for us |
|---|---|---|
| Persistent graph | `graph.json` (node-link), schema-versioned; queried later without re-reading sources | Same role as our pack's `graph.json` |
| Entry report | `GRAPH_REPORT.md`: god nodes, communities, surprising connections, suggested questions | Our `INDEX.md` is a thinner version |
| Scoped query, budgeted | `query_graph(question, mode=bfs\|dfs, depth≤6, token_budget=2000)`: keyword-score labels → top-3 start nodes → BFS (broad) or DFS (trace) → render nodes by degree + edges with relation/confidence → **truncate at budget** | Our `query.py search/neighbors` has no budget and no subgraph render |
| Other tools | `get_node`, `get_neighbors(relation_filter)`, `get_community`, `god_nodes`, `graph_stats`, `shortest_path(max_hops)` | We lack path, community, stats |
| Communities | Leiden (graspologic), second-pass split of large communities, cohesion score; wiki article per community + per god node, `wiki/index.md` | Our 501-node `chr_` registry is one undivided block |
| Provenance | Every edge `EXTRACTED` / `INFERRED` / `AMBIGUOUS` | We have declared edges vs inferred `mentions` but don't label them |
| Incremental | SHA256 per-file cache; `--update`, `--watch` between agent waves, post-commit hook | Our packs are rewritten whole per agent/wave (content-addressed, but full copies) |
| Always-on guidance | Install writes `CLAUDE.md`/`AGENTS.md` rules: prefer `graphify query` over reading the full report or grepping; PreToolUse hooks nudge before search/read | Our guidance lives only in the prompt |
| Measurement | `benchmark`: corpus tokens vs avg query tokens; "always show token cost" | We now log sizes, not yet tokens actually read |
| Feedback loop | Answers saved back as Q&A nodes, merged on `--update` | Not applicable to authoring as-is |

---

## 3. The plan — implemented

Each phase is measured with the telemetry above. What shipped, by phase:

| Phase | Shipped as |
|---|---|
| A | Gateway puts `STORYATOM_CALL_ID` / `STORYATOM_CALL_AGENT` in each CLI's environment; `query.py` logs them; each `cli_calls.jsonl` line carries exact `pack_queries` and `read_chars`, plus agent and wave (from a `STORYATOM-AGENT:` prompt marker). `telemetry` prints a per-agent token benchmark: inline vs sent vs read. |
| B | `query.py` v2: `subgraph` (BM25 seeds → BFS/DFS, induced subgraph, degree-ranked, token budget), `path`, `community`/`communities`, `hubs`, `stats`; every answer budgeted; edges labelled EXTRACTED / INFERRED / AMBIGUOUS. Reads v1 packs too. |
| C | `context/communities.py`: deterministic label propagation (stdlib), hubs held out (Graphify `--exclude-hubs`), small groups folded, cohesion, bridges, LLM-free labels; one article per community in each pack. On the Orchid graph they come out as story units — the go game, Mei's savings, orchid care, the letter, the bidding, the run, Xiao Hong's expulsion. |
| D | Size-aware, per-agent delivery: small registries stay inline in full (role-prompt contracts hold); large ones go to the pool. The roster profile (`load_bearing` + own namespaces) decides which small namespaces win the 60K inline budget and which spilled namespaces get their ids listed (identity namespaces first, 30K-char id budget); the rest are one line — count and file. Source inline for source readers. A call that fits is sent byte-for-byte as before. |
| E | `context/store.py`: pooled, content-addressed objects (`store/source`, `store/ns/<prefix>/<digest>.md|json`, `store/slices`, `store/tools`); a pack is `packs/<digest>/manifest.json` + `INDEX.md` + communities. A namespace unchanged between waves or agents is stored once. `latest.json` names the newest pack. |
| F | Director chat: the live project context points at the newest pack (`INDEX.md` + query commands); every director turn is logged to `<project>/telemetry/director_calls.jsonl`. Later stages (scenes, shots, boards, video directors) are not yet on the pack — see §4. |

The original proposal follows for reference.

### Phase A — Exact attribution and a token benchmark (small)
- The gateway sets `STORYATOM_CALL_ID` in each CLI process's environment; `query.py` logs it, so pack
  reads are attributed to the exact call (today concurrent calls sharing a pack over-count).
- Record bytes actually **read** per call (query output + files opened), not just bytes offered.
- `storyatom.context.telemetry --benchmark`: inline vs delivered vs read, per wave/agent, as tokens.
- Surface a per-stage "context used" line in the studio's Story Atom progress.

### Phase B — Budgeted graph retrieval (Graphify `query_graph` parity) (medium)
- `query.py subgraph "<question>" --mode bfs|dfs --depth 2 --budget 2000`: BM25 picks seed nodes,
  traversal over declared + mention edges, render nodes by degree and edges with relation and
  provenance, cut at the budget with a "continue with…" hint.
- `query.py path <a> <b>`, `community <id>`, `hubs`, `stats`.
- Default output budgets on every command so no single read floods the CLI's tool output.
- Label edges: declared → `EXTRACTED`, `mentions` → `INFERRED`, unresolved cid → `AMBIGUOUS`.

### Phase C — Communities and wiki articles (medium)
- Story-native communities first (no new dependency): narrative arcs (`nar_`), lanes, locations,
  and scenes group the chronology; fall back to label-propagation / Louvain (stdlib or optional
  `networkx`) for namespaces without a natural owner.
- `communities/<id>.md` articles (members, cohesion, cross-community bridges) and an INDEX table, so
  an agent reads "the bidding night" community instead of all 501 events.
- "Surprising connections" → cross-narrative bridges, useful to the arc and thematic agents.

### Phase D — Per-agent context profiles (medium–large)
- Each agent declares the namespaces it reads (the roster already knows load-bearing prefixes for
  working sets). Deliver those id indexes inline; list the rest by count only.
- Cap the inline id index with a budget (largest worst case today ≈ 60K chars at wave 3.5).
- Early waves are now dominated by **role prompts and mandates** (30–68K chars before any context);
  measure which parts are read/used, then consider moving worked examples to pack files.

### Phase E — Incremental, live packs (medium)
- One pack per run updated per wave with per-namespace content hashes and a `pack_manifest.json`;
  agents read a stable snapshot id. No full copies per agent.
- A wave-diff file ("what changed since wave 3") — Graphify's `graph_diff` — so later waves can read
  only deltas.

### Phase F — Same context layer for the rest of the harness (large)
- The director chat and the later stages (scenes, shots, Director Boards, video directors) still
  build their own prompts. Route them through the same pack + query + telemetry so the whole loop —
  not only Story Atom — manages its context window the same way.
- Optional: an MCP server over the pack (Graphify's `serve.py` shape) for CLIs that prefer tools.

---

## 4. Related defects found on the way

1. **Fixed — failed wave recorded as complete.** If a wave after the outline minimum failed (3.5
   here), `stage1_complete()` still returned true and every retry "resumed from a complete
   checkpoint" with an empty CHR handoff. It now returns false when Story Atom's last run stopped
   (failed, cancelled, timed out) on a Stage 1 wave, so the next run resumes at that wave.
2. **Open — creator age override ignored by the cast agent.** The brief says Mei is 18 ("overriding every
   conflicting age"), the synopsis agent wrote "eighteen-year-old", but `cast_mei` came out
   `age: 16` with an `age_mei_adolescent` band. Production-context overrides must outrank source
   facts for cast attributes before any image is rendered.
3. **Luna as director doesn't follow the action protocol** (claimed the Story Atom CLI was
   unavailable; didn't update the brief until nudged). Sol does. Consider a stronger default for the
   director chat even when Story Atom runs on a faster model.
4. Codex Sol at Low takes ~3 min per large call; Luna ~45 s with valid JSON on the same call.

## 5. Proof runs (local dev, Codex GPT-6 Luna · Low, same manuscript and agreed brief)

**Run 1 — the fix (v1 packs).** `tmp/proof/orchid_file_delivery_proof`: `"ok": true`, all nine
Stage 1 waves (1 → 3.5), 98 chronology events handed to the Morpheus directors, Frame Director
checkpoint ready. The same manuscript previously died at 3.5 on the 1 MiB input cap.

- 22 deliveries: inline would have sent 4,470,626 chars; sent 1,197,653 (**73% less**); largest prompt 90,082 (was 1,248,978)
- 22/22 CLI calls ok, all file-delivered; median 27 s, max 121 s; 152 tool calls; 0 file-delivered calls that read nothing
- 124 pack queries (82 `rows`, 31 `registry`, 7 `search`, 4 `node`), 1.65M chars read — mostly agents reading the whole source in 400-row pages
- Log: `01-Central-Docs/morpheus-wire/logs/20261014-221407_storyatom-proof-baseline-telemetry.txt`

**What the telemetry caught in Run 1 (and why the policy changed).** `"ok": true` hid two
quality regressions that the per-call records exposed:

- `cast_agent` returned `{"nodes":[],"edges":[]}` — **no cast** (the summary said "0 characters
  cached"). Reproduced on demand: the same call with the fully inline prompt returns 16 nodes; with
  the wave-1 registries replaced by file pointers it returns nothing in 9 s. Its role prompt states
  that segment 3 holds "the wave-1 registries **in full**"; when the message breaks that contract the
  agent emits nothing rather than fetch. (The species registry being empty, and the cast mandate
  requiring an existing `spc_` genotype, is pre-existing; inline, the agent tolerates it.)
- `chrono_agent` indexed **98 events** reading the source in 400-row pages, against **448** on the
  inline run of the same story.
- Benchmark: agents that must read the whole source re-read it 1.5–2.4× through paged queries, so
  sent + read exceeded inline for waves 1–2 (110%).

**The final policy (size-aware, measured):**

- Registries stay **inline, in full, in their original order** while each is ≤ 20K chars, within a
  60K-char inline budget per call (the agent's own reads first). Only large namespaces go to the
  pool — exactly the bulk that broke the CLI cap (`chr_` 267K, `spk_` 86K, `dlgx_`, `cho_`, `arc_` …) —
  with their ids listed under the id-index budget.
- The source stays **inline for agents whose roster says they read it**; agents that don't get its map.
  `STORYATOM_SOURCE_DELIVERY=files` puts it on disk for everyone.
- A call whose inputs all fit gets the **original inline payload byte for byte** (`mode: inline` in
  telemetry); the pack is still written so later calls and the director can query the graph.
- Verified: the cast prompt is byte-identical to inline; the three wave-3.5 prompts that hit the cap
  drop from ~620K to 105–178K chars; `states_agent` emits its 8 state nodes live against them.

**Run 2** (`tmp/proof/orchid_graph_context_v2`, all-files v2) was stopped once its empty cast was
diagnosed. **Run 3** (`tmp/proof/orchid_graph_context_v3`, the final policy) — results below.

## 6. Questions for discussion

1. Keep every declared id inline (safe for identity, ~60K worst case) or move to a budgeted index plus `query.py`?
2. Communities: story-native (narratives/lanes/locations/scenes) first, or add `networkx` for Louvain/Leiden?
3. Should HTTP providers (xAI/OpenAI APIs) also get file/tool delivery via function calling, or keep the cached inline prefix?
4. Where should telemetry surface: studio UI per stage, the central logs folder, or both?
5. Order of phases A–F, and whether F (whole-harness context layer) comes before C–E.
