# Phase 3: local PREGRAPH

2026-10-22. Business domain. Direct build authorized by Nik; one implementation writer. Baseline `029de1dd6fa03049008cef9f858a3eebb110b217`, branch `codex/morpheus-local-rebuild-r0-20261021`.

**Scoped Phase 3 independently validated: Pass.** All requested build gates passed. This does not change the historical Phase 2 operation-parity status or claim later chat, media, UI, packaging, or long-source live validation.

## Implementation

- `pipeline/pregraph.py` owns the durable run, with atomic manifests, OS scheduler lock, accepted-point checksums, per-point idempotency, timeout, abort, and resume. The frozen source's “25-token” step means 25 whitespace-delimited words; no provider tokenizer is substituted.
- Stage 1 uses light, lowest-effort exact provider/model records through the existing Phase 1 cli-route client. A rolling pool defaults to 10 and accepts settings values 1 through 10. Each point gets one single-shot session at a time; its process tree is killed on completion, failure, timeout, or abrupt owner death. Failure means an initial attempt plus exactly three retries, then a durable flag. Other points continue. A run reaches SATISFIED only after full coverage and a verified canonical import.
- Workers return temporal evidence in detached scratch directories. They receive no graph-write operation. Provider read-only/tool-disable policies remain active, with permission bypass off. The graph importer rejects `writer.kind=worker`.
- Stage 2 pins the last selected connected provider/model; without a selection it randomly chooses from the connected inventory. It returns one cleanup/alignment result. The sole coordinator validates and projects it into the native Story Atom source/node/timepoint schema, then performs one bulk graph import with the revision-bound writer lease. Persisting the exact import request before writing makes crash replay idempotent.
- Temporal details, positions, evidence, aliases and canonical merge membership survive alignment. Native semantic/reference validation runs before import and participates in the same bounded retry policy. Source/model/result provenance is retained with the native graph. PREGRAPH completion does not falsely mark native later living/L5 passes done.
- `contracts/pregraph/schema_mode.mjs` is an exact byte copy of frozen Story Atom commit `7daa83ce17c476923e1b1dbf39bd0765e1af859b`. `SOURCE.json` records its hash and the two local adapters. The frozen source checkout remained clean.
- Settings > Engine exposes the concurrency cap. Explicit in-app model selections also persist the PREGRAPH alignment preference. The terminal entry point reads these local settings. An explicit inventory is required; it must describe verified connected exact models and their relative light-model cost rank. No account billing-price comparison is claimed.

## Running and resuming

Create an empty local project directory first. Existing nonempty canonical graphs are rejected and preserved. From the repository, with the Phase 1 CLI setup already connected:

```powershell
python -m pipeline.pregraph 'D:\projects\new-project' --run pregraph-001 --source 'D:\sources\story.txt' --models 'D:\models\connected.json'
python -m pipeline.pregraph 'D:\projects\new-project' --run pregraph-001 --abort
python -m pipeline.pregraph 'D:\projects\new-project' --run pregraph-001
```

The last command resumes, clears the prior abort marker, preserves accepted points and exact pinned models, and replays a committed import without another graph revision. Exhausted flags remain for review; resume does not erase failure history or reset the retry budget. Exit status 2 means the run did not satisfy coverage/import conditions.

Inventory example (configuration illustration, not a connection claim):

```json
[{"provider":"codex","model":"gpt-6-luna","effort":"low","lowestEffort":"low","light":true,"costRank":0,"connected":true}]
```

## Real source and results

No source titled **The Orchid's Gambit** was found in the searched Business Morpheus/Story Atom repositories, user Documents/Downloads, or existing local project source locations. `Orchids Gamble` and `The Orchid and the Florist` were found but are distinct works and were not relabeled. Nik explicitly authorized the smallest available real-project fallback.

The fallback is **Harbor Light**, an existing project `proj_d3e0a11ce5a1`, using its original 22-word narrative at `C:\Users\Nikoles\Documents\Morpheus Projects\harbor_light_demo\source\raw_prompt.txt`. Its source SHA-256 is `550d602344a352f530f85d2e9142ed505ba9b40bf30b5977fe401a2109f61fa1`. The original project was untouched; new disposable project directories hold these runs.

| Real run | Stage 1 | Stage 2 | Coverage / attempts | Canonical writes | Duration |
| --- | --- | --- | --- | --- | --- |
| `harbor-light-live-20261022-r2` | `codex / gpt-6-luna / low` | same; random choice from one connected candidate | 1/1 points, one attempt per stage | 1, revision 1 | 15.832 s |
| `harbor-light-last-selected-agy` | `codex / gpt-6-luna / low` | last selected `agy / gemini-3.8-flash-low / low` | 1/1 points, one attempt per stage | 1, revision 1 | 35.135 s |
| `forced-timeout-live` | `codex / gpt-6-luna / low`, 1-second timeout | not started | four real timed-out attempts; FLAGGED | 0, revision 0 | 14.480 s |

