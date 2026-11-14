---
permalink: luna-portal/repos/story-atom/docs/connection-contract
title: connection-contract
type: note
---

# Connection contract v1

The executable contract is service/sdk/contract.mjs. Story Atom owns every user,
project, source and graph. Morpheus Wire owns media execution. The SDK endpoint
is a thin transport; it never runs a second ingest worker or graph database.

The existing Test Touch 1 endpoint and its OAuth issuer remain stable. The SDK
forwards MCP requests to /internal/sdk/mcp with SERVICE_TOKEN and the person's
unchanged bearer in X-StoryAtom-Authorization. Story Atom verifies both.
Existing SDK OAuth tokens must match SDK_RESOURCE exactly and map to an existing
Story Atom user. Native Story Atom tokens use the shared-token verifier.
No caller-supplied user ID authorizes a call.

The tool catalog contains canonical story_atom_* tools and explicit read
compatibility aliases. Retired graph/document/agent writes fail closed; they
never fall through to mwcp_gateway. Refresh cached tool discovery to access
the canonical forms. Preserve OAuth routes during migration so existing clients
can continue refreshing their tokens.

get_connection_status (also verify_workspace for cached clients) checks actual
authentication, project ownership, database access and Morpheus internal health.
It persists a receipt in sa_connection_checks with its contract version,
deployed Git SHA, timestamp and per-check results. The same tool reads receipts
by verification_id after checking both user and project ownership.
No credentials, prompts or source text are saved in a receipt.

Connected does not mean production workflow complete. Graph workflow, media
generation, delivery and widget display remain untested until explicitly
exercised. A health response must never turn those into passing checks.

The served ui:// resource is a content-hashed bundle of the existing Graph
Navigator. Graph data travels in widget-only _meta. The host supplies project
data; no shared project default or global selection exists.


## Explicit contextual wave approval

The person approves a frozen saved wave by default, with the existing APPROVE button or by explicit contextual chat/voice yes/no through Story Atom `story_atom_approval`. Call action `present` with owned project_id/workspace_id/wave_id; show or speak its exact canonical estimate/question, then WAIT for the person’s actual current answer. Call action `confirm` with the exact returned presentation_id, channel chat|voice, verbatim person_quote, and in_reply_to_presented_estimate:true only for that response. A preview, provider connection, blanket permission, silence, unrelated or ambiguous yes never approves. A no declines that presentation and starts nothing; the wave is not cancelled. After explicit reconsideration, freeze a fresh wave and present it; do not erase a prior decision. First decision wins; after uncertainty use action `status` with the same presentation, never retry approval or provider submission blindly. Evidence is authenticated-caller, agent-attested person text, not independently authenticated speech or widget proof. Confirm only the frozen manifest; honor current person-requested scope and explicit pauses/stops. Widget approval remains available; single-job chat confirmation is unsupported—use a properly prepared saved wave where applicable. If the person told you in chat that you may approve on their behalf, you may call action `approve` with delegated_in_chat:true yourself for that frozen wave; nothing about the delegation is stored, and every approval returns the price and items. The person can withdraw this any time in chat; then go back to present and confirm.

### Recovering a definitively rejected delivery

`delivery_unknown` is read-reconciled with `status`; repeating `confirm` never forwards again. A definitive `MORPHEUS_REJECTED` HTTP 4xx is recoverable only while the one-use SA grant remains unused and a fresh canonical read confirms the same manifest, items, estimate, version and owned pending wave has not expired. Such a receipt reports `outcome:delivery_rejected`, `retry_allowed:true`, and the rejection status. After correcting the rejection, call `retry_delivery` with the same project, workspace, wave and presentation IDs. This explicit action reserves one forwarding attempt by compare-and-swap, retaining the original yes, evidence and nonce. It never resets a consumed grant or records a second person decision. Two concurrent recovery callers cannot both forward.

If the canonical read is unavailable, the receipt remains `delivery_unknown` with `retry_allowed:false`; later `status` may recover the saved definitive-rejection evidence. Timeouts (including HTTP 408/499), network/5xx failures and any consumed grant remain nonretryable. A retry that itself has ambiguous delivery also becomes nonretryable. Changed scope or an expired wave requires a fresh frozen wave, presentation and actual person decision; old consent cannot be transferred. No approval action submits provider work.

Presentation expiry is the deadline for the person decision, checked using one captured server timestamp. Internal verification requires the recorded decision timestamp to fall at or after `presented_at` and strictly before `expires_at`; transport delay does not invalidate an already timely decision. Morpheus still checks the current canonical wave expiry before consuming the grant, and grant consumption remains one-use.