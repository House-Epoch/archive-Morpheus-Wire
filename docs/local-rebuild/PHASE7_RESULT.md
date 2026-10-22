# Morpheus Phase 7 — local dev-host proof

**Overall: NOT ACCEPTED / network gate failed.** All three functional journeys reached actual local renders, but the requested zero-other-destination claim is false over the full run. Verified fixes are eligible for commit; this is not a full Phase 7 green result. Independent GPT-6.1 Sol validation passed A/B/C functional evidence.

## Scope and baseline

- Business domain, single implementation writer, worktree `D:\Luna Portal\Repos\Morpheus\Morpheuswire\morpheuswire-local-r0-recovery`.
- Branch `codex/morpheus-local-rebuild-r0-20261021`, starting HEAD `20cb3340d049d5930eb8b42d36869d0cbcba84ff`.
- Read canonical PLAN.md Phase 7, GAP_REVIEW.md and Phase 2b–6 reports. No Electron packaging, deployment, paid generation or consent fabrication.
- Existing dirty/untracked evidence was preserved. Two unrelated Electron test-file edits appeared during this run (`app-icon.test.cjs`, `local-projects.test.cjs`); neither the implementation writer nor the read-only validator made them. They are excluded from the scoped commit.
- Dev UI ran at `http://127.0.0.1:5187`; external authenticated MCP at `http://127.0.0.1:5197/mcp`. Task-owned servers/capture helpers were stopped after proof; projects and evidence remain on disk.

## Real source and inputs

Read-only filename searches of D: and Dropbox located the real narrative **The Orchid and the Florist** inside existing `The_Orchids_Gambit_Live_Action` evidence. This is the exact text used, not a fabricated Harbor Light substitute and not a claim that a separately titled Orchid's Gambit manuscript was found.

- Source: `D:\Luna Portal\Repos\Lucid\Lucid Suite\evidence\MorpheusWire\The_Orchids_Gambit_Live_Action\source_and_scripts\the_orchid_and_the_florist.md`
- SHA-256: `13fd3ba43677856471cf6ab0f3fd63c363e3aedaf07a0f2c3678ca96536a0b26`
- 7,039 whitespace-delimited words, split by the pinned implementation into 282 points of up to 25 words. These are word-based chunks, not tokenizer IDs.
- Existing video: `D:\Luna Portal\Repos\Lucid\Lucid Suite\evidence\MorpheusWire\The_Orchids_Gambit_Live_Action\video_clips\orchid_film_clip_0001.mp4`; 2,363,207 bytes; SHA-256 `0ba84eacc6c3212ff4c03d1298d2e71cab236625dd12ed7b491a95c7d65091a7`. This pre-existing clip supplied all edits; no generated-media provenance was reassigned.

## Access-point results

Each project is separate. Each completed source import, both real PREGRAPH stages, source-backed graph growth through native forms/skills, a bound prepared media card, a real Video-tab edit saved/reopened, and a Remotion render to a real file.

| Access | Functional status | Points | Per-run pool peak | Final graph revision | Video revision | Render |
|---|---|---:|---:|---:|---:|---|
| A | PASS ? independently validated | 282/282 | 10 | 9 | 3 | 90 frames / 1,579,438 bytes |
| B | PASS ? independently validated | 282/282 | 10 | 8 | 2 | 90 frames / 1,556,788 bytes |
| C | PASS ? independently validated | 282/282 | 10 | 9 | 2 | 90 frames / 1,571,603 bytes |

- **A:** external Codex `gpt-6-luna`, low effort, through cli-route, configured as an MCP client of the localhost HTTP server. Required random bearer key stayed in the child environment. Missing/wrong auth and non-loopback Host/Origin are rejected by tests. Shell tools were disabled in this agent.
- **B:** terminal Claude CLI, observed provider-init model **`claude-sonnet-5-5`** (SDK alias `sonnet`), through cli-route. It executed Python calls to `mcp.project_chat_server.dispatch` directly, with no MCP transport. The scoped PowerShell/Python permission boundary stayed enabled. Earlier Codex terminal attempts failed at sandbox launch/nested spawn EPERM and remain as failed receipts.
- **C:** default in-app chat, Codex `gpt-6-luna`, low effort, through cli-route and the project-confined stdio MCP. Prompts were submitted through the actual browser composer.
- All Stage A/B model receipts: Codex `gpt-6-luna`, low effort. Each scheduler observed peak 10. Independent process sampling reached **20 simultaneously** while separate B/C runs overlapped; this is not a claim of a global ten-process cap across projects.
- The provider image model was only **planned**. Final active cards use primary `nano_banana_2_1`, 16:9, overhead location-reference prompts. Initial fallback GPT/eye-level draft plans were cancelled, preserved and replaced after skill review. No provider generation/execution tool calls occurred; cards stayed `prepared` and no approvals were created.
- Full transcripts live under each project’s `chat/transcript.jsonl`, not the Tools/state evidence directory. Tools/state contains copies of receipts/screenshots only. Earlier Phase 5 evidence used a project whose entire root was under Tools/state; that is distinguished from these project-directory transcripts.