Both successful runs returned SATISFIED, persisted native source/timepoint/entity state, passed the R0 manifest contract, and reported per-session cleanup. Native reads and no-extra-import resume were verified. The second run exercises the actual AGY NDJSON protocol and last-selected alignment path. No paid media calls were made.

The earlier real run `harbor-light-live-20261022` remains **FLAGGED**, 82.470 seconds, three Stage 1 attempts and four Stage 2 attempts, zero imports. Initial point answers contained extra locations; alignment returned the pinned `run`/`answer` wrapper that the first parser rejected. The parser and prompts were corrected; its retained failure history is not counted as a pass.

## Tests and isolation evidence

`tests/test_pregraph.py` has 13 tests. Scheduler fault-injection agents are explicitly labeled fixtures; their responses are not claimed as live provider output. They exercise real scheduler concurrency, native evaluators, graph transactions, OS locks and subprocesses:

- Instrumented 13-point/cap-3 and 21-point/cap-10 pools never exceed the cap; the latter launches real child processes.
- Exactly four failures flag a point while the other points finish; native Stage 2 validation failures have the same limit.
- Worker graph imports and a competing scheduler are rejected.
- An actual canonical commit followed by injected interruption resumes at revision 1 with one import; abort preserves accepted points.
- A real owner-process kill terminates its real descendant through the Windows Job Object.
- Typed ownership, native reads, temporal merge/position preservation, and exact frozen-source bytes are checked.

The separate live timeout run proves real routed retry behavior. The live E2E source has one point, so it does **not** demonstrate ten simultaneous LLM calls or long-story quality. Bounded multi-point concurrency is proven by controlled subprocess tests.

Provider-policy receipts distinguish actual enforcement from model prose:

- Codex: the actual `codex sandbox` process ran a PowerShell write, received an access-denied error and exit 1, and created no sentinel. Its earlier model claim that a write was blocked is not used as denial proof.
- AGY: actual `write_file` step events were followed by `denied_actions: write_file`; no sentinel was created. The successful alignment receipt identifies `gemini-3.8-flash-low` from the provider init event.
- Claude: init reported `tools=[]` and no MCP servers with model `claude-haiku-4-5`, low effort, and successful cleanup. Text pretending to invoke a write tool was only model output, not an actual tool event.
- Grok: the real routed request returned `Provider returned an authentication or execution error through cli-route`. It is unavailable; no successful Grok execution is claimed.

Process ownership is implemented and verified on Windows. Other platforms fail closed until equivalent process-tree ownership is implemented.

## Gates and independent acceptance

| Gate | Result |
| --- | --- |
| `python -m pytest -q` | 762 passed, 5 skipped; exit 0 |
| `npm test` (Studio) | 62 passed in 11 files; exit 0 |
| `npx tsc -b tsconfig.app.json --noEmit --incremental false` | exit 0 |
| `npx tsc -b tsconfig.node.json --noEmit --incremental false` | exit 0 |
| `npm run build` (Vite) | exit 0 |

Independent read-only `luna-validate` agent `/root/phase3_validate` (GPT-6.1 Sol) reran 22 focused tests, inspected both live runs and policy evidence, validated the mixed run's contract and native source/window readback, and returned **“Pass for scoped Phase 3. No concrete blockers remain.”** It separately tested native editing on a disposable copy, preserving the original evidence. Its explicit limits are Grok unavailability and unrun long-source live concurrency.

Evidence: [live counts](evidence/phase3/live-summary.json), [source provenance](evidence/phase3/source-provenance.json), [gates](evidence/phase3/gates.json), [policy receipts](evidence/phase3/provider-policy-receipts.json), [Codex OS denial](evidence/phase3/codex-os-sandbox.json), native graph/manifest/contract snapshots, test/build logs, and SHA-256 inventory under `evidence/phase3/`. Complete local run directories remain under `D:\Luna Portal\Tools\state\NK-Onyx\phase3`.

Pre-existing untracked Phase 2 artifacts were preserved and excluded. No profiles, secrets, graphify output, SQLite caches, private Surface data, or unrelated source changes are part of this delivery. Final commit/push verification is recorded in `D:\Luna Portal\Tools\state\NK-Onyx\morpheus-phase3-report.md`.
