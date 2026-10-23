---
type: plan
status: active
tags: [morpheuswire, studio, story-atom, graph-navigator, pregraph, remotion, comic-export, higgsfield]
relatedTo: [ORCH_DIRECTIVES.md, ORCH_STATUS.md, STUDIO_BUILD.md, Instruction.txt]
---

# Morpheus Wire Cloud Studio: phased plan

Authority order: [ORCH_DIRECTIVES.md](ORCH_DIRECTIVES.md) (re-read before every phase) > Instruction.txt > STUDIO_BUILD.md.
Code lives in `morpheuswire/morpheuswire-homepage` (`studio/` operator on :3100, `src/studio/` page on :5180).
Nothing is pushed or deployed without Nik's go. Green = live browser screenshot + backend/graph evidence.

## Audit summary (Phase 0, done)

| Area | State | Note |
|---|---|---|
| Cloud services | live | Story Atom + Morpheus `/health` 200 |
| Transport | MCP JSON-RPC client | Story Atom has **no REST API**; `tools/call` over HTTP is the only API |
| Chat | Grok `grok-4.7`, streaming, tools | no skill files loaded; drops tool context between turns; history lost on reload |
| Pregraph | parallel fan-out, async, approve gate | **wrong models** (`gpt-5.6-luna` both stages); token expiry risk on long runs |
| Graph Navigator | vendored dist, byte-identical to SA 165b087 | used as-is; keep |
| Layout | chat left; Graph / Video Editor / Comic tabs | Video + Comic are raw text dumps |
| Projects | list, open, create | no rename/delete in Story Atom |
| Video editor (Opus 5.5 + Remotion) | missing | Morpheus assembly is FFmpeg only |
| Comic zip (PDF + page-NNN.png) | missing | Morpheus stores `comic_page` PNGs only |
| Higgsfield + wallet + opt-in | missing | Morpheus uses each person's own Higgsfield sign-in; no balance/ledger anywhere |

## Design decisions (committed)

1. **Directive 5 interpretation.** The Studio's own server calls the services' HTTP endpoints directly with its own
   chat and its own tool registry (no MCP host, no `tools/list` passthrough to the model). Story Atom's only API is the
   JSON-RPC `tools/call` route, so that is the wire format; it is called as an API, not used as an MCP connector.
2. **Parallel pregraph.** Model calls fan out in parallel (stage 1 per time point); writes go to Story Atom in job
   order, because the saving system holds one cursor per project and refuses out-of-order submits.
3. **Models (directive 8 supersedes Instruction.txt).** Chat `grok-4.7` (newest on the account; no 4.8 exists).
   Stage 1 and graph repair/reconciliation = `gpt-6-luna` (light / high effort). `gpt-6-luna` is not on Replicate and
   there is no OpenAI key, so the model + provider are config (`PREGRAPH_PROVIDER`, `PREGRAPH_MODEL`); stand-in
   `openai/gpt-5.6-luna` on Replicate until Nik supplies access. Editor `anthropic/claude-opus-5.5` on Replicate + Remotion.
4. **Graph Navigator** is mounted as-is from the vendored SDK; no restyle, wrapper UI or substitute.
5. **Project rename/archive** is Studio-side (display name + hidden flag) since Story Atom has no such operation.
6. **Wallet** is a Studio-side ledger (dev: Supabase table or local store) debited by metered Replicate/Higgsfield
   usage; "use my Higgsfield subscription" routes generation through the person's own Higgsfield connection (no debit).
   Real top-up/payment is out of scope until Nik decides the payment provider.

## Phases

### Phase 1: Dev stack baseline (live)
- Start operator (:3100) + studio page (:5180) with the real `.env`; `/studio-api/health` green.
- Sign in with a real account in a real browser; screenshot shelf + one project room with the navigator on a real graph.
- Exit: screenshots + operator log lines with project id.

### Phase 2: Pregraph per directives 8-12
- Stage 1: whole script cut into 25-token windows (tokenizer-counted, not words); one tiny call per window, fanned out
  in parallel: "name and list, verbatim from the source" Character / Dialogue / Props / Locations. Light effort,
  target <= ~1,000 total tokens per call; find and remove the ~22k-token bloat; log measured tokens per call.
