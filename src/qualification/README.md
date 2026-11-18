# Public fresh-agent exercise

This is an operator qualification harness, not product UI copy. It calls the installed Runtime public HTTP surface, through the same SDK command and MCP tool envelopes used by outside agents. It contains no Story or Media implementation. The default protocol has no provider calls; a separate supported GPT qualification gateway holds the explicitly supplied operator credential.

First create a disposable local project with at least one manually authored TimePoint. Do not use a valuable project: `--edit-fixture` deliberately adds 0.25 seconds to its first beat once per selected mode. Dialogue, speakers and identity handles must remain unchanged. A read-only run omits that flag.

```powershell
node node_modules/@morpheus/runtime/src/qualification/fresh-agent.mjs --base-url http://127.0.0.1:PORT --project PROJECT --edit-fixture --output fresh-agent-receipt.json
```

The default executes a **scripted public protocol**, once for Hands-on, Collaborate and Delegate. It proves discovery, actual task/contract retrieval and a revision-aware public edit/inspect/continue loop. Its model-call count is zero. It does not prove that a real model follows those instructions, nor does it satisfy T25's three independent fresh runs per seat/profile.

The server must configure `createSkillsFoundryPort({foundry: createFoundryRegistry()})` and the actual Story owner. An absent foundry returns `skills_port_not_configured`, rather than an empty successful catalog. New seats begin with `catalog.list` or `skills.discover`; they retrieve one task, then select one or two compatible contract fragments through `skills.read`. These are the public Entry, Task and Contract layers. Deep-context and recovery library helpers are not yet public retrieval operations; do not fabricate calls for them.

Participation changes collaboration guidance and creative checkpoints. It never increases spending, overrides “no generation,” treats silence as permission, or bypasses owner identity/revision checks. The harness retrieves all three policies. Its scripted path is an explicitly requested small edit in every mode, not evidence that model behavior differs appropriately across open-ended tasks. The current Story owner runs both comprehension phases together; a Hands-on review between phases remains unavailable and is reported in disclosure. Comprehension is not invoked by this exercise.

To run an actual fresh external model seat later, explicitly supply a trusted local adapter:

```powershell
node node_modules/@morpheus/runtime/src/qualification/fresh-agent.mjs --base-url http://127.0.0.1:PORT --project PROJECT --edit-fixture --manual-live-seat ./my-seat-adapter.mjs --max-turns 12 --max-tool-calls 24 --output fresh-seat-trials.json
```

The module must export `createSeat({profile,maxOutputTokens,noGeneration})`, returning a new independent `{next}` for each mode. `next({messages,tools,maxOutputTokens,signal})` returns `{text,toolCalls:[{id,name,arguments}]}`. Translate the neutral transcript/tool schemas to the chosen API; preserve tool-call IDs. Do not share hidden memory, read local owner data, inject private instructions or call tools outside this boundary. The initial task supplies only the public project, participation mode and explicit quarter-second edit request. Provider setup is the operator's separate responsibility; bearer authentication to Runtime reads `MORPHEUS_BEARER_TOKEN` without printing it.

The harness limits each trial to 12 model turns, 24 public tool calls and 1,200 **requested** output tokens per model response; all calls have a 60-second abort signal. It permits only catalog/skill reads, bounded Story inspection and the exact duration patch. The adapter must honor that signal and token setting: an arbitrary local module can otherwise ignore them, so this is not an enforceable provider credit budget. No automatic retry occurs. The manual toggle authorizes only the supplied adapter for this operator-run qualification; it is not a product spending override. No paid model campaign is part of the offline test.

An actual successful single trial is labeled `external_seat_protocol_trial` plus an explicit `transport` field, with its calls and edits recorded. It still leaves `t25FullyQualified:false` until the required repeated fresh-seat campaign, intervention measurements, scoped recovery and broader task coverage are separately reviewed. Existing library lifecycle labels are metadata, not live-run receipts.

Signed Roxy.

Skills 1.0.1 uses distinct content fingerprints for the full skill metadata/body and actual generated schema fragments. Old 1.0.0 pins are not trustworthy equivalents: a scoped unavailable/drift result instructs the agent to rediscover and re-read only the selected task. The current entries are fixture-tested; earlier receipts remain historical evidence for their exact installed versions.


## Approved nine-session GPT operator campaign

The supported `@morpheus/runtime/qualification/gpt-campaign` runner uses `qualification/gpt-seat` plus `qualification/campaign-budget`. It creates exactly nine independent cold model contexts, three per participation profile, and uses only `gpt-6-luna` with `high` reasoning, Standard/default service tier and function tools. No native web/search/media tools, Opus call or automatic retry is available. Each model seat receives only the public tools and its explicit test-user request. A supplied fixture list isolates each session in its own manually authored project.

The trusted operator process owns one lifetime-exclusive filesystem ledger. It writes and syncs each reservation before API dispatch, serializes changes, rejects duplicate dispatch IDs and retains full pending/uncertain reservations across restart. A stopped/crashed host's stale lock requires explicit operator verification before recovery. It is a qualification ledger, not a product wallet or end-user spending override.

Fixed limits: 60,000 UTF-8 request bytes plus 4,096 conservative input-token allowance; 1,200 output tokens including reasoning; twelve calls per session,108 total; USD3 combined ceiling. Reservation rates are USD0.30/M input andUSD1.15/M output, conservatively above the coordinator-verified Standard model rates. Worst-case fixed reservations totalUSD2.225772. UTF-8 bytes plus overhead are a stated conservative token-bound assumption, checked against returned usage; provider billing is not independently attested. A bound violation stops the campaign. Every request uses a new operator-owned ID, records observed usage separately, and retains cost uncertainty rather than refunding it.

The maintained coordinator launch fixture is `run-gpt-fresh-campaign.mjs` in the integration evidence folder. Default invocation prints the budget proof and makes zero provider calls. A live launch requires both `--manual-live` and `MORPHEUS_GPT_QUALIFICATION_LIVE=approved-nine-sessions-usd3`, with the coordinator supplying `OPENAI_API_KEY`. It starts a restricted loopback Studio with no provider keys and nine fixture projects; only the private operator gateway holds the OpenAI credential. This approval is for this exact qualification campaign, never a runtime client flag.

The campaign saves its nine-session roster, each model reservation/send/usage event, each public-tool step, partial failures and per-session receipts. Infrastructure or budget faults stop further paid attempts; semantic/path failures are retained and the next independent session can proceed. No hidden repair or synthetic follow-up is inserted. The sole intervention is the explicit initial test-user quarter-second edit request, counted in each receipt. Nine runs on one small scene still do not certify every outside model, every skill or arbitrary-length production work.