### Access A
- Project: `C:\Users\Nikoles\Documents\Morpheus Projects\phase7_a`
- PREGRAPH: `orchid-a-02`; `SATISFIED`; one canonical import; 2 current-cohort Stage B attempts; 2 archived correction cohorts.
- Source-backed graph addition: `motif_freedom_without_purchase_a`.
- Active prepared job: `job_a489c5039f3348bf843681489cbfea2b`; manifest hash `e4c19d76e10f40a1f40b7aba95c2e8483a1b6a6e0accae42681020552d04a864`; actual estimate **1.5 Higgsfield credits**; `nano_banana_2_1`. Old incorrect GPT draft is retained as cancelled.
- Transcript: `C:\Users\Nikoles\Documents\Morpheus Projects\phase7_a\chat\transcript.jsonl` (16 messages at evidence readback).
- Render: `C:\Users\Nikoles\Documents\Morpheus Projects\phase7_a\video-editor\renders\cut-r3-544ca236-3be1-4713-a882-3d31624a4f3d.mp4`
- Render SHA-256: `07f75c43df369c53c5fdc8935bc05d021caa3ec898c9025b7b3a2816a2a19614`; ffprobe confirms H.264, 1280×720, 90 frames, 3.008000 seconds including audio.
- Browser evidence: `phase7/A-approval.png`, `A-video-edit.png`, `A-render.png`; decoded output frame `A-render-frame.png`; exact metadata `A-render.json` and `A-render-probe.json`.

### Access B
- Project: `C:\Users\Nikoles\Documents\Morpheus Projects\phase7_b`
- PREGRAPH: `orchid-b-01`; `SATISFIED`; one canonical import; 1 current-cohort Stage B attempts; 1 archived correction cohorts.
- Source-backed graph addition: `motif_freedom_without_purchase_b`.
- Active prepared job: `job_5d430170680246869efe8fbcec7488e1`; manifest hash `7421a3a37c7121dedc56c39ef26b99acc04e7a3700a283538d12f17b62fc37a5`; actual estimate **1.5 Higgsfield credits**; `nano_banana_2_1`. Old incorrect GPT draft is retained as cancelled.
- Transcript: `C:\Users\Nikoles\Documents\Morpheus Projects\phase7_b\chat\transcript.jsonl` (14 messages at evidence readback).
- Render: `C:\Users\Nikoles\Documents\Morpheus Projects\phase7_b\video-editor\renders\cut-r2-9f408a68-014a-4694-820c-1a1ccc2a7a07.mp4`
- Render SHA-256: `839a806d7d1d057e496bd1f900b8e0eb8f39ad387c31501e58f54d8fb51d7d8c`; ffprobe confirms H.264, 1280×720, 90 frames, 3.008000 seconds including audio.
- Browser evidence: `phase7/B-approval.png`, `B-video-edit.png`, `B-render.png`; decoded output frame `B-render-frame.png`; exact metadata `B-render.json` and `B-render-probe.json`.

### Access C
- Project: `C:\Users\Nikoles\Documents\Morpheus Projects\phase7_c`
- PREGRAPH: `orchid-c-01`; `SATISFIED`; one canonical import; 2 current-cohort Stage B attempts; 0 archived correction cohorts.
- Source-backed graph addition: `motif_freedom_without_purchase`.
- Active prepared job: `job_1e5c6e666eaa4dcfa34f1177df484644`; manifest hash `ecf2bf05a62e171faa9e1eece38ccf82ccf6471235d82c86f4a3fafb1c47f46d`; actual estimate **1.5 Higgsfield credits**; `nano_banana_2_1`. Old incorrect GPT draft is retained as cancelled.
- Transcript: `C:\Users\Nikoles\Documents\Morpheus Projects\phase7_c\chat\transcript.jsonl` (12 messages at evidence readback).
- Render: `C:\Users\Nikoles\Documents\Morpheus Projects\phase7_c\video-editor\renders\cut-r2-45a83d83-f796-4a3b-8591-7cde9e47056d.mp4`
- Render SHA-256: `f7770bef8a1651dfa70018862143204acc55e49e08a20e41fdef538c611a008a`; ffprobe confirms H.264, 1280×720, 90 frames, 3.008000 seconds including audio.
- Browser evidence: `phase7/C-approval.png`, `C-video-edit.png`, `C-render.png`; decoded output frame `C-render-frame.png`; exact metadata `C-render.json` and `C-render-probe.json`.


## Network gate — failed for the whole run

Capture covered task-owned process trees with PID creation-time checks, TCP connection sampling and DNS snapshots; a localhost CONNECT allowlist proxy was added for exact destination records. Raw logs are in `phase7/connections.jsonl`, `processes.jsonl`, `dns.jsonl`, `proxy.jsonl`, and `network-events.jsonl`. Earlier logs are retained under `phase7/capture-before-pid-reuse-fix/`.