- Dialogue verbatim, no paraphrase. Window judgments become nodes.
- After all time points: gather nodes, investigate, attach, build the rest of the graph (repair/reconciliation at high
  effort). Never send the whole script as one context.
- Keep approve gate, cost log, allowlist; fix long-run token renewal.
- Exit: per-call token log on `samples/julie-opening.txt` (median and max <= ~1,000); live run in the Studio with the
  navigator streaming nodes while chat answers; Story Atom state read back.

### Phase 3: Chat operator
- Own tool registry (projects, sources, graph read, pregraph, workspaces, media/waves, editor, comic).
- System prompt built from the shipped skill files (Story Atom `skill/SKILL.md` + `LOOP.md`; Morpheus `AGENTS.md` +
  workflow/output-routing/provider-execution skills) loaded server-side from the service repos.
- Keep tool calls/results across turns; persist chat per project; abort on leaving the room; fix heading bug, rpc ids.
- Exit: a live multi-turn chat that reads the graph and starts a pregraph, then reloads with history intact.

### Phase 4: Projects
- Shelf: select, create, rename (display name), archive/unarchive; covers from Story Atom.
- Exit: each action exercised live; persisted after reload.

### Phase 5: Images, Higgsfield and wallet
- Image generation from chat follows the Morpheus skills (route table, approve gate) through the person's Higgsfield
  connection (subscription opt-in), or the Studio Higgsfield API key billed to the wallet.
- Wallet balance shown in the header; ledger rows per spend.
- Exit: balance renders from real ledger; connection status real; one generation only on Nik's go (spends credits).
- Research facts (docs.higgsfield.ai): direct API `https://api.higgsfield.ai`, `Authorization: Key <id>:<secret>`
  (Studio key authenticates: 404 on a random request id, not 401). Submit `POST /<endpoint>` -> `request_id`; poll
  `GET /requests/{id}/status`; free `POST /estimate/<endpoint>` for credit prices; failed/nsfw refunded; 403 = Studio's
  Higgsfield credits empty. **No balance endpoint** -> wallet is a Studio ledger (hold -> debit/release).
- Direct API lacks Seedream 5 Flash and Nano Banana 2.1 (hosted-connection ids only). Platform path maps edits,
  storyboard and comic_page to `marketing-studio/image/flare` (GPT Image 2.5, the existing fallback; comic_page matches
  exactly); text-only routes need a substitute unless the Console shows those models enabled for the key.
- Subscription path = the person's Higgsfield connection via Morpheus `/providers/higgsfield/*` and the existing
  prepare -> approve -> execute -> collect pipeline (no ledger debit).

### Phase 6: Video editor
- Tab shows the workspace's clips/audio as a timeline + Remotion player preview.
- "Edit" asks Opus 5.5 (Replicate) for a JSON edit plan; Remotion renders MP4 with audio on the operator.
- Exit: a real render from real workspace media, playable in the tab.

### Phase 7: Comic export
- Zip = one stitched PDF at the generated image size + `pages/page-NNN.png`, from `comic_page` media.
- Exit: zip downloaded from the tab, contents listed and opened.

### Phase 8: Design pass + scored evaluation
- Client-facing, simple, professional copy and layout. Scored rubric (hierarchy, clarity, consistency, states,
  responsiveness, polish; 1-5 each) by an independent evaluator from live screenshots at 1440x900 / 1024x768 /
  390x844. Never auto-pass; fix and re-score until every row >= 4.

### Phase 9: End-to-end proof
- One real project from source to graph to output in the dev stack; `logs/<stamp>_verify-summary.md`.

## Decisions needed from Nik
- Access to `gpt-6-luna` (OpenAI API key, or the Replicate model id); stand-in is `gpt-5.6-luna`.
- Payment provider for wallet top-ups (and price markup), or confirm dev wallet seeded manually.
- Go for paid Higgsfield generations during testing.
- Whether the Studio should eventually ship inside the homepage deployment (no deploy until then).