1. The initial Codex startup loaded globally installed Sleeper/Chat Write cloud MCP integrations despite `--ignore-user-config`, contacting Railway endpoints. The attempt was stopped and plugin/app/hook/memory/browser integrations were explicitly disabled for Morpheus Codex calls. Therefore **zero Railway/cloud MCP across the entire run cannot pass**.
2. Desktop Edge made Microsoft background calls (`substrate.office.com`, `edge.microsoft.com`, Bing and related Microsoft destinations) during browser/render work. Studio also requested Google Fonts (blocked by the proxy). Removed remote fonts and used/preferred an already-installed dedicated headless Chromium for final checks.
3. Successful CONNECT hosts in the final workflow were `chatgpt.com`, `api.anthropic.com`, and `fnf-api-gw.higgsfield.ai`. Exact aggregate counts and IP/DNS candidates are in `summary.json`. Proxy denials include browser telemetry/fonts and `ab.chatgpt.com`; denied attempts are not silently omitted.
4. The **post-fix window starting 2026-10-22T20:09:28.944639+00:00** recorded outbound destinations only attributable to the CLI providers/Higgsfield through the proxy; it covers final browser/render/card/skill checks, not a fresh replay of all PREGRAPH work. It does not erase earlier failures.
5. No Supabase destination was observed in the attributable corrected capture. TCP sampling can miss short connections/UDP; shared-IP DNS cache matches are not definitive host identity. The first sampler also suffered stale-PID attribution and was fixed; its later records are not all asserted to be Morpheus traffic. These limits prevent an absolute exhaustive no-egress claim.

## Defects fixed and retained failure history

- Added project-confined initialization/source/PREGRAPH tools and an authenticated loopback HTTP MCP host; external clients cannot choose arbitrary project directories or acquire approval authority.
- Disabled globally inherited Codex plugins/apps/hooks/memory/browser integrations, which had caused unrelated remote MCP startup.
- Extended long-running project MCP timeout for real PREGRAPH jobs; every successful/rejected provider receipt remains available, including malformed JSON and model/cleanup failures.
- Applied the pinned schema’s identifier normalization to node IDs/edge endpoints; explicitly referenced off-screen sentinel nodes are materialized, with raw receipts retained. Missing endpoints and invalid relation/cleanup details now produce actionable errors. No arbitrary source facts or semantic edges are invented.
- Added bounded correction cohorts only after actual implementation changes, retaining accepted points and archived failed attempts. A needed two correction cohorts; B needed one; C resumed after a filesystem interruption. A’s earlier aborted run remains preserved.
- Retried transient Windows manifest sharing violations while preserving the prior durable file; C resumed from 219 accepted points and completed all 282.
- Replaced dense full-graph collision scanning with indexed, bounded placement and a guaranteed free-space fallback. A 1,500-node test checks collision freedom and stable positions; the actual >1,000-node UI was then exercised successfully.
- Made timeline version/revision and unique clip IDs explicit in the tool schema. C’s malformed save attempts were rejected without data changes, then the in-app agent saved the corrected real edit.
- Exposed the separate ported Morpheus media skill catalog through default `get_skill` discovery while retaining the Story Atom entry text. All three agents then read the actual media skills, found and corrected the draft-plan mismatch.
- Bound Vite dev/preview defaults to loopback, removed remote font requests, and preferred installed headless Chromium for rendering without downloading a browser. Desktop browser fallback remains available and is not certified free of background egress.

## Validation and remaining acceptance limit

- Final pytest: **813 passed, 5 skipped**. Frontend: **69 passed**. Both TypeScript projects and Vite build exited 0. Two focused real Node host tests passed. The Python video host also forwards a custom PLAYWRIGHT_BROWSERS_PATH to its real Node child. Exact commands/exits: `phase7/gates.json`; complete logs alongside it.
- Every final MP4 was probed with ffprobe and decoded with ffmpeg to an inspected frame. Browser screenshots show the real Video editor and bound cards; no mock responses or fixture sources were used in these journeys. Synthetic failure/load tests are labelled inside tests.
- Independent validator: GPT-6.1 Sol; A/B/C functional PASS after validating all 846 accepted point receipt hashes, canonical imports, source hash, transcript/card state and rendered files. Its final custom-browser-path finding was fixed and independently rechecked (6 focused tests passed). No open code findings remain from its scoped review. Overall network verdict remains FAILED/BLOCKED.
- Remaining blocker: a clean, complete three-route replay with acceptable comprehensive destination evidence is needed for the original strict whole-run network criterion. This report intentionally does not promote the final limited clean window to full-run proof.
- Commit scope: verified fixes and sanitized evidence only. Final commit and remote verification are recorded in D:\Luna Portal\Tools\state\NK-Onyx\morpheus-phase7-report.md. No profiles, secrets, raw source/transcripts or graphify output are included.
